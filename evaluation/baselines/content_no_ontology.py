"""Baseline 2: content-based without the bridge ontology (CHANGELOG_ROUND2.md, Phase 5).

Same LLM-extracted context as MOVIQ, but no bridge ontology and no
contextual scorer. Candidates: catalogue movies that have ANY requested genre
(if the query requests genres) and satisfy the hard constraints on graph
attributes (runtime, children, excluded genres, year range). Ranking: Bayesian
rating (v·R + m·C)/(v + m) (2.19), desc; ties by URI. No MMR.

Mood, company, energy and time of day are ignored: this isolates the
contribution of the bridge ontology and of the contextual scorer.
"""
from __future__ import annotations

from evaluation.baselines.common import K, SYSTEM_HARD_CONSTRAINTS, catalogue, eligible


def recommend(spec, prior, include_shorts: bool = False, k: int = K) -> list[str]:
    from app.core.graph_attributes import bayesian_rating

    hard = SYSTEM_HARD_CONSTRAINTS["content_no_ontology"]
    pool = [a for a in catalogue().values() if eligible(a, spec, hard, include_shorts)]
    pool.sort(key=lambda a: (-(bayesian_rating(a.rating, a.vote_count, prior) or 0.0), a.uri))
    return [a.uri for a in pool[:k]]
