#!/usr/bin/env python3
"""Checkpoint-1 smoke test: 3 MOVIQ queries end to end (round 2, Phase 2).

* In-process (no HTTP), one fresh user id per query -> cold start.
* archive=False: nothing is written to Fuseki.
* Strict LLM mode: any LLM failure raises (no keyword / template fallback).
* GDS disabled (the BFS is replaced in Phase 4).

Run from the repository root:
    movie-graph-rag-backend-fastapi/.venv/Scripts/python.exe evaluation/round2/run_smoke_phase2.py
"""
from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BACKEND = REPO / "movie-graph-rag-backend-fastapi"
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

# Model settings for the smoke run (fixed in config in Phase 3).
os.environ.setdefault("GROQ_MODEL", "openai/gpt-oss-120b")
os.environ.setdefault("GROQ_REASONING_EFFORT", "low")
os.environ.setdefault("GROQ_SEED", "42")
os.environ["LLM_STRICT"] = "true"

QUERIES = [
    "An animated movie to watch with young children",   # Q5: kid filter
    "A historical drama from the 90s, something deep",  # Q6: year_range
    "A suspense thriller to watch alone late at night", # Q8: alone + time of day
]


def main() -> int:
    from app.adapters.llm.groq_recommendation_llm_adapter import GroqRecommendationLlmAdapter
    from app.application.use_cases.recommendation.recommendation_use_case import RecommendationUseCase
    from app.core.config import settings
    from app.core.profile_service import ProfileService

    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=REPO).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True, cwd=REPO).stdout.strip())
    use_case = RecommendationUseCase(GroqRecommendationLlmAdapter(), ProfileService())
    out = {
        "run": "phase2_smoke",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "git_commit": commit,
        "git_dirty": dirty,
        "model": settings.groq_model,
        "reasoning_effort": settings.groq_reasoning_effort,
        "seed": settings.groq_seed,
        "temperatures": {
            "extraction": settings.llm_temperature_extraction,
            "narrative": settings.llm_temperature_narrative,
            "judge": settings.llm_temperature_judge,
        },
        "strict": settings.llm_strict,
        "results": [],
    }
    target = REPO / "evaluation" / "round2" / "smoke" / os.environ.get("SMOKE_OUT", "phase2_smoke.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    only = [int(x) for x in os.environ.get("SMOKE_ONLY", "").split(",") if x.strip()]
    for i, q in enumerate(QUERIES):
        if only and i not in only:
            continue
        user = f"__round2_smoke_{uuid.uuid4().hex[:10]}"
        try:
            result = use_case._run(q, user, archive=False, compute_gds=False, rng=random.Random(1000 + i))
            entry = {"query": q, "user_id": user, "valid": True, "response": result.to_api_dict()}
        except Exception as exc:  # strict mode: the query is invalid, not silently degraded
            entry = {"query": q, "user_id": user, "valid": False, "error": f"{type(exc).__name__}: {exc}"}
        out["results"].append(entry)
        # Save after every query so a later failure never loses paid LLM calls.
        target.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(entry, indent=2, ensure_ascii=True))
    n_calls = sum(len(r.get("response", {}).get("llm", {}).get("callLog", [])) for r in out["results"])
    print(f"\nSaved {target} | Groq calls made: {n_calls}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
