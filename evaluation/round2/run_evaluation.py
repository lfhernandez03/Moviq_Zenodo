#!/usr/bin/env python3
"""Phase 6: full evaluation of MOVIQ and the three baselines (round 2).

Protocol
--------
* 10 scenarios (the ``MetricsReportRequest`` example queries, Q1-Q10).
* Every MOVIQ query runs with a NEW disposable user id, so EVERY query is a
  cold start (no history, no favourites); nothing is archived in Fuseki.
* MOVIQ: λ = 0.7 (explicit), 3 repetitions per scenario (LLM variability).
  The cold-start genre sample uses ``random.Random(1000 + scenario_index)``,
  identical across repetitions, so only the LLM varies.
* λ sensitivity (0.3, 0.5, 0.7, 0.9): re-runs only the MMR over the scored
  pool of each MOVIQ repetition (same context, same pool, no LLM call, no
  narrative).
* Popularity and content baselines: run with the context extracted by MOVIQ
  in the same repetition (0 LLM calls).
* LLM-only baseline: 3 repetitions per scenario (1 call each).
* Strict LLM mode: an LLM failure marks the query invalid (never a silent
  fallback). The run stops if the number of Groq calls exceeds the budget.
* GDS and Onto-Recall are not computed (withdrawn from the article results);
  the pool size is reported instead.

Raw output: ``evaluation/round2/results/<system>.jsonl``, one line per query and
system (and per λ for ``moviq_lambda``). Re-running resumes: lines already
present (same system, scenario, repetition, λ) are skipped.

Usage (repo root): movie-graph-rag-backend-fastapi/.venv/Scripts/python.exe evaluation/round2/run_evaluation.py
"""
from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
os.environ["LLM_STRICT"] = "true"

SCENARIOS = [
    "I want an intense action movie for tonight",
    "A romantic comedy to watch with my partner",
    "Psychological horror, something disturbing and tense",
    "Epic science fiction, something like Interstellar",
    "An animated movie to watch with young children",
    "A historical drama from the 90s, something deep",
    "Something short and fun, under 90 minutes",
    "A suspense thriller to watch alone late at night",
    "Recommend me something different I haven't seen, surprise me",
    "An adventure movie for the whole family this weekend",
]
REPETITIONS = 3
MOVIQ_LAMBDA = 0.7
LAMBDAS = (0.3, 0.5, 0.7, 0.9)
CALL_BUDGET = int(os.environ.get("EVAL_CALL_BUDGET", "240"))  # raised from 180 to 240 by the author
# Minimum seconds between the starts of two LLM-using units (MOVIQ query or LLM-only
# call), to stay under Groq's 8,000 tokens/minute on the free tier.
MIN_INTERVAL_S = float(os.environ.get("EVAL_MIN_INTERVAL_S", "65"))
# Restrict the run to some scenarios / repetitions, e.g. EVAL_SCENARIOS="Q3,Q5".
ONLY_SCENARIOS = {s.strip() for s in os.environ.get("EVAL_SCENARIOS", "").split(",") if s.strip()}
# EVAL_MODE=latency: dedicated latency run (MOVIQ only, 1 repetition, results/latency_run.jsonl).
MODE = os.environ.get("EVAL_MODE", "full")
RESULTS = Path(os.environ.get("EVAL_RESULTS_DIR", str(REPO / "evaluation" / "round2" / "results")))

from evaluation.round2.evaluate import context_from_dict, describe, list_metrics  # noqa: E402


class FakeLlm:
    """Test double (EVAL_FAKE_LLM=1): keyword extraction, template narrative and a
    fixed LLM-only answer. Never used for the article results."""

    def __init__(self):
        from app.adapters.llm.groq_recommendation_llm_adapter import GroqRecommendationLlmAdapter
        self._real = GroqRecommendationLlmAdapter()

    def extract_user_context(self, query, now=None, session_id=None):
        return self._real._context_from_keywords(query, now, session_id)

    def generate_grounded_explanation(self, query, context_summary, movies_with_scores, semantic_hint="", query_type=""):
        from app.adapters.llm.groq_recommendation_llm_adapter import ExplanationResult
        text = " ".join(f"**{m['title']}** ({m['releaseDate']})." for m in movies_with_scores)
        return ExplanationResult(text=text, source="llm", judge_score=0.8, judge_status="ok", approved=True)

    def _chat(self, stage, messages, temperature, max_tokens, json_mode=False, timeout=None):
        return json.dumps({"movies": [{"title": "Toy Story", "year": 1995}, {"title": "Se7en", "year": 1995},
                                      {"title": "Nonexistent Film", "year": 2020}]})


class BudgetExceeded(RuntimeError):
    pass


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, cwd=REPO).stdout.strip()


SYSTEM_FILES = ("moviq", "moviq_lambda", "popularity", "content_no_ontology", "llm_only", "latency_run")
# Files that only count toward the Groq budget (never mark a query as done).
BUDGET_ONLY_FILES = ("invalid_attempts", "duplicate_reruns", "superseded_q3", "judge_inspection")


def done_key(r: dict) -> tuple:
    """Resume key. MOVIQ records store lambda = 0.7 but are looked up with None
    (bug fixed after the first resume, see CHANGELOG Phase 6)."""
    lam = r.get("lambda") if r["system"] == "moviq_lambda" else None
    return (r["system"], r["scenario"], r["repetition"], lam)


def load_done() -> tuple[set, int]:
    done, calls = set(), 0
    for name in SYSTEM_FILES + BUDGET_ONLY_FILES:
        f = RESULTS / f"{name}.jsonl"
        if not f.exists():
            continue
        for line in f.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            if name in SYSTEM_FILES and r.get("valid"):
                done.add(done_key(r))
            calls += (r.get("llm", {}).get("calls") or 0) if isinstance(r.get("llm"), dict) else 0
    return done, calls


def stored_moviq(sid: str, rep: int) -> dict | None:
    f = RESULTS / "moviq.jsonl"
    if not f.exists():
        return None
    for line in f.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            if r["scenario"] == sid and r["repetition"] == rep and r.get("valid"):
                return r
    return None


def append(system: str, record: dict) -> None:
    with open(RESULTS / f"{system}.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def movie_record(m) -> dict:
    return {
        "uri": m.uri, "title": m.title, "year": m.release_year, "runtime": m.runtime,
        "genres": list(m.genres), "kidFriendly": m.kid_friendly, "rating": m.rating,
        "voteCount": m.vote_count, "ratingBayes": m.rating_bayes,
        "contextScore": m.context_score, "contextMatched": list(m.context_matched),
        "contextPresent": list(m.context_present), "score": m.score, "scoreBranch": m.score_branch,
        "scoreComponents": dict(m.score_components),
    }


def main() -> int:
    from app.adapters.llm.groq_recommendation_llm_adapter import GroqRecommendationLlmAdapter
    from app.adapters.llm.llm_call_log import record_llm_calls
    from app.application.use_cases.recommendation.recommendation_use_case import RecommendationUseCase
    from app.core.config import settings
    from app.core.conversation_context import wants_short_films
    from app.core.eval_metrics import ConstraintSpec
    from app.core.graph_attributes import rating_prior
    from app.core.metrics import default_popularity
    from app.core.profile_service import ProfileService
    from app.core.scorer import select_with_mmr
    from evaluation.baselines import content_no_ontology, llm_only, popularity

    RESULTS.mkdir(parents=True, exist_ok=True)
    done, calls_used = load_done()
    pop, prior = default_popularity(), rating_prior()
    adapter = FakeLlm() if os.environ.get("EVAL_FAKE_LLM") else GroqRecommendationLlmAdapter()
    use_case = RecommendationUseCase(adapter, ProfileService())
    common = {
        "git_commit": git("rev-parse", "HEAD"),
        # Code tree state; the results directory itself is excluded (it changes during a run).
        "git_dirty": bool(git("status", "--porcelain", "--untracked-files=no", "--", ".",
                              ":(exclude)evaluation/round2/results")),
        "model": settings.groq_model,
        "seed": settings.groq_seed,
        "reasoning_effort": settings.groq_reasoning_effort,
        "temperatures": {"extraction": settings.llm_temperature_extraction,
                         "narrative": settings.llm_temperature_narrative,
                         "judge": settings.llm_temperature_judge,
                         "baseline_llm_only": llm_only.TEMPERATURE},
        "rating_prior": {"C": prior.C, "m": prior.m},
        "protocol": "cold-start: new disposable user per query, no history, no archiving",
    }
    print(f"resuming with {len(done)} records done, {calls_used} Groq calls already used", flush=True)

    def check_budget(extra: int = 0) -> None:
        if calls_used + extra > CALL_BUDGET:
            raise BudgetExceeded(f"Groq call budget {CALL_BUDGET} would be exceeded ({calls_used} used)")

    last_start = [0.0]

    def pace() -> None:
        """Wait so that two LLM-using units start at least MIN_INTERVAL_S apart."""
        wait = last_start[0] + MIN_INTERVAL_S - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        last_start[0] = time.monotonic()

    if MODE == "latency":
        try:
            for s_idx, query in enumerate(SCENARIOS):
                sid = f"Q{s_idx + 1}"
                if (ONLY_SCENARIOS and sid not in ONLY_SCENARIOS) or ("moviq_latency", sid, 1, None) in done:
                    continue
                check_budget(5)
                pace()
                user = f"__round2_latency_{uuid.uuid4().hex[:12]}"
                with record_llm_calls() as outer:
                    try:
                        result = use_case._run(query, user, archive=False, compute_gds=False,
                                               mmr_lambda=MOVIQ_LAMBDA, rng=random.Random(1000 + s_idx))
                        err = None
                    except Exception as exc:
                        result, err = None, f"{type(exc).__name__}: {exc}"
                calls_used += outer.n_calls
                summ = outer.summary()
                rec = {**common, "git_commit": git("rev-parse", "HEAD"),
                       "timestamp": datetime.now(timezone.utc).isoformat(), "system": "moviq_latency",
                       "scenario": sid, "repetition": 1, "lambda": None, "query": query, "user_id": user,
                       "valid": err is None, "llm": summ,
                       "rate_limited": summ["rateLimited"] > 0}
                if err:
                    rec["error"] = err
                else:
                    api = result.to_api_dict()
                    rec.update(latency_ms=api["timingsMs"], top5=[m.title for m in result.movies],
                               narrative_quality={k: v for k, v in api["narrativeQuality"].items()
                                                  if k not in ("judgedText",)})
                append("latency_run", rec)
                done.add(("moviq_latency", sid, 1, None))
                print(f"{sid} latency {'ok' if not err else 'INVALID'} | calls {outer.n_calls} "
                      f"(429: {summ['rateLimited']}) (total {calls_used}) | "
                      f"{rec.get('latency_ms', {}).get('total')} ms", flush=True)
        except BudgetExceeded as exc:
            print(f"STOPPED: {exc}", flush=True)
            return 3
        print(f"done | Groq calls used: {calls_used}", flush=True)
        return 0

    try:
        for s_idx, query in enumerate(SCENARIOS):
            sid = f"Q{s_idx + 1}"
            if ONLY_SCENARIOS and sid not in ONLY_SCENARIOS:
                continue
            for rep in range(1, REPETITIONS + 1):
                ts = datetime.now(timezone.utc).isoformat()
                base = {**common, "timestamp": ts, "scenario": sid, "repetition": rep, "query": query}

                # ── MOVIQ ────────────────────────────────────────────────
                moviq_rec = None
                if ("moviq", sid, rep, None) not in done:
                    check_budget(5)
                    pace()
                    user = f"__round2_eval_{uuid.uuid4().hex[:12]}"
                    t0 = time.perf_counter()
                    with record_llm_calls() as outer:
                        try:
                            result = use_case._run(query, user, archive=False, compute_gds=False,
                                                   mmr_lambda=MOVIQ_LAMBDA, rng=random.Random(1000 + s_idx))
                            err = None
                        except Exception as exc:
                            err = f"{type(exc).__name__}: {exc}"
                    calls_used += outer.n_calls
                    if err:
                        rec = {**base, "system": "moviq", "lambda": None, "user_id": user, "valid": False,
                               "error": err, "llm": outer.summary()}
                        append("moviq", rec)
                        print(f"{sid} rep{rep} MOVIQ INVALID: {rec['error']}", flush=True)
                        continue
                    api = result.to_api_dict()
                    ctx = result.context
                    spec = ConstraintSpec.from_context(ctx)
                    uris = [m.uri for m in result.movies]
                    moviq_rec = {
                        **base, "system": "moviq", "lambda": MOVIQ_LAMBDA, "user_id": user, "valid": True,
                        "is_cold_start": api["isColdStart"],
                        "context": api["contextExtracted"], "confidence": ctx.confidence,
                        "kid_filter_applied": api["kidFilterApplied"],
                        "constraints": spec.to_dict(),
                        "strategy_attempts": api["strategyAttempts"], "strategy_used": api["strategyUsed"],
                        "pool_size": api["poolSize"], "context_pool_stats": api["contextPoolStats"],
                        "sparql_executed": api["sparqlQuery"],
                        "top5": [movie_record(m) for m in result.movies],
                        "narrative": api["explanation"], "narrative_quality": api["narrativeQuality"],
                        "verification": api["narrativeVerification"],
                        "metrics": list_metrics("moviq", uris, spec, pop, None),
                        "latency_ms": api["timingsMs"], "wall_ms": int((time.perf_counter() - t0) * 1000),
                        "llm": api["llm"],
                    }
                    append("moviq", moviq_rec)
                    done.add(("moviq", sid, rep, None))
                    print(f"{sid} rep{rep} MOVIQ ok | calls {api['llm']['calls']} (total {calls_used}) | "
                          f"{[m.title for m in result.movies]}", flush=True)

                    # ── λ sensitivity over the same scored pool ─────────────
                    for lam in LAMBDAS:
                        if ("moviq_lambda", sid, rep, lam) in done:
                            continue
                        sel = select_with_mmr(result.scored, 5, mmr_lambda=lam)
                        luris = [m.uri for m in sel]
                        append("moviq_lambda", {
                            **base, "system": "moviq_lambda", "lambda": lam, "valid": True,
                            "pool_size": api["poolSize"], "top5": describe(luris),
                            "metrics": list_metrics("moviq", luris, spec, pop, None),
                            "llm": {"calls": 0},
                        })
                        done.add(("moviq_lambda", sid, rep, lam))

                # Context of this repetition (new run or stored record on resume)
                if moviq_rec is None:
                    moviq_rec = stored_moviq(sid, rep)
                if moviq_rec is None or not moviq_rec.get("valid"):
                    continue
                ctx = context_from_dict(moviq_rec["context"], query)
                spec = ConstraintSpec.from_context(ctx)

                # ── Popularity and content baselines (same context) ─────
                shorts = wants_short_films(ctx)
                for name, fn in (
                    ("popularity", lambda: popularity.recommend(spec, pop, prior, include_shorts=shorts)),
                    ("content_no_ontology", lambda: content_no_ontology.recommend(spec, prior, include_shorts=shorts)),
                ):
                    if (name, sid, rep, None) in done:
                        continue
                    t1 = time.perf_counter()
                    buris = fn()
                    append(name, {
                        **base, "system": name, "lambda": None, "valid": True,
                        "context_source": f"moviq repetition {rep}", "constraints": spec.to_dict(),
                        "top5": describe(buris), "metrics": list_metrics(name, buris, spec, pop, None),
                        "latency_ms": {"total": int((time.perf_counter() - t1) * 1000)},
                        "llm": {"calls": 0},
                    })
                    done.add((name, sid, rep, None))

                # ── LLM-only baseline ────────────────────────────────────
                if ("llm_only", sid, rep, None) not in done:
                    check_budget(1)
                    pace()
                    t1 = time.perf_counter()
                    with record_llm_calls() as recorder:
                        try:
                            out = llm_only.recommend(adapter, query)
                            err = None
                        except Exception as exc:
                            out, err = None, f"{type(exc).__name__}: {exc}"
                    calls_used += recorder.n_calls
                    rec = {**base, "system": "llm_only", "lambda": None, "valid": err is None,
                           "constraints": spec.to_dict(), "llm": recorder.summary(),
                           "latency_ms": {"total": int((time.perf_counter() - t1) * 1000)}}
                    if err:
                        rec["error"] = err
                    else:
                        rec.update(llm_titles=out["llm_titles"], matched=out["matched"],
                                   match_rate=out["match_rate"], top5=describe(out["matched_uris"]),
                                   metrics=list_metrics("llm_only", out["matched_uris"], spec, pop, None))
                    append("llm_only", rec)
                    done.add(("llm_only", sid, rep, None))
                    print(f"{sid} rep{rep} LLM-only {'ok' if not err else 'INVALID'} | match "
                          f"{out['match_rate'] if out else '-'} (total calls {calls_used})", flush=True)
    except BudgetExceeded as exc:
        print(f"STOPPED: {exc}", flush=True)
        return 3
    print(f"done | Groq calls used: {calls_used}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
