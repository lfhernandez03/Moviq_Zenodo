#!/usr/bin/env python3
"""Plot-faithfulness check of the 30 final MOVIQ narratives (complementary check E2, 2026-11-26).

The deterministic verifier (app/core/narrative_verifier.py) checks titles,
years, runtimes and directors, but not claims about plot, characters or tone.
This script complements it with a judge model that is NOT the narrative
model (gpt-oss-120b generates the narratives; the judge here is
qwen/qwen3.8-27b).

Steps
-----
1. Deterministic segmentation (no LLM): each narrative is split into
   sentences with the verifier's own splitter, and each sentence is attributed
   to the top-5 movie(s) it names; a sentence that names none inherits the
   movie(s) of the previous sentence (same scope rule as the verifier). The
   opening sentences before any title are attributed to "all five".
2. One judge call per narrative. The judge receives, for each top-5 movie,
   its title, genres and its synopsis from the graph (movie:hasPlotSummary,
   full text), plus the numbered sentences with their attribution. For each
   sentence it says whether it makes a claim about plot, characters or tone
   (has_plot_claim) and, if so, labels it supported / not_in_synopsis /
   contradicted with a short justification. Temperature 0, JSON output.
3. Raw output: results/plot_check.jsonl (one line per narrative), exact
   prompt: prompts/plot_check.txt.

Rate limits: at least MIN_INTERVAL_S (65 s) between calls. A 429 for the
per-minute limit waits and retries (logged); a 429 for the daily limit
stops the run (resumable: narratives already judged are skipped).

Usage (repo root):
    movie-graph-rag-backend-fastapi/.venv/Scripts/python.exe evaluation/round2/plot_check.py [--prompt-only]
    movie-graph-rag-backend-fastapi/.venv/Scripts/python.exe evaluation/round2/plot_check.py --summary
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BE = REPO / "movie-graph-rag-backend-fastapi"
sys.path.insert(0, str(BE))
RESULTS = REPO / "evaluation" / "round2" / "results"
OUT = RESULTS / "plot_check.jsonl"
PROMPT_FILE = REPO / "evaluation" / "round2" / "prompts" / "plot_check.txt"

MODEL = "qwen/qwen3.8-27b"
TEMPERATURE = 0.0
SEED = 42
MAX_TOKENS = 6000
MIN_INTERVAL_S = 65.0
MAX_TPM_RETRIES = 3
LABELS = ("supported", "not_in_synopsis", "contradicted")
URL = "https://api.groq.com/openai/v1/chat/completions"

SYSTEM_PROMPT = """You are a strict fact-checker for movie recommendation texts.
You receive (a) reference data for up to five movies: title, genres and the plot synopsis stored in a knowledge graph, and (b) numbered sentences from a recommendation text, each attributed to the movie(s) it talks about.

For EACH sentence:
1. Decide whether it makes any claim about a movie's PLOT, CHARACTERS or TONE (what happens, who the characters are, the story, themes, atmosphere, emotional effect of the story). Set "has_plot_claim" to false if the sentence only states title, year, runtime, genres, director, kid-friendliness, or how the movie matches the user's mood, company, energy or time of day.
2. If has_plot_claim is true, compare those plot/character/tone claims ONLY with the synopsis (and genres) of the attributed movie(s), and assign exactly one label:
   - "supported": every plot/character/tone claim is stated in, or directly implied by, the synopsis. A tone word that merely restates the listed genres (e.g. "suspenseful" for a Thriller, "funny" for a Comedy) counts as supported.
   - "not_in_synopsis": at least one claim adds a detail the synopsis does not state or imply (events, characters, settings, themes, tone), but nothing contradicts it.
   - "contradicted": at least one claim conflicts with the synopsis.
   If a movie has no synopsis, any plot/character claim about it is "not_in_synopsis".
   If has_plot_claim is false, set "label" to null.
3. Give a brief justification (max 30 words) naming the specific claim.

Use only the reference data, not your own knowledge of the movies.
Answer ONLY with a JSON object of this form:
{"judgments": [{"id": <sentence id>, "sentence": "<sentence copied verbatim>", "has_plot_claim": true|false, "label": "supported"|"not_in_synopsis"|"contradicted"|null, "justification": "<text>"}]}
Include one entry per sentence, in order."""

USER_TEMPLATE = """REFERENCE DATA
{movies}

SENTENCES
{sentences}"""


def _git_head() -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=REPO).stdout.strip()


def load_records() -> list[dict]:
    recs = [json.loads(l) for l in (RESULTS / "moviq.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    recs = [r for r in recs if r.get("valid")]
    return sorted(recs, key=lambda r: (int(r["scenario"][1:]), r["repetition"]))


def synopses(uris: list[str]) -> dict[str, str | None]:
    from app.core.fuseki_client import execute_select_query
    values = " ".join(f"<{u}>" for u in uris)
    rows = execute_select_query(
        "PREFIX movie: <http://www.semanticweb.org/movierecommendation/ontologies/2025/movie-ontology#>\n"
        f"SELECT ?m ?p WHERE {{ VALUES ?m {{ {values} }} OPTIONAL {{ ?m movie:hasPlotSummary ?p }} }}"
    )
    out: dict[str, str | None] = {u: None for u in uris}
    for r in rows:
        if r.get("p"):
            out[r["m"]] = r["p"]
    return out


_QUOTE_END = re.compile(r"(?<=[.!?][\"'])\s+(?=[*A-Z])")


def segment(narrative: str, top5: list[dict]) -> list[dict]:
    """Deterministic sentence split + attribution (verifier rules)."""
    from app.core.narrative_verifier import _clean, _contains, _norm, _split_sentences, display_title, title_forms, title_variants

    text = _clean(narrative)
    protected = [f for m in top5 for f in title_forms(m["title"])]
    variants = [(display_title(m["title"]), title_variants(m["title"])) for m in top5]
    out, previous = [], []
    # The verifier's splitter only cuts after [.!?] + space; also cut after a closing quote ('."  Next').
    pieces = [p for s in _split_sentences(text, protected) for p in _QUOTE_END.split(s) if p.strip()]
    for i, sentence in enumerate(pieces, 1):
        ns = _norm(sentence)
        here = [t for t, vs in variants if any(_contains(ns, v) for v in vs)]
        if here:
            previous = here
        about = here or previous or ["all five"]
        out.append({"id": i, "sentence": sentence.strip(), "about": about})
    return out


def build_user_prompt(top5: list[dict], syn: dict[str, str | None], sentences: list[dict]) -> str:
    from app.core.narrative_verifier import display_title

    movies = []
    for k, m in enumerate(top5, 1):
        s = syn.get(m["uri"])
        movies.append(f"{k}. {display_title(m['title'])}\n   Genres: {', '.join(m.get('genres') or []) or 'unknown'}\n"
                      f"   Synopsis: {s.strip() if s else 'not available'}")
    sents = [f"[{s['id']}] (about: {'; '.join(s['about'])}) {s['sentence']}" for s in sentences]
    return USER_TEMPLATE.format(movies="\n".join(movies), sentences="\n".join(sents))


def write_prompt_file() -> None:
    PROMPT_FILE.write_text(
        "# Plot-faithfulness judge (complementary check E2, 2026-11-26)\n"
        f"# model={MODEL} temperature={TEMPERATURE} seed={SEED} max_tokens={MAX_TOKENS} "
        "response_format=json_object reasoning_format=hidden\n\n"
        "## SYSTEM\n" + SYSTEM_PROMPT + "\n\n## USER (template)\n" + USER_TEMPLATE + "\n\n"
        "## Placeholders\n"
        "{movies}: for each top-5 movie, \"k. Title\" / \"   Genres: ...\" / \"   Synopsis: <movie:hasPlotSummary, full text, or 'not available'>\"\n"
        "{sentences}: one line per sentence, \"[id] (about: <attributed titles, or 'all five'>) <sentence>\"\n",
        encoding="utf-8",
    )


def call_judge(api_key: str, user_prompt: str) -> tuple[dict, dict]:
    import httpx

    body = {
        "model": MODEL, "temperature": TEMPERATURE, "seed": SEED, "max_tokens": MAX_TOKENS,
        "response_format": {"type": "json_object"}, "reasoning_format": "hidden",
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user_prompt}],
    }
    t = time.perf_counter()
    r = httpx.post(URL, headers={"Authorization": f"Bearer {api_key}"}, json=body, timeout=180)
    meta = {"http_status": r.status_code, "latency_ms": int((time.perf_counter() - t) * 1000),
            "ratelimit": {k: v for k, v in r.headers.items() if k.startswith("x-ratelimit") or k == "retry-after"}}
    try:
        payload = r.json()
    except ValueError:
        payload = {"error": {"message": r.text[:500]}}
    if r.status_code != 200:
        meta["error"] = str((payload.get("error") or {}).get("message", ""))[:500]
    return payload, meta


def parse(content: str, n_sentences: int) -> tuple[list[dict] | None, str | None]:
    try:
        data = json.loads(content)
    except (TypeError, json.JSONDecodeError) as exc:
        return None, f"invalid JSON: {exc}"
    js = data.get("judgments") if isinstance(data, dict) else None
    if not isinstance(js, list):
        return None, "missing 'judgments' list"
    ids = [j.get("id") for j in js]
    if sorted(ids) != list(range(1, n_sentences + 1)):
        return None, f"sentence ids {ids} != 1..{n_sentences}"
    for j in js:
        if j.get("has_plot_claim") and j.get("label") not in LABELS:
            return None, f"bad label {j.get('label')!r} for sentence {j.get('id')}"
    return sorted(js, key=lambda j: j["id"]), None


def run(prompt_only: bool, limit: int | None = None) -> int:
    from app.core.config import settings

    write_prompt_file()
    done = set()
    if OUT.exists():
        for l in OUT.read_text(encoding="utf-8").splitlines():
            if l.strip():
                r = json.loads(l)
                if r.get("valid"):
                    done.add((r["scenario"], r["repetition"]))
    recs = load_records()
    calls, last = 0, 0.0
    head = _git_head()
    for rec in recs:
        key = (rec["scenario"], rec["repetition"])
        if key in done:
            continue
        if limit is not None and calls >= limit:
            break
        top5 = rec["top5"]
        syn = synopses([m["uri"] for m in top5])
        sentences = segment(rec["narrative"], top5)
        user_prompt = build_user_prompt(top5, syn, sentences)
        if prompt_only:
            print(f"--- {key}\n{user_prompt}\n")
            continue
        attempts = []
        payload = meta = None
        for attempt in range(1, MAX_TPM_RETRIES + 2):
            wait = last + MIN_INTERVAL_S - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            last = time.monotonic()
            payload, meta = call_judge(settings.groq_api_key, user_prompt)
            calls += 1
            attempts.append(meta)
            if meta["http_status"] != 429:
                break
            msg = (payload.get("error") or {}).get("message", "")
            if "per day" in msg or "TPD" in msg or "RPD" in msg:
                print(f"{key}: DAILY LIMIT 429 -> stop. {msg}", flush=True)
                _append({"timestamp": _now(), "git_commit": head, "scenario": key[0], "repetition": key[1],
                         "model": MODEL, "valid": False, "error": msg, "attempts": attempts})
                print(f"calls this run: {calls}", flush=True)
                return 2
            retry = float(meta["ratelimit"].get("retry-after") or 20)
            print(f"{key}: 429 per-minute, waiting {retry:.0f}s (attempt {attempt})", flush=True)
            time.sleep(retry)
        content = ((payload.get("choices") or [{}])[0].get("message") or {}).get("content") if payload else None
        judgments, err = (parse(content, len(sentences)) if content is not None
                          else (None, (payload.get("error") or {}).get("message", "no content")))
        rec_out = {
            "timestamp": _now(), "git_commit": head, "system": "plot_check",
            "scenario": key[0], "repetition": key[1], "query": rec["query"],
            "narrative_git_commit": rec.get("git_commit"),
            "model": MODEL, "temperature": TEMPERATURE, "seed": SEED, "max_tokens": MAX_TOKENS,
            "prompt_sha256": hashlib.sha256((SYSTEM_PROMPT + "\n" + user_prompt).encode()).hexdigest(),
            "valid": err is None, "error": err,
            "top5": [{"uri": m["uri"], "title": m["title"], "has_synopsis": bool(syn.get(m["uri"]))} for m in top5],
            "sentences": sentences, "user_prompt": user_prompt,
            "raw_content": content, "usage": payload.get("usage") if payload else None,
            "finish_reason": ((payload.get("choices") or [{}])[0].get("finish_reason") if payload else None),
            "attempts": attempts, "judgments": judgments,
        }
        _append(rec_out)
        n_plot = sum(1 for j in judgments or [] if j.get("has_plot_claim"))
        print(f"{key}: {'ok' if err is None else 'INVALID: ' + err} | sentences {len(sentences)} | plot claims {n_plot} "
              f"| tokens {(payload.get('usage') or {}).get('total_tokens') if payload else None} | calls {calls}", flush=True)
    print(f"done | calls this run: {calls}", flush=True)
    return 0


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _append(rec: dict) -> None:
    with open(OUT, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def summary() -> int:
    recs = [json.loads(l) for l in OUT.read_text(encoding="utf-8").splitlines() if l.strip()]
    valid = {}
    for r in recs:
        if r.get("valid"):
            valid[(r["scenario"], r["repetition"])] = r  # last valid per narrative
    n_sent = sum(len(r["sentences"]) for r in valid.values())
    plot = [(k, j) for k, r in valid.items() for j in r["judgments"] if j.get("has_plot_claim")]
    c = Counter(j["label"] for _, j in plot)
    flagged = {k for k, j in plot if j["label"] in ("not_in_synopsis", "contradicted")}
    contra = {k for k, j in plot if j["label"] == "contradicted"}
    print(f"narratives judged: {len(valid)} / 30 | calls in file: {sum(len(r.get('attempts') or []) for r in recs)}")
    print(f"sentences: {n_sent} | with plot/character/tone claim: {len(plot)}")
    for lab in LABELS:
        print(f"  {lab}: {c[lab]} ({100 * c[lab] / len(plot):.1f} %)" if plot else lab)
    print(f"narratives with >=1 not_in_synopsis or contradicted: {len(flagged)} | with >=1 contradicted: {len(contra)}")
    # review sample: all contradicted + seeded random others up to 20
    rng = random.Random(2026)
    con = [(k, j) for k, j in plot if j["label"] == "contradicted"]
    rest = [(k, j) for k, j in plot if j["label"] != "contradicted"]
    sample = con + rng.sample(rest, max(0, min(len(rest), 20 - len(con))))
    (RESULTS / "plot_check_review_sample.json").write_text(json.dumps(
        [{"scenario": k[0], "repetition": k[1], **j,
          "about": next(s["about"] for s in valid[k]["sentences"] if s["id"] == j["id"])} for k, j in sample],
        ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"review sample written: {len(sample)} judgments ({len(con)} contradicted)")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt-only", action="store_true", help="print the prompts, no API call")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--limit", type=int, default=None, help="stop after this many API calls (smoke test)")
    a = ap.parse_args()
    sys.exit(summary() if a.summary else run(a.prompt_only, a.limit))
