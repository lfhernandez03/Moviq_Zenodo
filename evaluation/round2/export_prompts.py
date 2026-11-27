#!/usr/bin/env python3
"""Export the final prompts (Stages 1 and 5, judge, LLM-only baseline) to evaluation/round2/prompts/.

The texts are read from the code constants, so the export always matches the
evaluated version. A rendered Stage-5 user prompt is built from a stored
evaluation record (Q8, repetition 1) as an example.

Usage (repo root): movie-graph-rag-backend-fastapi/.venv/Scripts/python.exe evaluation/round2/export_prompts.py
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "movie-graph-rag-backend-fastapi"))
OUT = REPO / "evaluation" / "round2" / "prompts"


def main() -> int:
    from app.adapters.llm import groq_recommendation_llm_adapter as A
    from app.adapters.llm.explanation_evaluator import build_judge_prompt, build_retry_hint
    from app.application.use_cases.recommendation.recommendation_use_case import _context_summary, narrative_payload
    from app.core.config import settings
    from evaluation.baselines import llm_only
    from evaluation.round2.evaluate import context_from_dict

    OUT.mkdir(parents=True, exist_ok=True)
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=REPO).stdout.strip()
    (OUT / "stage1_extraction_system.txt").write_text(A._NLU_SYSTEM_PROMPT + "\n", encoding="utf-8")
    (OUT / "stage5_narrative_system.txt").write_text(A._EXPLANATION_SYSTEM_PROMPT + "\n", encoding="utf-8")
    (OUT / "stage5_query_type_instructions.json").write_text(
        json.dumps(A.QUERY_TYPE_INSTRUCTIONS, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (OUT / "stage5_retry_hints.txt").write_text(
        "\n\n".join(f"[{issue}]{build_retry_hint([issue])}" for issue in
                    ("too_short:0<50", "too_long:400>350", "title_not_mentioned", "forbidden:a unique experience",
                     "low_quality")) + "\n", encoding="utf-8")
    (OUT / "judge_template.txt").write_text(
        "SYSTEM: You are a movie explanation quality judge. Respond only with valid JSON.\n\nUSER:\n"
        + build_judge_prompt("{explanation}", "{first_title}", "{context_summary}", "cold_start") + "\n",
        encoding="utf-8")
    (OUT / "baseline_llm_only_system.txt").write_text(llm_only.SYSTEM_PROMPT + "\n", encoding="utf-8")

    # Rendered Stage-5 user prompt from a real evaluation record
    rec = next(json.loads(l) for l in (REPO / "evaluation/round2/results/moviq.jsonl").read_text(encoding="utf-8").splitlines()
               if l.strip() and json.loads(l)["scenario"] == "Q8" and json.loads(l)["repetition"] == 1)
    from app.core.graph_attributes import fetch_attributes
    from app.core.scorer import _apply_attributes
    from app.domain.entities.recommendation_models import Movie

    ctx = context_from_dict(rec["context"], rec["query"])
    attrs = fetch_attributes([m["uri"] for m in rec["top5"]])
    movies = []
    for m in rec["top5"]:
        mv = Movie(uri=m["uri"], title=m["title"], runtime=m.get("runtime"), release_year=m.get("year"),
                   kid_friendly=m.get("kidFriendly"), context_score=m.get("contextScore"),
                   context_matched=tuple(m.get("contextMatched") or ()), context_present=tuple(m.get("contextPresent") or ()))
        _apply_attributes(mv, attrs.get(m["uri"]))
        movies.append(mv)
    user_prompt = A.GroqRecommendationLlmAdapter()._build_prompt(
        rec["query"], _context_summary(ctx), narrative_payload(movies, ctx), "cold_start", "cold_start")
    (OUT / "stage5_user_prompt_example_Q8.txt").write_text(user_prompt + "\n", encoding="utf-8")

    params = {
        "commit": commit, "model": settings.groq_model, "reasoning_effort": settings.groq_reasoning_effort,
        "seed": settings.groq_seed, "reasoning_token_budget": settings.llm_reasoning_token_budget,
        "stages": {
            "stage1_extraction": {"temperature": settings.llm_temperature_extraction,
                                  "max_completion_tokens": A._MAX_TOKENS_EXTRACTION + settings.llm_reasoning_token_budget,
                                  "response_format": "json_object", "timeout_s": A._GROQ_NLU_TIMEOUT,
                                  "user_message": "the raw query, no template"},
            "stage5_narrative": {"temperature": settings.llm_temperature_narrative,
                                 "max_completion_tokens": A._MAX_TOKENS_NARRATIVE + settings.llm_reasoning_token_budget,
                                 "timeout_s": A._GROQ_NARRATIVE_TIMEOUT,
                                 "user_message": "QUERY_TYPE_INSTRUCTIONS[query_type] + query + context + fact sheets "
                                                 "(see stage5_user_prompt_example_Q8.txt); evaluation runs use query_type=cold_start"},
            "judge": {"temperature": settings.llm_temperature_judge,
                      "max_completion_tokens": A._MAX_TOKENS_JUDGE + settings.llm_reasoning_token_budget,
                      "response_format": "json_object", "timeout_s": A._GROQ_JUDGE_TIMEOUT, "threshold": 0.6},
            "baseline_llm_only": {"temperature": llm_only.TEMPERATURE,
                                  "max_completion_tokens": llm_only.MAX_TOKENS + settings.llm_reasoning_token_budget,
                                  "response_format": "json_object"},
        },
        "retries": {"max_retries": settings.llm_max_retries, "sdk_retries": 0},
    }
    (OUT / "parameters.json").write_text(json.dumps(params, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("\n".join(sorted(p.name for p in OUT.iterdir())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
