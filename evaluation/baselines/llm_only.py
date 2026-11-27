"""Baseline 3: LLM only, no access to the graph (CHANGELOG_ROUND2.md, Phase 5).

The model (same Groq model, seed and reasoning effort as MOVIQ) receives the
raw query and returns 5 titles with their year. The titles are matched to the
catalogue (FeatureFilm + ShortFilm); the fraction that exists in it is
reported, and the metrics are computed only over the matched movies.

Matching: normalised title forms (MovieLens "Title, The" -> "The Title";
the title without its parenthesised parts AND each parenthesised alternative
title, e.g. "Twelve Monkeys (a.k.a. 12 Monkeys)" matches "12 Monkeys" and
"Twelve Monkeys"; "&" -> "and"; accents and punctuation removed;
case-insensitive; optional leading article). When several catalogue movies
share the normalised title, the one whose year is closest to the year given
by the LLM is chosen (ties: URI). A title with no catalogue form is unmatched.
"""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache

from evaluation.baselines.common import K, catalogue

TEMPERATURE = 0.2
MAX_TOKENS = 300
SYSTEM_PROMPT = (
    "You are a movie recommendation assistant. Recommend exactly 5 real, existing movies that best fit "
    "the user's request. Respond ONLY with JSON, no extra text: "
    '{"movies": [{"title": "<original English title>", "year": <release year as integer>}, ...]}'
)


def _norm_title(t: str) -> str:
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode("ascii")
    t = t.lower().replace("&", " and ")
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _keys(title: str) -> set[str]:
    from app.core.narrative_verifier import title_forms

    from app.core.narrative_verifier import display_title

    forms = set(title_forms(title))
    # Alternative titles in parentheses: "Twelve Monkeys (a.k.a. 12 Monkeys)",
    # "Spirited Away (Sen to Chihiro no kamikakushi)".
    for alt in re.findall(r"\(([^()]+)\)", title or ""):
        alt = re.sub(r"^\s*a\.k\.a\.\s*", "", alt, flags=re.IGNORECASE).strip()
        if alt:
            forms.update({alt, display_title(alt)})
    keys = set()
    for form in forms:
        n = _norm_title(form)
        if n:
            keys.add(n)
            keys.add(re.sub(r"^(the|a|an) ", "", n))
    return keys


@lru_cache(maxsize=1)
def title_index() -> dict[str, list]:
    index: dict[str, list] = {}
    for attrs in catalogue().values():
        for key in _keys(attrs.title or ""):
            index.setdefault(key, []).append(attrs)
    return index


def match_title(title: str, year: int | None):
    """MovieAttributes of the catalogue movie matching (title, year), or None."""
    cands: dict[str, object] = {}
    for key in _keys(title):
        for a in title_index().get(key, []):
            cands[a.uri] = a
    if not cands:
        return None
    ranked = sorted(cands.values(), key=lambda a: (abs((a.year or 0) - year) if (year and a.year) else 999, a.uri))
    return ranked[0]


def ask_llm(adapter, query: str) -> list[dict]:
    """One Groq call (stage "baseline_llm_only"). Raises on failure (strict)."""
    from app.adapters.llm.llm_call_log import LlmUnavailableError

    content = adapter._chat(
        "baseline_llm_only",
        [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": query}],
        temperature=TEMPERATURE,
        max_tokens=MAX_TOKENS,
        json_mode=True,
        timeout=60,
    )
    data = json.loads(content)
    movies = data.get("movies") if isinstance(data, dict) else None
    if not isinstance(movies, list):
        raise LlmUnavailableError(f"baseline LLM returned no 'movies' list: {content[:200]}")
    out = []
    for m in movies[:K]:
        if isinstance(m, dict) and m.get("title"):
            try:
                year = int(m.get("year")) if m.get("year") is not None else None
            except (TypeError, ValueError):
                year = None
            out.append({"title": str(m["title"]), "year": year})
    return out


def recommend(adapter, query: str) -> dict:
    """Returns {"llm_titles", "matched": [{title, year, uri}], "matched_uris", "match_rate"}."""
    titles = ask_llm(adapter, query)
    matched = []
    for t in titles:
        a = match_title(t["title"], t["year"])
        matched.append({**t, "uri": a.uri if a else None, "catalogue_title": a.title if a else None,
                        "catalogue_year": a.year if a else None})
    uris = [m["uri"] for m in matched if m["uri"]]
    return {
        "llm_titles": titles,
        "matched": matched,
        "matched_uris": list(dict.fromkeys(uris)),
        "match_rate": (len(uris) / len(titles)) if titles else 0.0,
    }
