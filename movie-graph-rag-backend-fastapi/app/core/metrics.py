"""Per-list quality metrics used by the API responses (round 2, Phase 4).

Definitions live in ``app/core/eval_metrics.py``. Changes with respect to the
thesis version (CHANGELOG_ROUND2.md, Phase 4):

* ILD: Jaccard distance over full genre sets (was 0/1 on one genre label).
* Novelty: popularity-based self-information in bits (was 1 − genre weight,
  constant 0.5 without favourites).
* GDS: shortest paths in the projected movie–director/genre/mood graph built
  with NetworkX (was a SPARQL BFS whose genre hop never returned neighbours);
  the share of pairs set to H_max by convention is reported.
* Onto-Recall: unchanged definition; the semantic pool size is reported.
* "Consistencia de Filtrado Ontológico" (semantic_precision) removed: it was
  tautological (static compatibilityScore = 0.9).
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from app.core.eval_metrics import (
    H_MAX,
    PopularityTable,
    ProjectedGraph,
    ild_jaccard,
)
from app.domain.entities.recommendation_models import Movie, UserProfile

if TYPE_CHECKING:
    from app.core.connection_explorer import ConnectionExplorer

logger = logging.getLogger(__name__)

_MIN_COLD_START_THRESHOLD = 2
_MAX_COLD_START_THRESHOLD = 5
_GENRE_DIVERSITY_HIGH = 0.6
_GENRE_DIVERSITY_MED = 0.2
_MAX_GENRES_COUNTED = 5
_MAX_HOPS = H_MAX

_DEFAULT_RATINGS_CSV = (
    Path(__file__).resolve().parents[3]
    / "movie-graph-rag-ontologies" / "data" / "dataset" / "raw" / "ratings.csv"
)


@dataclass
class ListMetrics:
    """Quality metrics for a single recommendation list (round-2 definitions)."""

    ild: float
    cold_start_threshold: int
    movie_count: int
    graph_diversity_score: float | None = None
    gds_pairs: int = 0
    gds_pairs_by_convention: int = 0
    gds_pct_convention: float | None = None
    novelty: float | None = None          # bits
    novelty_normalized: float | None = None  # bits / log2(U)
    onto_recall: float = 1.0
    onto_pool_size: int = 0


# ---------------------------------------------------------------------------
# Shared resources (loaded once per process)
# ---------------------------------------------------------------------------

_GRAPH: ProjectedGraph | None = None
_POPULARITY: PopularityTable | None = None


def default_projected_graph() -> ProjectedGraph | None:
    global _GRAPH
    if _GRAPH is None:
        try:
            _GRAPH = ProjectedGraph.from_fuseki()
        except Exception as exc:
            logger.warning("projected graph unavailable: %s", exc)
            return None
    return _GRAPH


def default_popularity() -> PopularityTable | None:
    """MovieLens popularity from MOVIELENS_RATINGS_CSV (default: the ETL raw path)."""
    global _POPULARITY
    if _POPULARITY is None:
        path = Path(os.environ.get("MOVIELENS_RATINGS_CSV", str(_DEFAULT_RATINGS_CSV)))
        try:
            _POPULARITY = PopularityTable.from_ratings_csv(path)
        except Exception as exc:
            logger.warning("MovieLens ratings unavailable (%s): %s", path, exc)
            return None
    return _POPULARITY


# ---------------------------------------------------------------------------
# Individual metrics
# ---------------------------------------------------------------------------

def _genre_set(m: Movie) -> tuple[str, ...]:
    return tuple(m.genres) if m.genres else ((m.genre,) if m.genre else ())


def compute_ild(movies: list[Movie]) -> float:
    """Mean pairwise Jaccard distance over full genre sets (0.0 if n < 2)."""
    return ild_jaccard([_genre_set(m) for m in movies])


def compute_cold_start_threshold(profile: UserProfile) -> int:
    """Reported only; the operative cold-start rule is snapshot_count < 3."""
    distinct_genres = len(profile.genre_weights)
    diversity = min(distinct_genres, _MAX_GENRES_COUNTED) / _MAX_GENRES_COUNTED
    if diversity >= _GENRE_DIVERSITY_HIGH:
        return _MIN_COLD_START_THRESHOLD
    if diversity >= _GENRE_DIVERSITY_MED:
        return 3
    return _MAX_COLD_START_THRESHOLD


def semantic_pool(candidates: list[dict]) -> set[str]:
    """URIs of candidate rows with a non-zero bridge compatibility (Onto-Recall pool)."""
    pool: set[str] = set()
    for row in candidates:
        uri = row.get("movie", "")
        if not uri:
            continue
        try:
            compat = (
                float(row.get("overallCompatibility") or 0)
                or float(row.get("compatibilityScore") or 0)
                or float(row.get("bridgeScore") or 0)
            )
        except (TypeError, ValueError):
            compat = 0.0
        if compat > 0.0:
            pool.add(uri)
    return pool


def compute_onto_recall(movies: list[Movie], candidates: list[dict]) -> float:
    """Unchanged definition: |top-k ∩ S| / |S| (capped at 1), S = semantic pool.

    1.0 when S is empty; 0.0 for an empty list.
    """
    if not movies:
        return 0.0
    pool = semantic_pool(candidates)
    if not pool:
        return 1.0
    hits = sum(1 for m in movies if (m.uri and m.uri in pool) or m.compatibility_score > 0.0)
    return min(hits / len(pool), 1.0)


def compute_metrics(
    movies: list[Movie],
    profile: UserProfile,
    explorer: "ConnectionExplorer | None" = None,   # deprecated, ignored (kept for callers)
    candidates: list[dict] | None = None,
    graph: ProjectedGraph | None = None,
    popularity: PopularityTable | None = None,
    compute_gds: bool = True,
) -> ListMetrics:
    uris = [m.uri for m in movies if m.uri]
    graph = graph if graph is not None else (default_projected_graph() if compute_gds else None)
    popularity = popularity if popularity is not None else default_popularity()

    gds = graph.gds(uris) if graph is not None else None
    novelty = popularity.novelty(uris) if popularity is not None else None
    return ListMetrics(
        ild=compute_ild(movies),
        cold_start_threshold=compute_cold_start_threshold(profile),
        movie_count=len(movies),
        graph_diversity_score=gds.score if gds else None,
        gds_pairs=gds.n_pairs if gds else 0,
        gds_pairs_by_convention=gds.n_convention if gds else 0,
        gds_pct_convention=gds.pct_convention if gds else None,
        novelty=novelty,
        novelty_normalized=(novelty / popularity.max_self_information) if novelty is not None else None,
        onto_recall=compute_onto_recall(movies, candidates) if candidates is not None else 1.0,
        onto_pool_size=len(semantic_pool(candidates)) if candidates is not None else 0,
    )
