#!/usr/bin/env python3
"""Re-run the narrative faithfulness verifier on saved outputs (no LLM calls).

The verifier is deterministic post-processing over (narrative, top-5 graph
attributes, catalogue index), so it can be re-applied to stored results after
a verifier fix. The previous result is kept under ``narrativeVerification_initial``.

Usage (repo root):
    movie-graph-rag-backend-fastapi/.venv/Scripts/python.exe evaluation/round2/reverify_narratives.py evaluation/round2/smoke/phase2_smoke.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "movie-graph-rag-backend-fastapi"))


def reverify(response: dict) -> dict:
    from app.core.narrative_verifier import FactSheet, load_catalog_index, verify_narrative

    sheets = []
    for m in response.get("moviesWithScores", []):
        year = m.get("releaseDate")
        sheets.append(FactSheet(
            title=m.get("title") or "",
            year=int(year) if str(year or "").isdigit() else None,
            runtime=m.get("runtime"),
            directors=tuple(m.get("directors") or ()),
            genres=tuple(m.get("genres") or ()),
        ))
    ctx = response.get("contextExtracted", {})
    allowed = []
    if ctx.get("runtime_max"):
        allowed.append(int(ctx["runtime_max"]))
    if ctx.get("year_range"):
        allowed.extend(int(y) for y in ctx["year_range"])
    return verify_narrative(response.get("explanation", ""), sheets, catalog=load_catalog_index(),
                            query=response.get("query", ""), allowed_numbers=allowed).to_dict()


def reverify_jsonl(p: Path) -> int:
    """Evaluation records (results/moviq.jsonl): top5 entries carry the URI;
    directors are read from the catalogue attributes."""
    sys.path.insert(0, str(REPO))
    from app.core.narrative_verifier import FactSheet, load_catalog_index, verify_narrative
    from evaluation.baselines.common import catalogue

    cat = catalogue()
    out, changed = [], 0
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("valid") and r.get("verification") is not None:
            sheets = []
            for m in r["top5"]:
                a = cat.get(m["uri"])
                sheets.append(FactSheet(title=m["title"], year=a.year if a else None, runtime=a.runtime if a else None,
                                        directors=tuple(a.directors) if a else (), genres=tuple(m.get("genres") or ())))
            c = r.get("context") or {}
            allowed = ([int(c["runtime_max"])] if c.get("runtime_max") else []) + [int(y) for y in (c.get("year_range") or [])]
            new = verify_narrative(r["narrative"], sheets, catalog=load_catalog_index(), query=r["query"],
                                   allowed_numbers=allowed).to_dict()
            r.setdefault("verification_initial", r["verification"])
            new["reverified"] = True
            changed += int(new["supported"] != r["verification_initial"]["supported"])
            r["verification"] = new
            print(r["scenario"], r["repetition"], "->", new["supported"],
                  [f'{x["type"]}:{x["claim"]}' for x in new["unsupportedClaims"]])
        out.append(json.dumps(r, ensure_ascii=False))
    p.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"{p.name}: {changed} verdicts changed with respect to the initial verification")
    return 0


def main(path: str) -> int:
    p = Path(path)
    if p.suffix == ".jsonl":
        return reverify_jsonl(p)
    data = json.loads(p.read_text(encoding="utf-8"))
    for entry in data.get("results", []):
        resp = entry.get("response")
        if not resp or resp.get("narrativeQuality", {}).get("source") != "llm":
            continue
        resp.setdefault("narrativeVerification_initial", resp.get("narrativeVerification"))
        resp["narrativeVerification"] = reverify(resp)
        resp["narrativeVerification"]["reverified"] = True
        print(entry["query"], "->", resp["narrativeVerification"]["supported"],
              [f'{c["type"]}:{c["claim"]}' for c in resp["narrativeVerification"]["unsupportedClaims"]])
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
