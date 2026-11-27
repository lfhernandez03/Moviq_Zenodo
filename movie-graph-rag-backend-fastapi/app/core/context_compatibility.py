"""Query-time contextual compatibility (CHANGELOG_ROUND2.md, 2.6).

Replaces the static ``bridge:compatibilityScore`` (0.9 for 998/1,000 movies,
identical for every query) in the semantic component of the scorer.

Definition. Let D(q) be the contextual dimensions present in query q,
D(q) ⊆ {mood, companion, energy, time}, each with one value v_q(d) in the
bridge vocabulary, and V_m(d) the set of ``bridge:compatible*`` values of
movie m for dimension d. Then

    C(m, q) = |{ d ∈ D(q) : v_q(d) ∈ V_m(d) }| / |D(q)|        if D(q) ≠ ∅
    C(m, q) undefined (None)                                     if D(q) = ∅

A dimension is "present" only when the query states it:

* mood       -> ``translate_mood(ctx.mood)``                   (bridge:compatibleMood)
* companion  -> ``translate_companion(ctx.companion, kids)``   (bridge:compatibleCompanion);
                "family" becomes "family_with_kids" when the context has children
* energy     -> ``translate_energy(ctx.energy)``               (bridge:compatibleEnergyLevel)
* time       -> ``ctx.time_of_day_query``                      (bridge:compatibleTimeOfDay);
                never the server clock, so results do not depend on when they run.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.core.ontology_query_builder import translate_companion, translate_energy, translate_mood
from app.domain.entities.recommendation_models import UserContext

DIMENSIONS: tuple[str, ...] = ("mood", "companion", "energy", "time")
TIMES_OF_DAY: frozenset[str] = frozenset({"morning", "afternoon", "evening", "night"})


@dataclass(frozen=True)
class ContextMatch:
    score: float | None
    matched: tuple[str, ...]
    present: tuple[str, ...]


def context_dimensions(ctx: UserContext) -> dict[str, str]:
    """Dimensions present in the query, with their bridge-vocabulary value."""
    dims: dict[str, str] = {}
    mood = translate_mood(ctx.mood)
    if mood:
        dims["mood"] = mood
    has_kids = bool(ctx.has_children) or ctx.children_age_hint == "young"
    companion = translate_companion(ctx.companion, has_kids)
    if companion:
        dims["companion"] = companion
    energy = translate_energy(ctx.energy)
    if energy:
        dims["energy"] = energy
    if ctx.time_of_day_query in TIMES_OF_DAY:
        dims["time"] = ctx.time_of_day_query
    return dims


def contextual_compatibility(dims: dict[str, str], movie_values: dict[str, frozenset[str] | set[str]]) -> ContextMatch:
    """C(m, q) for one movie. ``movie_values`` maps dimension -> bridge value set."""
    present = tuple(d for d in DIMENSIONS if d in dims)
    if not present:
        return ContextMatch(score=None, matched=(), present=())
    matched = tuple(d for d in present if dims[d] in (movie_values.get(d) or ()))
    return ContextMatch(score=len(matched) / len(present), matched=matched, present=present)
