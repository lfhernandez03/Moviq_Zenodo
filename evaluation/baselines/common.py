"""Shared pieces of the round-2 baselines (CHANGELOG_ROUND2.md, Phase 5).

Every system uses the same catalogue (the 5,000 movies in Fuseki; FeatureFilm
by default, ShortFilm only on explicit request as in MOVIQ, 2.17), the same
k = 5 and the same metrics (``app.core.eval_metrics``).
"""
from __future__ import annotations

import importlib.util
import sys
from functools import lru_cache
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BACKEND = REPO / "movie-graph-rag-backend-fastapi"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.eval_metrics import ConstraintSpec, norm_genre  # noqa: E402

K = 5

# Which explicit constraints each system applies as a HARD filter
# (the rest of the constraints present in a query are measured but not enforced).
SYSTEM_HARD_CONSTRAINTS: dict[str, frozenset[str]] = {
    "moviq": frozenset({"runtime_max", "kid_friendly", "excluded_genres", "year_range"}),
    "popularity": frozenset({"runtime_max", "kid_friendly", "excluded_genres", "year_range"}),
    "content_no_ontology": frozenset({"runtime_max", "kid_friendly", "excluded_genres", "year_range",
                                      "requested_genre"}),
    "llm_only": frozenset(),
}

_PREFIX = "PREFIX movie: <http://www.semanticweb.org/movierecommendation/ontologies/2025/movie-ontology#>\n"


def _bridge_generator():
    """The bridge generator module (its kid-friendly rule is reused verbatim)."""
    path = REPO / "movie-graph-rag-ontologies" / "data" / "scripts" / "rdf" / "regenerate_bridge_data.py"
    spec = importlib.util.spec_from_file_location("regenerate_bridge_data", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@lru_cache(maxsize=1)
def kid_rule():
    """isKidFriendly rule of 2.16 as a function of (genres, certification).

    It depends only on movie-ontology attributes, so the baselines apply it
    without reading the bridge; by construction it equals bridge:isKidFriendly.
    """
    return _bridge_generator()._is_kid_friendly


@lru_cache(maxsize=1)
def catalogue() -> dict:
    """{uri: MovieAttributes} for all FeatureFilm and ShortFilm in Fuseki."""
    from app.core.fuseki_client import execute_select_query
    from app.core.graph_attributes import fetch_attributes

    rows = execute_select_query(
        _PREFIX + "SELECT ?m WHERE { VALUES ?t { movie:FeatureFilm movie:ShortFilm } ?m a ?t }"
    )
    return fetch_attributes(sorted(r["m"] for r in rows))


def eligible(attrs, spec: ConstraintSpec, hard: frozenset[str], include_shorts: bool) -> bool:
    """Apply the hard constraints a baseline enforces, on graph attributes."""
    if attrs.movie_type == "ShortFilm" and not include_shorts:
        return False
    genres = {norm_genre(g) for g in attrs.genres}
    if "runtime_max" in hard and spec.runtime_max is not None:
        if attrs.runtime is None or attrs.runtime > spec.runtime_max:
            return False
    if "kid_friendly" in hard and spec.kid_friendly:
        if not kid_rule()(list(attrs.genres), attrs.certification):
            return False
    if "excluded_genres" in hard and spec.excluded_genres:
        if genres & {norm_genre(g) for g in spec.excluded_genres}:
            return False
    if "year_range" in hard and spec.year_range:
        lo, hi = spec.year_range
        if attrs.year is None or not (lo <= attrs.year <= hi):
            return False
    if "requested_genre" in hard and spec.requested_genres:
        if not genres & {norm_genre(g) for g in spec.requested_genres}:
            return False
    return True
