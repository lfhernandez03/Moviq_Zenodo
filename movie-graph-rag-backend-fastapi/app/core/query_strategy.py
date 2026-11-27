from __future__ import annotations

import random

from app.core.conversation_context import requires_kid_filter, wants_short_films
from app.domain.entities.recommendation_models import UserContext, UserProfile
from app.core.ontology_query_builder import (
    build_cross_ontology_sparql_from_signals,
    hard_constraint_filters,
    translate_mood,
    translate_companion,
    translate_energy,
)

# ---------------------------------------------------------------------------
# Prefixes shared by all queries in this module
# ---------------------------------------------------------------------------
_PREFIXES = (
    "PREFIX movie: <http://www.semanticweb.org/movierecommendation/ontologies/2025/movie-ontology#>\n"
    "PREFIX bridge: <http://www.semanticweb.org/movierecommendation/ontologies/2025/bridge-ontology#>\n"
    "PREFIX schema1: <http://schema.org/>\n"
    "PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>\n"
)

# Full SELECT projection — same columns every strategy returns so Scorer always
# has the same fields regardless of which strategy fired.
_SELECT_COLS = (
    "SELECT DISTINCT ?movie ?title ?genreName ?runtime ?rating ?posterUrl\n"
    "                ?releaseDate ?compatibilityScore ?moodMatchScore ?socialMatchScore\n"
    "                ?energyMatchScore ?timeMatchScore ?kidFriendly\n"
)

_OPTIONAL_BLOCK = (
    "  OPTIONAL { ?movie movie:hasMainGenre/movie:genreName ?genreName }\n"
    "  OPTIONAL { ?movie movie:runtime ?runtime }\n"
    "  OPTIONAL { ?movie movie:hasRating ?rating }\n"
    "  OPTIONAL { ?movie schema1:image ?posterUrl }\n"
    "  OPTIONAL { ?movie movie:releaseDate ?releaseDate }\n"
    "  OPTIONAL { ?movie bridge:compatibilityScore ?compatibilityScore }\n"
    "  OPTIONAL { ?movie bridge:moodMatchScore ?moodMatchScore }\n"
    "  OPTIONAL { ?movie bridge:socialMatchScore ?socialMatchScore }\n"
    "  OPTIONAL { ?movie bridge:energyMatchScore ?energyMatchScore }\n"
    "  OPTIONAL { ?movie bridge:timeMatchScore ?timeMatchScore }\n"
    "  OPTIONAL { ?movie bridge:isKidFriendly ?kidFriendly }\n"
)

# Géneros confirmados en la ontología — usados para diversificar cold start
_COLD_START_GENRES = [
    "Action", "Drama", "Comedy", "Thriller", "Animation",
    "Romance", "Sci-Fi", "Horror", "Children", "Adventure",
]


def _broad_sparql(hard_filters: str = "") -> str:
    """Broadest fallback: no soft filters, only the hard constraints (round 2)."""
    return (
        _PREFIXES
        + _SELECT_COLS
        + "WHERE {\n"
        + "  ?movie rdf:type movie:FeatureFilm ; movie:hasTitle ?title .\n"
        + _OPTIONAL_BLOCK
        + hard_filters
        + "}\n"
        + "ORDER BY DESC(?compatibilityScore) DESC(?rating)\n"
        + "LIMIT 50"
    )


# Kept for backward compatibility (tests / scripts that import it).
_BROAD_SPARQL = _broad_sparql()


def _with_movie_types(sparql: str, include_shorts: bool) -> str:
    """Round 2 (2.17): short films (movie:ShortFilm, runtime < 40 min) are
    excluded by default; when the query asks for them explicitly the type
    pattern accepts both FeatureFilm and ShortFilm."""
    if not include_shorts:
        return sparql
    sparql = sparql.replace("?movie rdf:type movie:FeatureFilm", "?movie rdf:type ?_mtype")
    return sparql.replace("WHERE {\n", "WHERE {\n  VALUES ?_mtype { movie:FeatureFilm movie:ShortFilm }\n", 1)


def _esc(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


# ---------------------------------------------------------------------------
# Genre name normalisation
# ---------------------------------------------------------------------------
# The NLU sometimes returns genre names that differ from the exact
# literals stored in the movie ontology.  Map known mismatches here.
_GENRE_ALIASES: dict[str, str] = {
    "family": "Children",           # NLU: "Family"  → ontology: "Children"
    "science fiction": "Sci-Fi",    # NLU: "Science Fiction" → ontology: "Sci-Fi"
    "sci fi": "Sci-Fi",
    "scifi": "Sci-Fi",
    "kids": "Children",
    "children's": "Children",
}


def _normalize_genre(genre: str) -> str:
    """Map NLU genre names to the exact literals used in the movie ontology."""
    return _GENRE_ALIASES.get(genre.strip().lower(), genre)


def _genre_filter_sparql(
    genres: list[str],
    excluded: set[str],
    hard_kid_filter: bool,
    runtime_max: int | None,
    year_range: tuple[int, int] | None = None,
) -> str:
    """SELECT filtered by genre names — fallback when no mood/companion signals."""
    genre_values = ", ".join(f'"{_esc(_normalize_genre(g))}"' for g in genres if str(g).strip())
    genre_filter = f"  FILTER(?genreName IN ({genre_values}))\n" if genre_values else ""

    hard_filters = hard_constraint_filters(
        kid_filter=hard_kid_filter, year_range=year_range, exclusions=excluded,
        runtime_max=runtime_max,
    )

    return (
        _PREFIXES
        + _SELECT_COLS
        + "WHERE {\n"
        + "  ?movie rdf:type movie:FeatureFilm ; movie:hasTitle ?title .\n"
        + _OPTIONAL_BLOCK
        + genre_filter
        + hard_filters
        + "}\n"
        + "ORDER BY DESC(?compatibilityScore) DESC(?rating)\n"
        + "LIMIT 40"
    )


# Community strategy SELECT — adds ?clusterId so Movie.from_fuseki_row can populate cluster_id.
# Intentionally NOT using _SELECT_COLS so the extra column doesn't break other strategies.
_COMMUNITY_SELECT_COLS = (
    "SELECT DISTINCT ?movie ?title ?genreName ?runtime ?rating ?posterUrl\n"
    "                ?releaseDate ?compatibilityScore ?moodMatchScore ?socialMatchScore\n"
    "                ?energyMatchScore ?timeMatchScore ?kidFriendly ?clusterId\n"
)


def _community_sparql(
    cluster_ids: list[str],
    mood_es: str | None,
    hard_kid_filter: bool,
    runtime_max: int | None,
    excluded: set[str],
    year_range: tuple[int, int] | None = None,
    limit: int = 40,
) -> str:
    """Movies from the given Louvain clusters, optionally filtered by mood.

    Projects ?clusterId so scorer can compute graph_affinity without an extra query.
    """
    values_clause = " ".join(f'"{_esc(c)}"' for c in cluster_ids)
    mood_filter = f'  ?movie bridge:compatibleMood "{_esc(mood_es)}" .\n' if mood_es else ""
    hard_filters = hard_constraint_filters(
        kid_filter=hard_kid_filter, year_range=year_range, exclusions=excluded,
        runtime_max=runtime_max,
    )
    return (
        _PREFIXES
        + _COMMUNITY_SELECT_COLS
        + "WHERE {\n"
        + f"  VALUES ?clusterId {{ {values_clause} }}\n"
        + "  ?movie rdf:type movie:FeatureFilm ; movie:hasTitle ?title ;\n"
        + "         movie:belongsToCluster ?clusterId .\n"
        + _OPTIONAL_BLOCK
        + mood_filter
        + hard_filters
        + "}\n"
        + "ORDER BY DESC(?compatibilityScore) DESC(?rating)\n"
        + f"LIMIT {limit}"
    )


def _community_profile_sparql(cluster_ids, mood_es, hard_kid_filter, runtime_max, excluded,
                              year_range=None, limit: int = 40) -> str:
    """Movies from the user's dominant Louvain clusters."""
    return _community_sparql(cluster_ids, mood_es, hard_kid_filter, runtime_max, excluded,
                             year_range=year_range, limit=limit)


def _community_adjacent_sparql(cluster_ids, mood_es, hard_kid_filter, runtime_max, excluded,
                               year_range=None, limit: int = 40) -> str:
    """Movies from unexplored adjacent Louvain clusters — serendipity / exploration path."""
    return _community_sparql(cluster_ids, mood_es, hard_kid_filter, runtime_max, excluded,
                             year_range=year_range, limit=limit)


def _centrality_ranking_sparql(
    genre: str | None = None,
    limit: int = 50,
    offset: int = 0,
    hard_filters: str = "",
) -> str:
    """Movies ordered by rating + bridge score — used as cold-start ranking.

    When ``genre`` is provided the query is restricted to that genre so cold-start
    users that did express a genre preference still receive relevant results.
    ``offset`` allows paginating the ranking to surface different movies across requests.
    ``hard_filters`` (round 2) carries the hard constraints of the query.
    """
    genre_filter = (
        f'  FILTER(?genreName = "{_esc(genre)}")\n' if genre else ""
    )
    offset_clause = f"OFFSET {offset}\n" if offset > 0 else ""
    return (
        _PREFIXES
        + _SELECT_COLS
        + "WHERE {\n"
        + "  ?movie rdf:type movie:FeatureFilm ; movie:hasTitle ?title .\n"
        + "  ?movie movie:hasMainGenre ?_genre .\n"
        + "  ?_genre movie:genreName ?genreName .\n"
        + genre_filter
        + "  OPTIONAL { ?movie movie:runtime ?runtime }\n"
        + "  OPTIONAL { ?movie movie:hasRating ?rating }\n"
        + "  OPTIONAL { ?movie schema1:image ?posterUrl }\n"
        + "  OPTIONAL { ?movie movie:releaseDate ?releaseDate }\n"
        + "  OPTIONAL { ?movie bridge:compatibilityScore ?compatibilityScore }\n"
        + "  OPTIONAL { ?movie bridge:moodMatchScore ?moodMatchScore }\n"
        + "  OPTIONAL { ?movie bridge:socialMatchScore ?socialMatchScore }\n"
        + "  OPTIONAL { ?movie bridge:energyMatchScore ?energyMatchScore }\n"
        + "  OPTIONAL { ?movie bridge:timeMatchScore ?timeMatchScore }\n"
        + "  OPTIONAL { ?movie bridge:isKidFriendly ?kidFriendly }\n"
        + hard_filters
        + "}\n"
        + "ORDER BY DESC(?rating) DESC(?compatibilityScore)\n"
        + offset_clause
        + f"LIMIT {limit}"
    )


def build_strategy(
    ctx: UserContext,
    profile: UserProfile,
    dominant_cluster_ids: list[str] | None = None,
    adjacent_cluster_ids: list[str] | None = None,
    rng: random.Random | None = None,
) -> list[tuple[str, str]]:
    """Return an ordered list of ``(name, sparql)`` attempts for the pipeline.

    The executor tries each in order until ``min_results`` rows are found.
    Strategies progress from most-specific (full ontology match) to broadest
    (no soft filters, sorted by rating).

    Round 2: the hard constraints (kid filter 2.1, year range 2.5, genre and
    title exclusions 2.13) are applied in EVERY strategy, including
    ``centrality_ranking`` and ``broad``. The runtime limit keeps its previous
    behaviour (relaxed in ``ontology_mood_companion`` and
    ``ontology_companion_only``). ``rng`` makes the cold-start genre sample
    reproducible; without it the module-level ``random`` is used, as before.

    Cold-start users with no query signals get centrality-ranked results first.
    """
    excluded: set[str] = {str(e).strip().lower() for e in ctx.exclusions if str(e).strip()}

    # Translate NLU values → bridge vocabulary
    mood_es = translate_mood(ctx.mood)
    companion_es = translate_companion(
        ctx.companion,
        ctx.has_children or ctx.children_age_hint == "young",
    )
    energy_es = translate_energy(ctx.energy)

    # Round 2 (2.1): hard kid filter when the regex detects young children OR
    # the LLM reports hasChildren (unless the children are teens/adults).
    hard_kid_filter = requires_kid_filter(ctx)
    year_range = tuple(ctx.year_range) if ctx.year_range else None
    hard_filters = hard_constraint_filters(
        kid_filter=hard_kid_filter, year_range=year_range, exclusions=excluded,
        runtime_max=ctx.runtime_max,
    )
    include_shorts = wants_short_films(ctx)

    has_strong_signal = bool(mood_es or companion_es or ctx.genres)

    # Cold start with no signal → genre-stratified queries for diversity
    if profile.is_cold_start and not has_strong_signal:
        sampler = rng if rng is not None else random
        shuffled = sampler.sample(_COLD_START_GENRES, k=min(4, len(_COLD_START_GENRES)))
        strategies: list[tuple[str, str]] = []
        for g in shuffled:
            strategies.append((
                f"cold_start_{g.lower()}",
                _centrality_ranking_sparql(genre=g, limit=15, hard_filters=hard_filters),
            ))
        strategies.append(("centrality_ranking", _centrality_ranking_sparql(hard_filters=hard_filters)))
        strategies.append(("broad", _broad_sparql(hard_filters)))
        return [(n, _with_movie_types(s, include_shorts)) for n, s in strategies]

    attempts: list[tuple[str, str]] = []

    # Normalised genre list for SPARQL filters (NLU → ontology literals)
    norm_genres = [_normalize_genre(g) for g in ctx.genres] if ctx.genres else None

    common = dict(
        has_children=hard_kid_filter,
        excluded_normalized=excluded,
        genres=norm_genres,
        year_range=year_range,
        runtime_max=ctx.runtime_max,   # hard in every strategy (2.18)
    )

    # ── 1. ontology_full: mood + companion + energy + genre + optional kid ──
    if mood_es and companion_es:
        attempts.append((
            "ontology_full",
            build_cross_ontology_sparql_from_signals(
                mood_es=mood_es, companion_es=companion_es, energy_es=energy_es,
                limit=30, **common,
            ),
        ))

    # ── 2. ontology_mood_companion: mood + companion + genre, relax energy ──
    if mood_es and companion_es:
        attempts.append((
            "ontology_mood_companion",
            build_cross_ontology_sparql_from_signals(
                mood_es=mood_es, companion_es=companion_es, energy_es=None,
                limit=40, **common,
            ),
        ))

    # ── 3. ontology_mood_only: just mood (drop companion, keep genre) ───────
    if mood_es:
        attempts.append((
            "ontology_mood_only",
            build_cross_ontology_sparql_from_signals(
                mood_es=mood_es, companion_es=None, energy_es=energy_es,
                limit=40, **common,
            ),
        ))

    # ── 3b. community_profile: dominant clusters + optional mood ─────────────
    if dominant_cluster_ids:
        attempts.append((
            "community_profile",
            _community_profile_sparql(
                cluster_ids=dominant_cluster_ids, mood_es=mood_es,
                hard_kid_filter=hard_kid_filter, runtime_max=ctx.runtime_max,
                excluded=excluded, year_range=year_range,
            ),
        ))

    # ── 3c. community_adjacent: unexplored adjacent clusters + optional mood ─
    if adjacent_cluster_ids:
        attempts.append((
            "community_adjacent",
            _community_adjacent_sparql(
                cluster_ids=adjacent_cluster_ids, mood_es=mood_es,
                hard_kid_filter=hard_kid_filter, runtime_max=ctx.runtime_max,
                excluded=excluded, year_range=year_range,
            ),
        ))

    # ── 4. ontology_companion_only: just companion (drop mood, keep genre) ──
    if companion_es:
        attempts.append((
            "ontology_companion_only",
            build_cross_ontology_sparql_from_signals(
                mood_es=None, companion_es=companion_es, energy_es=None,
                limit=40, **common,
            ),
        ))

    # ── 5. genre_filter: FILTER on genre names ───────────────────────────────
    if ctx.genres:
        attempts.append((
            "genre_filter",
            _genre_filter_sparql(
                genres=[_normalize_genre(g) for g in ctx.genres],
                excluded=excluded,
                hard_kid_filter=hard_kid_filter,
                runtime_max=ctx.runtime_max,
                year_range=year_range,
            ),
        ))

    # ── 6. centrality_ranking for cold-start users with genre signal ─────────
    if profile.is_cold_start and ctx.genres:
        attempts.append((
            "centrality_ranking",
            _centrality_ranking_sparql(genre=_normalize_genre(ctx.genres[0]), hard_filters=hard_filters),
        ))

    # ── 7. broad: absolute last resort (hard constraints only) ──────────────
    attempts.append(("broad", _broad_sparql(hard_filters)))

    # Deduplicate: keep first occurrence of each unique SPARQL string
    seen: set[str] = set()
    unique: list[tuple[str, str]] = []
    for name, sparql in attempts:
        if sparql not in seen:
            seen.add(sparql)
            unique.append((name, _with_movie_types(sparql, include_shorts)))

    return unique
