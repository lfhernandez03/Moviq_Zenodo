#!/usr/bin/env python3
"""Checkpoint 2: the three baselines on 2 scenarios (Q5, Q8), next to MOVIQ.

Contexts: the ones the LLM extracted for Q5 and Q8 in smoke v2
(``smoke/phase2_smoke_v2.json``), so popularity and content baselines make no
LLM call. The LLM-only baseline makes 1 Groq call per scenario (2 in total).
MOVIQ: the top-5 of smoke v2, re-measured with the Phase-4 metrics.

Usage (repo root): movie-graph-rag-backend-fastapi/.venv/Scripts/python.exe evaluation/round2/run_baselines_check.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
os.environ["LLM_STRICT"] = "true"

from evaluation.round2.evaluate import context_from_dict, describe, list_metrics  # noqa: E402


def rematch() -> int:
    """Re-match the stored LLM-only titles to the catalogue and recompute its
    metrics, without any LLM call (used after a matching fix)."""
    from app.core.eval_metrics import ConstraintSpec
    from app.core.metrics import default_popularity, default_projected_graph
    from evaluation.baselines.llm_only import match_title

    target = REPO / "evaluation/round2/smoke/baselines_check.json"
    out = json.loads(target.read_text(encoding="utf-8"))
    pop, graph = default_popularity(), default_projected_graph()
    for sc in out["scenarios"]:
        spec = ConstraintSpec(**{k: (tuple(v) if isinstance(v, list) else v) for k, v in sc["constraints"].items()})
        llm = sc["systems"]["llm_only"]["llm"]
        for m in llm["matched"]:
            a = match_title(m["title"], m["year"])
            m.update(uri=a.uri if a else None, catalogue_title=a.title if a else None,
                     catalogue_year=a.year if a else None)
        uris = list(dict.fromkeys(m["uri"] for m in llm["matched"] if m["uri"]))
        llm["matched_uris"] = uris
        llm["match_rate"] = len([m for m in llm["matched"] if m["uri"]]) / len(llm["matched"]) if llm["matched"] else 0.0
        s = sc["systems"]["llm_only"]
        s["uris"], s["movies"], s["metrics"] = uris, describe(uris), list_metrics("llm_only", uris, spec, pop, graph)
        s["rematched_offline"] = True
    target.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"re-matched {target}")
    return 0


def main() -> int:
    if "--rematch" in sys.argv:
        return rematch()
    from app.adapters.llm.groq_recommendation_llm_adapter import GroqRecommendationLlmAdapter
    from app.adapters.llm.llm_call_log import record_llm_calls
    from app.core.conversation_context import wants_short_films
    from app.core.eval_metrics import ConstraintSpec
    from app.core.graph_attributes import rating_prior
    from app.core.metrics import default_popularity, default_projected_graph
    from evaluation.baselines import content_no_ontology, llm_only, popularity

    smoke = json.loads((REPO / "evaluation/round2/smoke/phase2_smoke_v2.json").read_text(encoding="utf-8"))
    pop, graph, prior = default_popularity(), default_projected_graph(), rating_prior()
    adapter = GroqRecommendationLlmAdapter()
    out = {"git_commit": subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=REPO).stdout.strip(),
           "prior": {"C": prior.C, "m": prior.m}, "scenarios": []}
    for entry in smoke["results"]:
        q = entry["query"]
        if not (q.startswith("An animated") or q.startswith("A suspense")):
            continue
        resp = entry["response"]
        ctx = context_from_dict(resp["contextExtracted"], q)
        spec = ConstraintSpec.from_context(ctx)
        shorts = wants_short_films(ctx)
        systems = {}
        moviq_uris = [m["uri"] for m in resp["moviesWithScores"]]
        systems["moviq"] = {"uris": moviq_uris}
        systems["popularity"] = {"uris": popularity.recommend(spec, pop, prior, include_shorts=shorts)}
        systems["content_no_ontology"] = {"uris": content_no_ontology.recommend(spec, prior, include_shorts=shorts)}
        with record_llm_calls() as rec:
            llm = llm_only.recommend(adapter, q)
        systems["llm_only"] = {"uris": llm["matched_uris"], "llm": llm, "llm_calls": rec.summary()}
        for name, s in systems.items():
            s["movies"] = describe(s["uris"])
            s["metrics"] = list_metrics(name, s["uris"], spec, pop, graph)
        out["scenarios"].append({"query": q, "context": resp["contextExtracted"], "constraints": spec.to_dict(),
                                 "systems": systems})
    target = REPO / "evaluation/round2/smoke/baselines_check.json"
    target.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"saved {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
