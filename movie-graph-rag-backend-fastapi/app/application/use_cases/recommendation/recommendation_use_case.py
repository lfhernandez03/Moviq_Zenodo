from __future__ import annotations

import logging
import random
from dataclasses import replace as dc_replace
from time import perf_counter

from app.adapters.llm.llm_call_log import record_llm_calls
from app.core.context_compatibility import context_dimensions
from app.core.conversation_context import requires_kid_filter
from app.core.fuseki_client import execute_select_query
from app.core.metrics import ListMetrics, compute_metrics
from app.core.profile_service import ProfileService
from app.core.query_strategy import build_strategy
from app.core.scorer import context_pool_stats, score_candidates, select_with_mmr
from app.domain.entities.recommendation_models import Movie, UserContext
from app.domain.ports.recommendation_llm_client import RecommendationLlmClientPort

logger = logging.getLogger(__name__)

_MIN_RESULTS = 5
_COLD_START_MMR_LAMBDA = 0.45   # diversity > relevance when no known preferences


def _unique_movie_count(rows: list[dict]) -> int:
    """Count distinct movie URIs in a list of raw Fuseki rows.

    A single movie can appear multiple times when it has several genre
    assignments (each ?genreName produces a separate row despite SELECT
    DISTINCT).  Using URI count instead of row count avoids treating 30
    rows for 1 movie as a successful strategy result.
    """
    return len({row.get("movie", "") for row in rows if row.get("movie", "")})


def _log_attempt(log: list[dict] | None, name: str, rows: list[dict] | None, error: str | None = None) -> None:
    if log is not None:
        log.append({
            "name": name,
            "rows": len(rows or []),
            "uniqueMovies": _unique_movie_count(rows or []),
            "error": error,
        })


def _run_strategy(attempts: list[tuple[str, str]], log: list[dict] | None = None) -> tuple[list[dict], str]:
    """Execute attempts in order until >= _MIN_RESULTS unique movies are found."""
    for name, sparql in attempts:
        try:
            rows = execute_select_query(sparql)
            _log_attempt(log, name, rows)
            if _unique_movie_count(rows) >= _MIN_RESULTS:
                return rows, name
        except Exception as exc:
            _log_attempt(log, name, None, f"{type(exc).__name__}: {exc}")
            logger.warning("strategy '%s' failed: %s", name, exc)
    # Last pass: return first non-empty result even if below min
    for name, sparql in reversed(attempts):
        try:
            rows = execute_select_query(sparql)
            if rows:
                _log_attempt(log, f"{name} (last_pass)", rows)
                return rows, name
        except Exception:
            pass
    return [], "empty"


def _run_cold_start_strategy(attempts: list[tuple[str, str]], log: list[dict] | None = None) -> tuple[list[dict], str]:
    """Aggregate candidates from ALL genre strategies for cold start.

    Unlike _run_strategy(), does not stop at the first hit with >= _MIN_RESULTS.
    Accumulates candidates from multiple genres so the scorer has real diversity.
    Stops when >= 40 unique movies are found or the fallbacks ('centrality_ranking', 'broad') are reached.
    """
    all_rows: list[dict] = []
    seen_uris: set[str] = set()
    names_used: list[str] = []

    for name, sparql in attempts:
        if name in ("centrality_ranking", "broad"):
            break  # fallbacks only if aggregation did not reach the minimum
        try:
            rows = execute_select_query(sparql)
            _log_attempt(log, name, rows)
            new_rows = [r for r in rows if r.get("movie", "") not in seen_uris]
            for r in new_rows:
                seen_uris.add(r.get("movie", ""))
            all_rows.extend(new_rows)
            names_used.append(name)
            if len(seen_uris) >= 40:
                break
        except Exception as exc:
            _log_attempt(log, name, None, f"{type(exc).__name__}: {exc}")
            logger.warning("cold-start strategy '%s' failed: %s", name, exc)

    if _unique_movie_count(all_rows) >= _MIN_RESULTS:
        return all_rows, "+".join(names_used) if names_used else "cold_start_merged"

    # Fallback to original behavior if not enough candidates were found
    return _run_strategy(attempts, log)


def _query_type(ctx: UserContext, is_cold_start: bool) -> str:
    if is_cold_start:
        return "cold_start"
    if ctx.mood:
        return "mood_driven"
    if ctx.companion:
        return "social"
    return "general"


def _context_summary(ctx: UserContext) -> str:
    parts = []
    if ctx.mood:
        parts.append(f"mood={ctx.mood}")
    if ctx.companion:
        parts.append(f"companion={ctx.companion}")
    if ctx.has_children:
        parts.append("children=yes")
    if ctx.energy:
        parts.append(f"energy={ctx.energy}")
    if ctx.time_of_day_query:
        parts.append(f"time_of_day={ctx.time_of_day_query}")
    if ctx.genres:
        parts.append(f"genres={','.join(ctx.genres)}")
    if ctx.runtime_max:
        parts.append(f"runtime_max={ctx.runtime_max}")
    if ctx.year_range:
        parts.append(f"years={ctx.year_range[0]}-{ctx.year_range[1]}")
    if ctx.exclusions:
        parts.append(f"excluded={','.join(ctx.exclusions)}")
    return "; ".join(parts) if parts else "general"


def narrative_payload(movies: list[Movie], ctx: UserContext) -> list[dict]:
    """Per-movie dicts for the grounded narrative: graph attributes + matched context."""
    dims = context_dimensions(ctx)
    payload = []
    for m in movies:
        d = m.to_response_dict()
        d["contextValues"] = dims
        payload.append(d)
    return payload


def verify_explanation(text: str, movies: list[Movie], ctx: UserContext, query: str):
    """Run the faithfulness verifier (2.10) against the graph attributes."""
    from app.core.narrative_verifier import FactSheet, load_catalog_index, verify_narrative

    sheets = [
        FactSheet(
            title=m.title,
            year=int(m.release_year) if (m.release_year or "").isdigit() else None,
            runtime=m.runtime,
            directors=tuple(m.directors),
            genres=tuple(m.genres),
        )
        for m in movies
    ]
    allowed: list[int] = []
    if ctx.runtime_max:
        allowed.append(int(ctx.runtime_max))
    if ctx.year_range:
        allowed.extend(int(y) for y in ctx.year_range)
    return verify_narrative(text, sheets, catalog=load_catalog_index(), query=query, allowed_numbers=allowed)


class RecommendationUseCase:
    def __init__(
        self,
        llm_client: RecommendationLlmClientPort,
        profile_service: ProfileService,
    ) -> None:
        self._llm = llm_client
        self._profile_svc = profile_service

    def get_recommendation(self, query: str, user_id: str, n: int = 5, query_type_override: str | None = None,
                           excluded_titles: set[str] | None = None, **kwargs) -> dict:
        return self._run(query, user_id, n=n, query_type_override=query_type_override,
                         excluded_titles=excluded_titles, **kwargs).to_api_dict()

    def get_activity_recommendation(self, user_id: str) -> dict:
        """Deprecated: use endpoint's intelligent query building instead.

        This fallback is kept for backward compatibility.
        The /recommendation/activity endpoint now builds much smarter queries
        that use favorites, topological profile, and exploration metrics.
        """
        from datetime import datetime

        # Get user's profile for basic fallback personalization
        profile = self._profile_svc.get(user_id)

        # Base time-of-day query
        hour = datetime.now().hour
        if 6 <= hour < 12:
            time_query = "to watch in the morning"
        elif 12 <= hour < 18:
            time_query = "to watch in the afternoon"
        else:
            time_query = "to watch in the evening"

        # Enrich query with user's preferred genres
        enrichment = ""
        if profile and profile.genre_weights and not profile.is_cold_start:
            # Get top 2 genres by weight
            top_genres = sorted(profile.genre_weights.items(), key=lambda x: x[1], reverse=True)[:2]
            if top_genres:
                genre_names = [g[0] for g in top_genres]
                enrichment = f" in the {' or '.join(genre_names)} genre"

        query = f"Recommend me a movie {time_query}{enrichment}"
        return self._run(query, user_id).to_api_dict()

    def get_recommendation_debug(self, query: str, user_id: str) -> dict:
        result = self._run(query, user_id)
        d = result.to_api_dict()
        d["debugPayload"] = result.debug
        return d

    # ── Pipeline ────────────────────────────────────────────────────────────

    def _run(
        self,
        query: str,
        user_id: str,
        n: int = 5,
        query_type_override: str | None = None,
        excluded_titles: set[str] | None = None,
        *,
        archive: bool = True,
        mmr_lambda: float | None = None,
        rng: random.Random | None = None,
        compute_gds: bool = True,
        verify: bool = True,
    ) -> _Result:
        """Full pipeline. Round 2 keyword arguments:

        archive      write the context snapshot to Fuseki (False for evaluation)
        mmr_lambda   override λ (default: 0.45 cold start / 0.7 otherwise)
        rng          seeded RNG for the cold-start genre sample (reproducibility)
        compute_gds  compute the BFS graph diversity (slow)
        verify       run the narrative faithfulness verifier
        """
        start = perf_counter()
        timings: dict[str, int] = {}

        with record_llm_calls() as recorder:
            t = perf_counter()
            ctx = self._llm.extract_user_context(query)
            timings["extraction"] = int((perf_counter() - t) * 1000)

            t = perf_counter()
            profile = self._profile_svc.get(user_id)
            timings["profile"] = int((perf_counter() - t) * 1000)

            # Merge favorites exclusions so the user never gets recommended
            # a movie they already saved.
            if excluded_titles:
                norm = {t_.strip().lower() for t_ in excluded_titles if t_.strip()}
                existing = {e.strip().lower() for e in (ctx.exclusions or []) if e.strip()}
                ctx = dc_replace(ctx, exclusions=list(existing | norm))

            t = perf_counter()
            attempts = build_strategy(ctx, profile, rng=rng)
            attempt_log: list[dict] = []
            if profile.is_cold_start:
                candidates, strategy = _run_cold_start_strategy(attempts, attempt_log)
                lam = mmr_lambda if mmr_lambda is not None else _COLD_START_MMR_LAMBDA
            else:
                candidates, strategy = _run_strategy(attempts, attempt_log)
                lam = mmr_lambda if mmr_lambda is not None else None
            timings["sparql"] = int((perf_counter() - t) * 1000)

            t = perf_counter()
            scored = score_candidates(candidates, ctx, profile)
            movies = select_with_mmr(scored, n, mmr_lambda=lam)
            pool_context = context_pool_stats(scored)
            timings["scoring"] = int((perf_counter() - t) * 1000)

            t = perf_counter()
            metrics = compute_metrics(movies, profile, candidates=candidates, compute_gds=compute_gds)
            timings["metrics"] = int((perf_counter() - t) * 1000)

            t = perf_counter()
            query_type = query_type_override or _query_type(ctx, profile.is_cold_start)
            explanation = self._explain(query, ctx, movies, query_type, profile=profile, favorites_excluded=excluded_titles)
            timings["narrative"] = int((perf_counter() - t) * 1000)

            verification = None
            if verify and explanation.get("source") == "llm":
                t = perf_counter()
                verification = verify_explanation(explanation["text"], movies, ctx, query)
                timings["verification"] = int((perf_counter() - t) * 1000)

        if archive:
            self._profile_svc.archive_context(user_id, ctx)

        timings["total"] = int((perf_counter() - start) * 1000)
        executed_sparql = next((s for nme, s in attempts if nme == strategy.split("+")[0]), attempts[0][1] if attempts else "")

        return _Result(
            query=query,
            movies=movies,
            explanation=explanation["text"],
            strategy_used=strategy,
            sparql_executed=executed_sparql,
            candidates_found=len(candidates),
            context=ctx,
            metrics=metrics,
            execution_ms=timings["total"],
            debug={
                "strategy_used": strategy,
                "strategy_attempts": [nme for nme, _ in attempts],
                "strategy_attempt_log": attempt_log,
                "candidates_found": len(candidates),
                "pool_size": _unique_movie_count(candidates),
                "context_pool_stats": pool_context,
                "query_type": query_type,
                "is_cold_start": profile.is_cold_start,
                "mmr_lambda": lam if lam is not None else 0.7,
                "kid_filter": requires_kid_filter(ctx),
                "context": {
                    "mood": ctx.mood,
                    "companion": ctx.companion,
                    "genres": ctx.genres,
                    "runtime_max": ctx.runtime_max,
                    "confidence": ctx.confidence,
                    "extraction_source": ctx.extraction_source,
                },
                "metrics": {
                    "ild": metrics.ild,
                    "cold_start_threshold": metrics.cold_start_threshold,
                    "graph_diversity_score": metrics.graph_diversity_score,
                    "novelty": metrics.novelty,
                    "onto_recall": metrics.onto_recall,
                },
            },
            llm=recorder.summary(),
            narrative_quality={k: v for k, v in explanation.items() if k != "text"},
            verification=verification.to_dict() if verification is not None else None,
            timings=timings,
            candidates=candidates,
            scored=scored,
        )

    def _explain(
        self,
        query: str,
        ctx: UserContext,
        movies: list[Movie],
        query_type: str,
        profile=None,
        favorites_excluded: set[str] | None = None,
    ) -> dict:
        """Stage 5. Returns {"text", "source", judge fields...}.

        In strict mode an LLM failure propagates (LlmUnavailableError);
        otherwise a template is used and flagged with source="template_fallback".
        """
        from app.core.config import settings

        summary = _context_summary(ctx)
        extras: list[str] = []
        if profile and getattr(profile, "genre_weights", None) and not getattr(profile, "is_cold_start", True):
            top = sorted(profile.genre_weights.items(), key=lambda x: x[1], reverse=True)[:3]
            if top:
                extras.append("Preferred genres: " + ", ".join(f"{g} ({int(w * 100)}%)" for g, w in top))
        if favorites_excluded:
            sample = sorted(favorites_excluded)[:3]
            extras.append(f"Already in favorites (excluded): {', '.join(sample)}")
        if extras:
            summary = (summary + "; " if summary and summary != "general" else "") + "; ".join(extras)
        payload = narrative_payload(movies, ctx)
        try:
            grounded = getattr(self._llm, "generate_grounded_explanation", None)
            if grounded is not None:
                result = grounded(query=query, context_summary=summary, movies_with_scores=payload,
                                  semantic_hint=query_type, query_type=query_type)
                return {"text": result.text, **result.to_dict()}
            text = self._llm.generate_recommendation_explanation(
                query=query, context_summary=summary, movies_with_scores=payload,
                semantic_hint=query_type, query_type=query_type,
            )
            return {"text": text, "source": "llm"}
        except Exception as exc:
            if settings.llm_strict:
                raise
            logger.warning("explanation generation FAILED, using template: %s", exc)
            return {
                "text": (
                    f"Found {len(movies)} movie(s) matching your query."
                    if movies
                    else "No movies found for this query. Try using more general terms."
                ),
                "source": "template_fallback",
            }


# ---------------------------------------------------------------------------
# Internal result type (not exported — API layer uses to_api_dict())
# ---------------------------------------------------------------------------

class _Result:
    def __init__(
        self,
        query: str,
        movies: list[Movie],
        explanation: str,
        strategy_used: str,
        sparql_executed: str,
        candidates_found: int,
        context: UserContext,
        metrics: ListMetrics,
        execution_ms: int,
        debug: dict,
        llm: dict | None = None,
        narrative_quality: dict | None = None,
        verification: dict | None = None,
        timings: dict | None = None,
        candidates: list[dict] | None = None,
        scored: list | None = None,
    ) -> None:
        self.query = query
        self.movies = movies
        self.explanation = explanation
        self.strategy_used = strategy_used
        self.sparql_executed = sparql_executed
        self.candidates_found = candidates_found
        self.context = context
        self.metrics = metrics
        self.execution_ms = execution_ms
        self.debug = debug
        self.llm = llm or {}
        self.narrative_quality = narrative_quality or {}
        self.verification = verification
        self.timings = timings or {}
        self.candidates = candidates or []
        self.scored = scored or []

    def to_api_dict(self) -> dict:
        return {
            "query": self.query,
            "isColdStart": self.debug.get("is_cold_start", False),
            "contextExtracted": {
                "mood": self.context.mood,
                "companion": self.context.companion,
                "has_children": self.context.has_children,
                "children_age_hint": self.context.children_age_hint,
                "energy": self.context.energy,
                "genres": self.context.genres,
                "runtime_max": self.context.runtime_max,
                "exclusions": self.context.exclusions,
                "confidence": self.context.confidence,
                "time_of_day": self.context.time_of_day,
                "time_of_day_query": self.context.time_of_day_query,
                "year_range": list(self.context.year_range) if self.context.year_range else None,
                "extraction_source": self.context.extraction_source,
            },
            "kidFilterApplied": self.debug.get("kid_filter", False),
            "strategyUsed": self.strategy_used,
            "strategyAttempts": self.debug.get("strategy_attempt_log", []),
            "rdfGenerated": "",
            "sparqlQuery": self.sparql_executed,
            "moviesFound": self.candidates_found,
            "poolSize": self.debug.get("pool_size"),
            "contextPoolStats": self.debug.get("context_pool_stats"),
            "mmrLambda": self.debug.get("mmr_lambda"),
            "moviesWithScores": [m.to_response_dict() for m in self.movies],
            "explanation": self.explanation,
            "narrativeQuality": self.narrative_quality,
            "narrativeVerification": self.verification,
            "llm": self.llm,
            "executionTimeMs": self.execution_ms,
            "timingsMs": self.timings,
            "metrics": {
                "ild": self.metrics.ild,
                "graphDiversityScore": self.metrics.graph_diversity_score,
                "gdsPairsByConvention": self.metrics.gds_pairs_by_convention,
                "gdsPctConvention": self.metrics.gds_pct_convention,
                "coldStartThreshold": self.metrics.cold_start_threshold,
                "movieCount": self.metrics.movie_count,
                "novelty": self.metrics.novelty,
                "noveltyNormalized": self.metrics.novelty_normalized,
                "ontoRecall": self.metrics.onto_recall,
                "ontoPoolSize": self.metrics.onto_pool_size,
            },
        }
