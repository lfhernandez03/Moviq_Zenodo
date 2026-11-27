from __future__ import annotations

import logging
from datetime import datetime

from app.core.context_compatibility import ContextMatch, context_dimensions, contextual_compatibility
from app.domain.entities.recommendation_models import Movie, UserContext, UserProfile

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Tuning constants
# ---------------------------------------------------------------------------
_MMR_LAMBDA = 0.7          # trade-off relevance vs diversity (higher = more relevant)
# Round 2 (2.2): movie:hasRating is the MovieLens mean rating, scale 0–5
# (Fuseki: min 0.75, max 5.0, mean 3.30 over 5,000 movies). It used to be
# divided by 10, which capped the rating component at 0.5.
_RATING_MIN = 0.0
_RATING_MAX = 5.0


class RatingScaleError(ValueError):
    """A rating outside [_RATING_MIN, _RATING_MAX]: the data is not on the expected scale."""


def check_rating_scale(ratings) -> None:
    """Fail loudly if any rating is outside the expected 0–5 scale."""
    bad = [r for r in ratings if r is not None and not (_RATING_MIN <= float(r) <= _RATING_MAX)]
    if bad:
        raise RatingScaleError(
            f"{len(bad)} rating(s) outside [{_RATING_MIN}, {_RATING_MAX}] (e.g. {bad[:3]}); "
            "movie:hasRating is expected on the MovieLens 0–5 scale"
        )
_YEAR_BASELINE = 1990      # movies at/before this year get freshness ≈ 0
_CURRENT_YEAR = datetime.utcnow().year

_MOVIE_NS = "http://www.semanticweb.org/movierecommendation/ontologies/2025/movie-ontology#"

# ---------------------------------------------------------------------------
# Network metrics cache (populated once per batch of candidates)
# ---------------------------------------------------------------------------

# {movie_uri: {"betweenness": float, "clustering": float, "degree": float}}
_NETWORK_CACHE: dict[str, dict[str, float]] = {}

# {movie_uri: cluster_id_string_or_None}
_CLUSTER_CACHE: dict[str, str | None] = {}


def _bulk_fetch_network_scores(uris: list[str]) -> None:
    """Fetch Phase 6 network metrics for all uncached URIs in one SPARQL query.

    Results are stored in ``_NETWORK_CACHE``.  URIs with no metrics in Fuseki
    are cached as empty dicts so they are not re-queried on the next request.
    """
    missing = [u for u in uris if u not in _NETWORK_CACHE]
    if not missing:
        return

    try:
        from app.core.fuseki_client import execute_select_query  # local import avoids circular dep at startup

        values_clause = " ".join(f"<{u}>" for u in missing)
        rows = execute_select_query(
            f"PREFIX movie: <{_MOVIE_NS}>\n"
            "SELECT ?movie ?betweenness ?clustering ?degree WHERE {\n"
            f"  VALUES ?movie {{ {values_clause} }}\n"
            "  OPTIONAL { ?movie movie:betweennessCentrality ?betweenness }\n"
            "  OPTIONAL { ?movie movie:clusteringCoefficient ?clustering }\n"
            "  OPTIONAL { ?movie movie:degreeCentrality ?degree }\n"
            "}"
        )
        uri_scores: dict[str, dict[str, float]] = {}
        for row in rows:
            uri = row.get("movie", "")
            if not uri:
                continue
            try:
                uri_scores[uri] = {
                    "betweenness": float(row.get("betweenness") or 0.0),
                    "clustering": float(row.get("clustering") or 0.0),
                    "degree": float(row.get("degree") or 0.0),
                }
            except (ValueError, TypeError):
                uri_scores[uri] = {}
        for uri in missing:
            _NETWORK_CACHE[uri] = uri_scores.get(uri, {})
    except Exception as exc:
        logger.debug("Network scores fetch skipped: %s", exc)
        for uri in missing:
            _NETWORK_CACHE[uri] = {}


def _bulk_fetch_cluster_ids(uris: list[str]) -> None:
    """Fetch Louvain cluster IDs for uncached URIs in one SPARQL query.

    Results stored in ``_CLUSTER_CACHE``. Same pattern as _bulk_fetch_network_scores.
    """
    missing = [u for u in uris if u not in _CLUSTER_CACHE]
    if not missing:
        return
    try:
        from app.core.fuseki_client import execute_select_query
        values_clause = " ".join(f"<{u}>" for u in missing)
        rows = execute_select_query(
            f"PREFIX movie: <{_MOVIE_NS}>\n"
            "SELECT ?movie ?clusterId WHERE {\n"
            f"  VALUES ?movie {{ {values_clause} }}\n"
            "  OPTIONAL { ?movie movie:belongsToCluster ?clusterId }\n"
            "}"
        )
        found: dict[str, str | None] = {u: None for u in missing}
        for row in rows:
            uri = row.get("movie", "")
            cid = str(row.get("clusterId", "")).strip()
            if uri:
                found[uri] = cid if cid else None
        _CLUSTER_CACHE.update(found)
    except Exception as exc:
        logger.debug("Cluster ID fetch skipped: %s", exc)
        for u in missing:
            _CLUSTER_CACHE[u] = None


def _graph_affinity(
    movie: Movie,
    dominant_cluster_ids: set[str],
    adjacent_cluster_ids: set[str],
) -> float:
    """Topological affinity of a movie to the user's graph profile.

    1.0 — movie is in one of the user's dominant clusters.
    0.5 — movie is in an unexplored adjacent cluster (serendipity zone).
    0.0 — movie is outside the user's known graph neighbourhood.

    Returns 0.0 when both sets are empty (feature disabled / no cluster data).
    """
    if not dominant_cluster_ids and not adjacent_cluster_ids:
        return 0.0
    cid = movie.cluster_id or _CLUSTER_CACHE.get(movie.uri)
    if cid is None:
        return 0.0
    if cid in dominant_cluster_ids:
        return 1.0
    if cid in adjacent_cluster_ids:
        return 0.5
    return 0.0


def _compute_serendipity(
    movie: Movie, network: dict[str, float], compatibility: float | None = None
) -> float:
    """Topological serendipity score for a single movie.

    Formula (from the architecture plan):
        serendipity = compatibility
                      x (1 - clustering)    # low clustering = bridge node
                      x betweenness         # connects different communities
                      x (1 - degree)        # anti-popularity bias

    The raw product is tiny (three sub-unit values multiplied), so it is
    scaled up by 3x and clamped to [0, 1].

    Returns 0.0 when network metrics are unavailable.
    ``compatibility`` (round 2): the query-time contextual compatibility; when
    None the static ``movie.compatibility_score`` is used (legacy behaviour).
    """
    if not network:
        return 0.0
    betweenness = network.get("betweenness", 0.0)
    clustering = network.get("clustering", 0.0)
    degree = network.get("degree", 0.0)
    if betweenness == 0.0:
        return 0.0
    if compatibility is None:
        compatibility = movie.compatibility_score or 0.0
    raw = compatibility * (1.0 - clustering) * betweenness * (1.0 - degree)
    return min(raw * 3.0, 1.0)


# ---------------------------------------------------------------------------
# Individual scoring components
# ---------------------------------------------------------------------------

def _norm_rating(rating: float | None) -> float:
    """Normalise a 0–5 rating to 0–1 (round 2, 2.2)."""
    if rating is None or rating <= 0:
        return 0.0
    check_rating_scale([rating])
    return rating / _RATING_MAX


def _freshness(release_year: str | None) -> float:
    """Linear scale: _YEAR_BASELINE → 0.0, current year → 1.0.

    Unknown year returns a neutral 0.35 so missing data is not strongly
    penalised but fresh films are still rewarded.
    """
    if release_year is None:
        return 0.35
    try:
        year = int(str(release_year)[:4])
    except (ValueError, TypeError):
        return 0.35
    span = max(1, _CURRENT_YEAR - _YEAR_BASELINE)
    return max(0.0, min(1.0, (year - _YEAR_BASELINE) / span))


_GENRE_ALIASES: dict[str, str] = {
    "family": "children",
    "science fiction": "sci-fi",
    "sci fi": "sci-fi",
    "scifi": "sci-fi",
    "kids": "children",
    "children's": "children",
}


def _movie_genre_set(movie: Movie) -> set[str]:
    """Lower-cased full genre set (round 2); falls back to the row genre."""
    if movie.genres:
        return {g.strip().lower() for g in movie.genres if g}
    return {movie.genre.strip().lower()} if movie.genre else set()


def _matched_requested_genre(movie: Movie, ctx: UserContext) -> str | None:
    """First requested genre present in the movie's genre set (original casing)."""
    if not ctx.genres:
        return None
    movie_genres = _movie_genre_set(movie)
    lookup = {g.strip().lower(): g for g in (movie.genres or ((movie.genre,) if movie.genre else ()))}
    for g in ctx.genres:
        g_lower = g.strip().lower()
        normalised = _GENRE_ALIASES.get(g_lower, g_lower)
        for candidate in (normalised, g_lower):
            if candidate in movie_genres:
                return lookup.get(candidate, candidate)
    return None


def _genre_match(movie: Movie, ctx: UserContext) -> float:
    """1.0 if ANY genre of the movie matches a requested genre, 0.0 otherwise.

    Round 2 (2.8): uses the full ``hasMainGenre`` set, so the score no longer
    depends on which SPARQL row (one per genre) survives deduplication.
    Applies the same NLU→ontology normalisation used in query_strategy so that
    ctx.genres = ["Family"] correctly matches "Children".
    """
    return 1.0 if _matched_requested_genre(movie, ctx) else 0.0


def _novelty(movie: Movie, profile: UserProfile) -> float:
    """Prefer genres underrepresented in the user's history.

    Returns 1 − genre_weight so a heavily-watched genre scores lower for
    novelty (nudging the system toward variety).  Returns neutral 0.5 when
    profile has no history or the movie has no genre.
    """
    if not profile.genre_weights or not movie.genre:
        return 0.5
    weight = profile.genre_weights.get(movie.genre, 0.0)
    return max(0.0, 1.0 - weight)


# ---------------------------------------------------------------------------
# Main scoring formula
# ---------------------------------------------------------------------------


# Branch weights (unchanged from the thesis version; every branch sums to 1.00).
BRANCH_WEIGHTS: dict[str, dict[str, float]] = {
    "A_graph_rag":   {"rating": 0.35, "semantic": 0.25, "affinity": 0.20, "freshness": 0.10, "novelty": 0.10},
    "B_serendipity": {"rating": 0.35, "semantic": 0.25, "serendipity": 0.20, "freshness": 0.10, "novelty": 0.10},
    "C_semantic":    {"rating": 0.30, "semantic": 0.25, "genre_match": 0.25, "freshness": 0.10, "novelty": 0.10},
    "D_fallback":    {"rating": 0.55, "genre_match": 0.25, "freshness": 0.10, "novelty": 0.10},
}


def _compute_score(
    movie: Movie,
    ctx: UserContext,
    profile: UserProfile,
    network: dict[str, float] | None = None,
    dominant_cluster_ids: set[str] | None = None,
    adjacent_cluster_ids: set[str] | None = None,
    context_match: ContextMatch | None = None,
    prior: "RatingPrior | None" = None,
) -> float:
    """Composite relevance score for a single movie candidate.

    Rating component (round 2, 2.19): with a ``prior`` and a known vote count v,
    rating = bayes(R, v) / 5 with bayes = (v·R + m·C) / (v + m); otherwise R / 5.

    Branches (weights in ``BRANCH_WEIGHTS``):
      A  graph RAG    0.35·rating + 0.25·semantic + 0.20·graph_affinity + 0.10·freshness + 0.10·novelty
      B  serendipity  0.35·rating + 0.25·semantic + 0.20·serendipity    + 0.10·freshness + 0.10·novelty
      C  semantic     0.30·rating + 0.25·semantic + 0.25·genre_match    + 0.10·freshness + 0.10·novelty
      D  fallback     0.55·rating                 + 0.25·genre_match    + 0.10·freshness + 0.10·novelty

    Round 2 (2.6): ``semantic`` is the query-time contextual compatibility
    C(m, q) from ``context_compatibility`` (fraction of the query's contextual
    dimensions matched by the movie's bridge values), not the static
    ``bridge:compatibilityScore``. The semantic branches (A, B, C) apply when
    the query has at least one contextual dimension, even if C(m, q) = 0 for
    this movie; D applies when the query has none. Serendipity uses C(m, q)
    as its compatibility factor.

    When ``context_match`` is None (legacy callers and tests), the previous
    behaviour is kept: semantic = static compatibility_score, semantic
    branches only when it is > 0.

    Side effect: stores ``score``, ``score_branch`` and ``score_components``
    on the movie.
    """
    rating_raw = _norm_rating(movie.rating)
    rating = rating_raw
    if prior is not None and movie.rating is not None and movie.vote_count:
        from app.core.graph_attributes import bayesian_rating
        movie.rating_bayes = bayesian_rating(movie.rating, movie.vote_count, prior)
        rating = _norm_rating(movie.rating_bayes)
    fresh = _freshness(movie.release_year)
    novel = _novelty(movie, profile)
    genre = _genre_match(movie, ctx)

    if context_match is not None:
        semantic_available = context_match.score is not None
        semantic = context_match.score or 0.0
    else:
        semantic = movie.compatibility_score or 0.0
        if not semantic and movie.semantic_scores:
            semantic = float(movie.semantic_scores.get("overallCompatibility", 0.0))
        semantic_available = semantic > 0.0

    components = {
        "rating": rating, "semantic": semantic, "genre_match": genre,
        "freshness": fresh, "novelty": novel,
    }
    if rating != rating_raw:
        components["rating_raw"] = rating_raw  # informative only, not weighted
    branch = "D_fallback"
    if semantic_available:
        affinity = _graph_affinity(movie, dominant_cluster_ids or set(), adjacent_cluster_ids or set())
        components["affinity"] = affinity
        if affinity > 0.0:
            branch = "A_graph_rag"
        else:
            serendipity = 0.0
            if network:
                serendipity = _compute_serendipity(movie, network, compatibility=semantic)
                movie.serendipity_score = round(serendipity, 4)
                components["serendipity"] = serendipity
            branch = "B_serendipity" if serendipity > 0.0 else "C_semantic"

    weights = BRANCH_WEIGHTS[branch]
    score = sum(w * components.get(k, 0.0) for k, w in weights.items())
    movie.score = score
    movie.score_branch = branch
    movie.score_components = {k: round(v, 6) for k, v in components.items()}
    return score


# ---------------------------------------------------------------------------
# MMR diversity selection
# ---------------------------------------------------------------------------

def _similarity(a: Movie, b: Movie) -> float:
    """Jaccard similarity of the full ``hasMainGenre`` sets (round 2, 2.8).

    sim(a, b) = |G_a ∩ G_b| / |G_a ∪ G_b|; 0 when both sets are empty.
    Before round 2 it was 0.7 for "same row genre" and 0.3 − 0.3·|Δcompat|
    otherwise; since deduplication labelled every movie with the requested
    genre, it was constant and λ had no effect.
    """
    ga, gb = _movie_genre_set(a), _movie_genre_set(b)
    union = ga | gb
    if not union:
        return 0.0
    return len(ga & gb) / len(union)


def _mmr_select(scored: list[tuple[Movie, float]], n: int, lam: float = _MMR_LAMBDA) -> list[Movie]:
    """Maximum Marginal Relevance selection.

    Iteratively picks the candidate that maximises:
        MMR = λ·relevance − (1−λ)·max_similarity_to_selected
    The first pick is the highest-scoring candidate. Ties keep input order.
    """
    if len(scored) <= n:
        return [m for m, _ in scored]

    selected: list[tuple[Movie, float]] = [scored[0]]
    remaining: list[tuple[Movie, float]] = list(scored[1:])

    while len(selected) < n and remaining:
        best_idx = 0
        best_mmr = float("-inf")

        for i, (cand, cand_score) in enumerate(remaining):
            max_sim = max(_similarity(cand, sel) for sel, _ in selected)
            mmr = lam * cand_score - (1.0 - lam) * max_sim
            if mmr > best_mmr:
                best_mmr = mmr
                best_idx = i

        selected.append(remaining.pop(best_idx))

    return [m for m, _ in selected]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def _apply_attributes(movie: Movie, attrs) -> None:
    """Copy graph attributes onto the Movie (only fills what the row lacks)."""
    if attrs is None:
        return
    movie.genres = tuple(attrs.genres)
    movie.directors = tuple(attrs.directors)
    movie.plot_summary = attrs.plot_summary
    if attrs.vote_count is not None:
        movie.vote_count = attrs.vote_count
    if movie.runtime is None and attrs.runtime is not None:
        movie.runtime = attrs.runtime
    if movie.rating is None and attrs.rating is not None:
        movie.rating = attrs.rating
    if movie.release_year is None and attrs.year is not None:
        movie.release_year = str(attrs.year)
    if movie.kid_friendly is None and attrs.kid_friendly is not None:
        movie.kid_friendly = attrs.kid_friendly
    if attrs.title:
        movie.title = attrs.title


def score_candidates(
    candidates: list[dict],
    ctx: UserContext,
    profile: UserProfile,
    dominant_cluster_ids: list[str] | None = None,
    adjacent_cluster_ids: list[str] | None = None,
    attributes: dict | None = None,
    prior=None,
) -> list[tuple[Movie, float]]:
    """Parse, deduplicate by URI, enrich with graph attributes and score.

    Returns ``(movie, score)`` sorted by score (desc; ties by URI). Splitting
    this from the MMR lets the λ sensitivity analysis re-run only the MMR.
    ``prior`` (RatingPrior) is fetched from the graph when any candidate has a
    vote count and none is given (Bayesian rating, 2.19).
    """
    if not candidates:
        return []

    # Deduplicate by URI: SPARQL returns one row per genre. Round 2 (2.8):
    # all per-movie values used by the scorer come from the graph attributes,
    # so the surviving row does not matter (first row is kept).
    by_uri: dict[str, Movie] = {}
    for row in candidates:
        try:
            movie = Movie.from_fuseki_row(row)
        except Exception:
            continue
        if movie.uri and movie.uri not in by_uri:
            by_uri[movie.uri] = movie
    parsed = list(by_uri.values())
    if not parsed:
        return []

    if attributes is None:
        from app.core.graph_attributes import fetch_attributes
        attributes = fetch_attributes([m.uri for m in parsed])
    for movie in parsed:
        _apply_attributes(movie, attributes.get(movie.uri))

    # Round 2 (2.2): fail if the data is not on the 0–5 scale.
    check_rating_scale([m.rating for m in parsed])
    if prior is None and any(m.vote_count for m in parsed):
        from app.core.graph_attributes import rating_prior
        prior = rating_prior()

    _bulk_fetch_network_scores([m.uri for m in parsed])
    if dominant_cluster_ids or adjacent_cluster_ids:
        no_cluster = [m.uri for m in parsed if m.cluster_id is None]
        if no_cluster:
            _bulk_fetch_cluster_ids(no_cluster)
    dom_set = set(dominant_cluster_ids or [])
    adj_set = set(adjacent_cluster_ids or [])

    dims = context_dimensions(ctx)
    scored: list[tuple[Movie, float]] = []
    for movie in parsed:
        attrs = attributes.get(movie.uri)
        values = {
            "mood": attrs.moods if attrs else frozenset(),
            "companion": attrs.companions if attrs else frozenset(),
            "energy": attrs.energy if attrs else frozenset(),
            "time": attrs.times if attrs else frozenset(),
        }
        match = contextual_compatibility(dims, values)
        movie.context_score = match.score
        movie.context_matched = match.matched
        movie.context_present = match.present
        # Display genre: the requested genre if the movie has it, else the first.
        movie.genre = _matched_requested_genre(movie, ctx) or (movie.genres[0] if movie.genres else movie.genre)
        score = _compute_score(
            movie, ctx, profile,
            network=_NETWORK_CACHE.get(movie.uri),
            dominant_cluster_ids=dom_set,
            adjacent_cluster_ids=adj_set,
            context_match=match,
            prior=prior,
        )
        scored.append((movie, score))

    scored.sort(key=lambda x: (-x[1], x[0].uri))
    return scored


def score_and_select(
    candidates: list[dict],
    ctx: UserContext,
    profile: UserProfile,
    n: int = 5,
    mmr_lambda: float | None = None,
    dominant_cluster_ids: list[str] | None = None,
    adjacent_cluster_ids: list[str] | None = None,
    attributes: dict | None = None,
    prior=None,
) -> list[Movie]:
    """Convert raw SPARQL rows → Movie objects, score, and select top-n with MMR.

    Args:
        candidates: Raw row dicts from Fuseki (as returned by execute_select_query).
        ctx:        UserContext for the current request.
        profile:    UserProfile for novelty computation.
        n:          How many movies to return.
        attributes: Optional ``{uri: MovieAttributes}``; fetched from Fuseki if None.

    Returns:
        Up to ``n`` Movie objects, diverse and ranked.
    """
    scored = score_candidates(
        candidates, ctx, profile,
        dominant_cluster_ids=dominant_cluster_ids,
        adjacent_cluster_ids=adjacent_cluster_ids,
        attributes=attributes,
        prior=prior,
    )
    if not scored:
        return []
    lam = mmr_lambda if mmr_lambda is not None else _MMR_LAMBDA
    return _mmr_select(scored, n, lam=lam)


def select_with_mmr(scored: list[tuple[Movie, float]], n: int = 5, mmr_lambda: float | None = None) -> list[Movie]:
    """Public MMR step over the output of ``score_candidates`` (λ sensitivity)."""
    lam = mmr_lambda if mmr_lambda is not None else _MMR_LAMBDA
    return _mmr_select(scored, n, lam=lam)


def context_pool_stats(scored: list[tuple[Movie, float]]) -> dict:
    """How many pool candidates have C(m,q) < 1, and in which dimension (round 2).

    ``unmatched_by_dimension`` counts, per contextual dimension present in the
    query, the candidates whose bridge values do not contain the query value.
    """
    movies = [m for m, _ in scored]
    with_score = [m for m in movies if m.context_score is not None]
    unmatched: dict[str, int] = {}
    for m in with_score:
        for d in m.context_present:
            if d not in m.context_matched:
                unmatched[d] = unmatched.get(d, 0) + 1
    return {
        "pool_size": len(movies),
        "dimensions_present": list(with_score[0].context_present) if with_score else [],
        "n_c_below_1": sum(1 for m in with_score if m.context_score < 1.0),
        "n_c_zero": sum(1 for m in with_score if m.context_score == 0.0),
        "unmatched_by_dimension": unmatched,
    }
