from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

FORBIDDEN_PHRASES = [
    "this film offers",
    "a unique experience",
    "based on your preferences",
    "mark as favorite",
    "mark it as favorite",
    "adding favorites",
    "improve future recommendations",
    "a cinematic experience",
    "this movie offers",
    "provides a unique",
    "is a must-watch",
    "you won't be disappointed",
    "something for everyone",
    "based on the context",
    "tailored to your",
]

# (min_words, max_words) per query type
WORD_LIMITS: dict[str, tuple[int, int]] = {
    "activity": (20, 100),
    "general": (40, 320),
    "mood_driven": (50, 350),
    "social": (50, 350),
    "cold_start": (50, 350),
}

JUDGE_THRESHOLD = 0.6


@dataclass
class EvalResult:
    passed: bool
    word_count: int
    issues: list[str] = field(default_factory=list)
    judge_score: float | None = None


def validate_text(text: str, title: str, query_type: str = "general") -> EvalResult:
    """Static validation: word count, title presence, forbidden phrases."""
    issues: list[str] = []
    stripped = text.strip()
    word_count = len(stripped.split())

    lo, hi = WORD_LIMITS.get(query_type, (40, 320))
    if word_count < lo:
        issues.append(f"too_short:{word_count}<{lo}")
    if word_count > hi:
        issues.append(f"too_long:{word_count}>{hi}")

    if title and title.lower() not in stripped.lower():
        issues.append("title_not_mentioned")

    text_lower = stripped.lower()
    for phrase in FORBIDDEN_PHRASES:
        if phrase in text_lower:
            issues.append(f"forbidden:{phrase}")
            break

    return EvalResult(passed=len(issues) == 0, word_count=word_count, issues=issues)


def build_judge_prompt(
    explanation: str, title: str, context_summary: str, query_type: str
) -> str:
    type_desc = {
        "activity": "a 2-3 sentence movie pitch for the hero section",
        "general": "a 3-5 sentence recommendation explanation",
        "mood_driven": "a mood-specific recommendation explanation",
        "social": "a socially-aware recommendation explanation",
        "cold_start": "a first-time user recommendation explanation",
    }.get(query_type, "a recommendation explanation")

    # Round 2 (2.9): the narrative may only use the facts given to it, so the
    # judge no longer rewards plot/scene details beyond the provided synopsis.
    return (
        f"Evaluate the quality of {type_desc} whose first recommended movie is '{title}'.\n\n"
        f"Context: {context_summary[:200]}\n\n"
        f"Explanation:\n\"{explanation}\"\n\n"
        "Score 0-10 based on:\n"
        "- Relevance: explains clearly why each movie fits the user's request\n"
        "- Specificity: names the movies and uses concrete facts (genres, year, runtime, director, synopsis)\n"
        "- Restraint: no invented scenes or plot details, no generic filler phrases, appropriate length\n\n"
        'Respond ONLY with JSON: {"score": <int 0-10>, "reason": "<one sentence>"}'
    )


def parse_judge_score(response_text: str | None) -> float | None:
    """Parse the judge JSON response to a 0.0–1.0 score.

    Round 2 (2.11): returns None when the response cannot be parsed (it used
    to return 1.0, i.e. approve). The caller records the failure and does not
    approve the narrative.
    """
    if not response_text:
        return None
    try:
        data = json.loads(response_text)
        if "score" not in data:
            return None
        raw = float(data["score"])
        return min(max(raw, 0.0), 10.0) / 10.0
    except Exception:
        m = re.search(r'"score"\s*:\s*(\d+)', response_text)
        if m:
            return min(int(m.group(1)), 10) / 10.0
        return None


def build_retry_hint(issues: list[str]) -> str:
    """Append an issue-specific correction block to the original prompt."""
    hints: list[str] = []
    for issue in issues:
        if issue.startswith("too_short"):
            hints.append("Your response was too short — add more of the facts given for each movie (genres, year, runtime, director, synopsis, matched context).")
        elif issue.startswith("too_long"):
            hints.append("Your response was too long — cut generic filler and keep only the most vivid, concrete details.")
        elif issue == "title_not_mentioned":
            hints.append("You MUST mention the movie title explicitly at least once in your response.")
        elif issue.startswith("forbidden:"):
            phrase = issue.split(":", 1)[1]
            hints.append(f"Do NOT use the phrase '{phrase}' or similar generic statements.")
        elif issue == "low_quality":
            hints.append(
                "Be more specific about why each movie fits the request, using only the facts "
                "given for it (genres, year, runtime, director, synopsis, matched context). "
                "Do not invent scenes or plot details."
            )
    if not hints:
        return ""
    return "\n\nCRITICAL — rewrite to fix these issues:\n" + "\n".join(f"- {h}" for h in hints)
