#!/usr/bin/env python3
"""Ask the judge again, once, for the raw output (score + reason) on a stored narrative.

Needed for scenarios run before the judge's raw output was recorded
(results before commit of round-2 change 2.26). The judge sees the FINAL
narrative stored in results/moviq.jsonl; in the original run it may have
scored an earlier text that a low score then replaced (the judged text was
not stored), so this is a re-judgement, not the original one.

Usage (repo root):
    .../python.exe evaluation/round2/inspect_judge.py Q6 1
Appends to results/judge_inspection.jsonl (1 Groq call per invocation).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
os.environ["LLM_STRICT"] = "true"
RESULTS = REPO / "evaluation" / "round2" / "results"

from evaluation.round2.evaluate import context_from_dict  # noqa: E402


def main(scenario: str, repetition: int) -> int:
    from app.adapters.llm.groq_recommendation_llm_adapter import GroqRecommendationLlmAdapter
    from app.adapters.llm.llm_call_log import record_llm_calls
    from app.application.use_cases.recommendation.recommendation_use_case import _context_summary
    from app.core.narrative_verifier import display_title

    rec = next(json.loads(l) for l in (RESULTS / "moviq.jsonl").read_text(encoding="utf-8").splitlines()
               if l.strip() and json.loads(l)["scenario"] == scenario and json.loads(l)["repetition"] == repetition
               and json.loads(l).get("valid"))
    ctx = context_from_dict(rec["context"], rec["query"])
    title = display_title(rec["top5"][0]["title"])
    with record_llm_calls() as recorder:
        score, raw = GroqRecommendationLlmAdapter().call_judge_raw(
            rec["narrative"], title, _context_summary(ctx), "cold_start")
    out = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "git_commit": subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=REPO).stdout.strip(),
        "system": "judge_inspection", "scenario": scenario, "repetition": repetition, "lambda": None,
        "note": "re-judgement of the stored final narrative; the original judged text was not recorded",
        "original_judge_score": rec["narrative_quality"].get("judgeScore"),
        "original_regenerations": rec["narrative_quality"].get("regenerations"),
        "rejudge_score": score, "judge_raw": raw, "llm": recorder.summary(),
    }
    with open(RESULTS / "judge_inspection.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(out, ensure_ascii=False) + "\n")
    print(json.dumps({k: out[k] for k in ("scenario", "repetition", "original_judge_score", "rejudge_score", "judge_raw")},
                     ensure_ascii=True, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], int(sys.argv[2])))
