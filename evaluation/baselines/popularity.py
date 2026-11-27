"""Baseline 1: most popular (CHANGELOG_ROUND2.md, Phase 5).

Top-k catalogue movies by number of MovieLens users who rated them
(ml-latest-small ``ratings.csv``), after applying only the query's hard
constraints: maximum runtime, children (isKidFriendly rule), excluded
genres and release-year range (added after checkpoint 2). Ties: Bayesian
rating (desc), then URI.

Equivalence with collaborative filtering in cold start: a user-based or
item-based kNN or a matrix-factorisation model has no neighbours / no
latent factors for a user without history; the standard fallback is the
non-personalised "most popular" ranking, which is what this baseline returns.
"""
from __future__ import annotations

from evaluation.baselines.common import K, SYSTEM_HARD_CONSTRAINTS, catalogue, eligible


def recommend(spec, popularity, prior, include_shorts: bool = False, k: int = K) -> list[str]:
    from app.core.graph_attributes import bayesian_rating
    from app.core.eval_metrics import movielens_id

    hard = SYSTEM_HARD_CONSTRAINTS["popularity"]
    pool = [a for a in catalogue().values() if eligible(a, spec, hard, include_shorts)]
    pool.sort(key=lambda a: (
        -popularity.users_per_movie.get(movielens_id(a.uri) or "", 0),
        -(bayesian_rating(a.rating, a.vote_count, prior) or 0.0),
        a.uri,
    ))
    return [a.uri for a in pool[:k]]
