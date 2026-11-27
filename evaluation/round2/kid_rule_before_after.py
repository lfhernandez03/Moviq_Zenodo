#!/usr/bin/env python3
"""Controlled before/after comparison for Q5 and Q10 (no LLM calls).

The extracted context is fixed by hand so that only data/code changes move
the result:
  * Q5 uses the context the LLM extracted in the phase-2 smoke run.
  * Q10 was never run with the LLM; its context is an explicit assumption
    (family with children, Adventure), i.e. the case where the kid rule applies.

Usage (repo root):  .../python.exe evaluation/round2/kid_rule_before_after.py before|after
"""
from __future__ import annotations

import json
import random
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "movie-graph-rag-backend-fastapi"))

CASES = {
    "Q5": ("An animated movie to watch with young children",
           dict(companion="family", has_children=True, children_age_hint="young", genres=["Animation", "Family"])),
    "Q10": ("An adventure movie for the whole family this weekend",
            dict(companion="family", has_children=True, genres=["Adventure"])),
}


def main(label: str) -> int:
    from app.application.use_cases.recommendation.recommendation_use_case import (
        _COLD_START_MMR_LAMBDA, _run_cold_start_strategy,
    )
    from app.core.query_strategy import build_strategy
    from app.core.scorer import score_and_select
    from app.domain.entities.recommendation_models import UserContext, UserProfile

    out = {"label": label,
           "git_commit": subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=REPO).stdout.strip(),
           "cases": {}}
    for key, (query, fields) in CASES.items():
        ctx = UserContext(raw_query=query, **fields)
        profile = UserProfile.cold_start("__kid_rule_check")
        attempts = build_strategy(ctx, profile, rng=random.Random(0))
        rows, strategy = _run_cold_start_strategy(attempts)
        movies = score_and_select(rows, ctx, profile, n=5, mmr_lambda=_COLD_START_MMR_LAMBDA)
        out["cases"][key] = {
            "query": query, "context": fields, "strategy": strategy,
            "pool": len({r["movie"] for r in rows}),
            "top5": [{"title": m.title, "year": m.release_year, "runtime": m.runtime,
                      "genres": list(m.genres), "kidFriendly": m.kid_friendly} for m in movies],
        }
    target = REPO / "evaluation" / "round2" / "smoke" / f"kid_rule_{label}.json"
    target.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, indent=1, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
