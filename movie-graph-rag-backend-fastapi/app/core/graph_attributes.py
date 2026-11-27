"""Graph attributes of candidate movies, fetched in bulk from Fuseki (round 2).

One place to read, per movie URI, everything the pipeline needs beyond the
SPARQL candidate rows:

* full ``hasMainGenre`` set (MMR similarity 2.8, ILD, genre match);
* director names, release year, runtime, rating, plot summary (grounded
  narrative 2.9, faithfulness verifier 2.10, constraint compliance);
* the bridge ``compatible*`` value sets (query-time compatibility 2.6).

Two SELECT queries per batch of URIs (core attributes and bridge sets) with
``GROUP_CONCAT`` so multi-valued properties come back as one row per movie.
Results are cached per process: the graph is static during an evaluation.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Callable, Iterable

logger = logging.getLogger(__name__)

_PREFIXES = (
    "PREFIX movie: <http://www.semanticweb.org/movierecommendation/ontologies/2025/movie-ontology#>\n"
    "PREFIX bridge: <http://www.semanticweb.org/movierecommendation/ontologies/2025/bridge-ontology#>\n"
)
_SEP = "␟"  # SYMBOL FOR UNIT SEPARATOR: never appears in titles or names
_BATCH = 100


@dataclass(frozen=True)
class MovieAttributes:
    uri: str
    title: str | None = None
    n_titles: int = 0
    year: int | None = None
    runtime: int | None = None
    rating: float | None = None
    vote_count: int | None = None
    certification: str | None = None   # "G", "PG", "PG-13", "R", "NC-17", "NR" or None
    movie_type: str | None = None      # "FeatureFilm" | "ShortFilm"
    plot_summary: str | None = None
    kid_friendly: bool | None = None
    genres: tuple[str, ...] = ()
    directors: tuple[str, ...] = ()
    moods: frozenset[str] = field(default_factory=frozenset)
    companions: frozenset[str] = field(default_factory=frozenset)
    energy: frozenset[str] = field(default_factory=frozenset)
    times: frozenset[str] = field(default_factory=frozenset)
    has_bridge: bool = False

    def bridge_values(self, dimension: str) -> frozenset[str]:
        return {
            "mood": self.moods,
            "companion": self.companions,
            "energy": self.energy,
            "time": self.times,
        }.get(dimension, frozenset())


_CACHE: dict[str, MovieAttributes] = {}


def clear_cache() -> None:
    _CACHE.clear()


def _split(value: str | None) -> list[str]:
    if not value:
        return []
    return sorted({v for v in str(value).split(_SEP) if v})


def _to_int(value) -> int | None:
    try:
        return int(float(value)) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _to_float(value) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _to_bool(value) -> bool | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("true", "1")


def _core_query(uris: list[str]) -> str:
    values = " ".join(f"<{u}>" for u in uris)
    return (
        _PREFIXES
        + "SELECT ?movie (SAMPLE(?t) AS ?title) (COUNT(DISTINCT ?t) AS ?nTitles)\n"
        + "       (SAMPLE(?rd) AS ?releaseDate) (SAMPLE(?rt) AS ?runtime) (SAMPLE(?r) AS ?rating) (SAMPLE(?vc) AS ?voteCount)\n"
        + "       (SAMPLE(?cert) AS ?certification) (SAMPLE(?ty) AS ?movieType)\n"
        + "       (SAMPLE(?plot) AS ?plotSummary) (SAMPLE(?kf) AS ?kidFriendly)\n"
        + f'       (GROUP_CONCAT(DISTINCT ?gn; separator="{_SEP}") AS ?genres)\n'
        + f'       (GROUP_CONCAT(DISTINCT ?dn; separator="{_SEP}") AS ?directors)\n'
        + "WHERE {\n"
        + f"  VALUES ?movie {{ {values} }}\n"
        + "  OPTIONAL { ?movie movie:hasTitle ?t }\n"
        + "  OPTIONAL { ?movie movie:releaseDate ?rd }\n"
        + "  OPTIONAL { ?movie movie:runtime ?rt }\n"
        + "  OPTIONAL { ?movie movie:hasRating ?r }\n"
        + "  OPTIONAL { ?movie movie:hasVoteCount ?vc }\n"
        + "  OPTIONAL { ?movie movie:hasCertification ?cert }\n"
        + "  OPTIONAL { ?movie a ?ty FILTER(?ty IN (movie:FeatureFilm, movie:ShortFilm)) }\n"
        + "  OPTIONAL { ?movie movie:hasPlotSummary ?plot }\n"
        + "  OPTIONAL { ?movie bridge:isKidFriendly ?kf }\n"
        + "  OPTIONAL { ?movie movie:hasMainGenre/movie:genreName ?gn }\n"
        + "  OPTIONAL { ?movie movie:hasDirector/movie:hasName ?dn }\n"
        + "}\nGROUP BY ?movie"
    )


def _bridge_query(uris: list[str]) -> str:
    values = " ".join(f"<{u}>" for u in uris)
    return (
        _PREFIXES
        + "SELECT ?movie\n"
        + f'       (GROUP_CONCAT(DISTINCT ?mo; separator="{_SEP}") AS ?moods)\n'
        + f'       (GROUP_CONCAT(DISTINCT ?co; separator="{_SEP}") AS ?companions)\n'
        + f'       (GROUP_CONCAT(DISTINCT ?en; separator="{_SEP}") AS ?energy)\n'
        + f'       (GROUP_CONCAT(DISTINCT ?ti; separator="{_SEP}") AS ?times)\n'
        + "       (COUNT(?typed) AS ?bridgeTyped)\n"
        + "WHERE {\n"
        + f"  VALUES ?movie {{ {values} }}\n"
        + "  OPTIONAL { ?movie bridge:compatibleMood ?mo }\n"
        + "  OPTIONAL { ?movie bridge:compatibleCompanion ?co }\n"
        + "  OPTIONAL { ?movie bridge:compatibleEnergyLevel ?en }\n"
        + "  OPTIONAL { ?movie bridge:compatibleTimeOfDay ?ti }\n"
        + "  OPTIONAL { ?movie bridge:compatibilityScore ?typed }\n"
        + "}\nGROUP BY ?movie"
    )


def _default_client() -> Callable[[str], list[dict]]:
    from app.core.fuseki_client import execute_select_query

    return execute_select_query


def fetch_attributes(
    uris: Iterable[str],
    select: Callable[[str], list[dict]] | None = None,
) -> dict[str, MovieAttributes]:
    """Return ``{uri: MovieAttributes}`` for every requested URI (cached)."""
    wanted = [u for u in dict.fromkeys(uris) if u]
    missing = [u for u in wanted if u not in _CACHE]
    if missing:
        select = select or _default_client()
        for i in range(0, len(missing), _BATCH):
            batch = missing[i:i + _BATCH]
            core = {row.get("movie"): row for row in select(_core_query(batch))}
            bridge = {row.get("movie"): row for row in select(_bridge_query(batch))}
            for uri in batch:
                c = core.get(uri, {})
                b = bridge.get(uri, {})
                n_titles = _to_int(c.get("nTitles")) or 0
                if n_titles > 1:
                    logger.warning("movie %s has %d hasTitle values", uri, n_titles)
                release = c.get("releaseDate")
                year = _to_int(str(release)[:4]) if release else None
                _CACHE[uri] = MovieAttributes(
                    uri=uri,
                    title=c.get("title"),
                    n_titles=n_titles,
                    year=year,
                    runtime=_to_int(c.get("runtime")),
                    rating=_to_float(c.get("rating")),
                    vote_count=_to_int(c.get("voteCount")),
                    certification=(str(c["certification"]).rsplit("certification_", 1)[-1]
                                   if c.get("certification") else None),
                    movie_type=(str(c["movieType"]).rsplit("#", 1)[-1] if c.get("movieType") else None),
                    plot_summary=c.get("plotSummary") or None,
                    kid_friendly=_to_bool(c.get("kidFriendly")),
                    genres=tuple(_split(c.get("genres"))),
                    directors=tuple(_split(c.get("directors"))),
                    moods=frozenset(_split(b.get("moods"))),
                    companions=frozenset(_split(b.get("companions"))),
                    energy=frozenset(_split(b.get("energy"))),
                    times=frozenset(_split(b.get("times"))),
                    has_bridge=(_to_int(b.get("bridgeTyped")) or 0) > 0,
                )
    return {u: _CACHE[u] for u in wanted if u in _CACHE}


# ---------------------------------------------------------------------------
# Bayesian rating prior (round 2, 2.19)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RatingPrior:
    """Parameters of the Bayesian average (v·R + m·C) / (v + m).

    C = Σ v·R / Σ v over the catalogue, i.e. the mean of all MovieLens
        ratings of the catalogue movies; m = median of v over the catalogue.
    """
    C: float
    m: float
    n_movies: int
    n_ratings: int


_PRIOR: RatingPrior | None = None


def compute_rating_prior(pairs: Iterable[tuple[float | None, int | None]]) -> RatingPrior:
    """``pairs`` = [(R, v)] for every catalogue movie."""
    import statistics

    clean = [(float(r), int(v)) for r, v in pairs if r is not None and v]
    total_v = sum(v for _, v in clean)
    C = sum(r * v for r, v in clean) / total_v
    m = float(statistics.median(v for _, v in clean))
    return RatingPrior(C=C, m=m, n_movies=len(clean), n_ratings=total_v)


def rating_prior(select: Callable[[str], list[dict]] | None = None, refresh: bool = False) -> RatingPrior:
    """C and m computed from the graph over FeatureFilm + ShortFilm (cached)."""
    global _PRIOR
    if _PRIOR is not None and not refresh:
        return _PRIOR
    select = select or _default_client()
    rows = select(
        _PREFIXES
        + "SELECT ?movie ?r ?v WHERE {\n"
        + "  VALUES ?type { movie:FeatureFilm movie:ShortFilm }\n"
        + "  ?movie a ?type ; movie:hasRating ?r ; movie:hasVoteCount ?v .\n"
        + "}"
    )
    _PRIOR = compute_rating_prior((_to_float(r.get("r")), _to_int(r.get("v"))) for r in rows)
    return _PRIOR


def bayesian_rating(R: float | None, v: int | None, prior: RatingPrior) -> float | None:
    """(v·R + m·C) / (v + m) on the 0–5 scale.

    Without v the raw R is returned; this does not occur in the catalogue
    (5,000/5,000 movies have movie:hasVoteCount).
    """
    if R is None:
        return None
    if not v:
        return float(R)
    return (v * float(R) + prior.m * prior.C) / (v + prior.m)
