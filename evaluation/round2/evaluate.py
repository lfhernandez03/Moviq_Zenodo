"""Common evaluation helpers for MOVIQ and the baselines (round 2, Phases 5-6)."""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
for p in (str(REPO), str(REPO / "movie-graph-rag-backend-fastapi")):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.core.eval_metrics import ConstraintSpec, constraint_compliance, ild_jaccard  # noqa: E402
from app.domain.entities.recommendation_models import UserContext  # noqa: E402
from evaluation.baselines.common import SYSTEM_HARD_CONSTRAINTS, catalogue  # noqa: E402

CATALOG_SIZE_DEFAULT = 4973   # FeatureFilm (recommendable by default, 2.17)
CATALOG_SIZE_TOTAL = 5000     # FeatureFilm + ShortFilm


def context_from_dict(d: dict, query: str) -> UserContext:
    """Rebuild a UserContext from a stored ``contextExtracted`` block."""
    return UserContext(
        mood=d.get("mood"), companion=d.get("companion"), has_children=bool(d.get("has_children")),
        energy=d.get("energy"), genres=list(d.get("genres") or []), runtime_max=d.get("runtime_max"),
        exclusions=list(d.get("exclusions") or []), confidence=d.get("confidence", 0.9),
        children_age_hint=d.get("children_age_hint"), raw_query=query,
        year_range=tuple(d["year_range"]) if d.get("year_range") else None,
        time_of_day_query=d.get("time_of_day_query"),
        extraction_source=d.get("extraction_source", "llm"),
    )


def list_metrics(system: str, uris: list[str], spec: ConstraintSpec, popularity, graph) -> dict:
    """Per-list metrics shared by every system (graph attributes only)."""
    cat = catalogue()
    attrs = [cat[u] for u in uris if u in cat]
    novelty = popularity.novelty(uris)
    compliance = constraint_compliance(attrs, spec, SYSTEM_HARD_CONSTRAINTS[system])
    out = {
        "n": len(uris),
        "ild": ild_jaccard([a.genres for a in attrs]),
        "novelty_bits": novelty,
        "novelty_normalized": novelty / popularity.max_self_information if novelty is not None else None,
        "constraints_present": spec.present(),
        "compliance": compliance.to_dict(),
    }
    # GDS was withdrawn from the article results (all pairs at 1 hop, see
    # CHANGELOG Phase 4); it is computed only when a graph is passed.
    if graph is not None:
        gds = graph.gds(uris)
        out.update(gds=gds.score, gds_pairs=gds.n_pairs, gds_pairs_by_convention=gds.n_convention,
                   gds_pct_convention=gds.pct_convention, gds_hops=gds.hops)
    return out


def describe(uris: list[str]) -> list[dict]:
    cat = catalogue()
    out = []
    for u in uris:
        a = cat.get(u)
        out.append({"uri": u, "title": a.title if a else None, "year": a.year if a else None,
                    "runtime": a.runtime if a else None, "genres": list(a.genres) if a else [],
                    "certification": a.certification if a else None,
                    "kidFriendly": a.kid_friendly if a else None,
                    "rating": a.rating if a else None, "voteCount": a.vote_count if a else None})
    return out
