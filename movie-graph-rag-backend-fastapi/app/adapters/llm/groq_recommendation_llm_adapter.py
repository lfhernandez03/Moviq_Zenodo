from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from time import perf_counter
from typing import TYPE_CHECKING

from groq import Groq

from app.adapters.llm.llm_call_log import LlmCall, LlmUnavailableError, log_call
from app.core.config import settings

logger = logging.getLogger(__name__)

_GROQ_NLU_TIMEOUT = 30         # seconds per extraction call
_GROQ_NARRATIVE_TIMEOUT = 90   # seconds per narrative call
_GROQ_JUDGE_TIMEOUT = 30       # seconds per judge call

# Base completion budgets (visible output). When a reasoning effort is set,
# settings.llm_reasoning_token_budget is added on top (see _chat).
_MAX_TOKENS_EXTRACTION = 300
_MAX_TOKENS_NARRATIVE = 700
_MAX_TOKENS_ACTIVITY = 200
_MAX_TOKENS_JUDGE = 100


def ping_groq(timeout_seconds: int = 5) -> bool:
    """Return True if the Groq API is reachable and the API key is valid.

    Uses the Groq SDK to list models — zero token cost, same auth path as
    real calls.  Returns False on any network or auth error.
    """
    try:
        client = Groq(api_key=settings.groq_api_key, timeout=timeout_seconds)
        client.models.list()
        return True
    except Exception:
        return False


from app.core.conversation_context import get_time_of_day, infer_children_age_hint  # noqa: E402
from app.domain.entities.query_context import QueryContext  # noqa: E402
from app.domain.entities.recommendation_models import UserContext  # noqa: E402
from app.domain.ports.recommendation_llm_client import RecommendationLlmClientPort  # noqa: E402

if TYPE_CHECKING:
    from app.domain.entities.recommendation_models import UserProfile


# ---------------------------------------------------------------------------
# Stage 1 — context extraction prompt
# Round 2: companionType "solo" -> "alone" (2.4); new fields "energy" and
# "time_of_day", only when stated explicitly (2.6); hasChildren rule (2.1).
# ---------------------------------------------------------------------------
_NLU_SYSTEM_PROMPT = (
    "You are an intent analyzer for an English movie recommendation system.\n\n"
    "EXAMPLES:\n"
    'Query: "I\'m exhausted from work, something short to relax"\n'
    'Response: {"intent": "general", "mood": "relaxed", "energy": "low", "time_of_day": null, "social_context": null, "genres": [], "director_hint": null, "year_range": null, "runtime_max": 90, "exclusions": []}\n\n'
    'Query: "We\'re 6 friends, Friday night, something fun"\n'
    'Response: {"intent": "comedy", "mood": "excited", "energy": null, "time_of_day": "evening", "social_context": {"companionType": "friends", "hasChildren": false, "numberOfPeople": 6}, "genres": ["Comedy"], "director_hint": null, "year_range": null, "runtime_max": null, "exclusions": []}\n\n'
    'Query: "Something to watch with my young kids this afternoon"\n'
    'Response: {"intent": "family", "mood": "happy", "energy": null, "time_of_day": "afternoon", "social_context": {"companionType": "family", "hasChildren": true, "numberOfPeople": 4}, "genres": ["Animation", "Family"], "director_hint": null, "year_range": null, "runtime_max": null, "exclusions": []}\n\n'
    'Query: "I want to cry, nothing with action"\n'
    'Response: {"intent": "drama", "mood": "sad", "energy": null, "time_of_day": null, "social_context": null, "genres": ["Drama", "Romance"], "director_hint": null, "year_range": null, "runtime_max": null, "exclusions": ["Action"]}\n\n'
    'Query: "Romantic movie for my partner, something from the 90s"\n'
    'Response: {"intent": "romance", "mood": "romantic", "energy": null, "time_of_day": null, "social_context": {"companionType": "partner", "hasChildren": false, "numberOfPeople": 2}, "genres": ["Romance"], "director_hint": null, "year_range": [1990, 1999], "runtime_max": null, "exclusions": []}\n\n'
    'Query: "Something by Nolan, intense sci-fi"\n'
    'Response: {"intent": "scifi", "mood": "excited", "energy": "high", "time_of_day": null, "social_context": null, "genres": ["Science Fiction"], "director_hint": "Christopher Nolan", "year_range": null, "runtime_max": null, "exclusions": []}\n\n'
    'Query: "I have one hour, something light that doesn\'t make me think"\n'
    'Response: {"intent": "general", "mood": "relaxed", "energy": "low", "time_of_day": null, "social_context": null, "genres": ["Comedy"], "director_hint": null, "year_range": null, "runtime_max": 60, "exclusions": []}\n\n'
    'Query: "I want adventure, adrenaline, something epic"\n'
    'Response: {"intent": "action", "mood": "adventurous", "energy": "high", "time_of_day": null, "social_context": null, "genres": ["Action", "Adventure"], "director_hint": null, "year_range": null, "runtime_max": null, "exclusions": []}\n\n'
    "RULES:\n"
    "- mood: choose the closest enum value. NEVER return a value outside the enum. If no clear emotional signal, use null.\n"
    "- energy: only if the user explicitly describes the desired intensity or pace: calm, light, relaxing, low-key → \"low\"; "
    "intense, adrenaline, high-energy, thrilling → \"high\"; a stated middle ground → \"medium\". Otherwise null.\n"
    "- time_of_day: only if the user explicitly says when they will watch: \"this morning\" → \"morning\"; "
    "\"this afternoon\" → \"afternoon\"; \"tonight\", \"this evening\", \"Friday night\" → \"evening\"; "
    "\"late at night\", \"after midnight\" → \"night\". Otherwise null (\"this weekend\" → null).\n"
    "- social_context.companionType: \"alone\" when the user will watch by themselves; \"partner\", \"friends\" or \"family\" otherwise. "
    "Use null for social_context if the query says nothing about company.\n"
    "- social_context.hasChildren: true only if children will watch.\n"
    "- If user mentions a director or actor by name, extract it in director_hint.\n"
    "- \"without X\", \"no X\", \"nothing with X\" → add X to exclusions.\n"
    "- year_range: only if user explicitly mentions a time period, decade or year range.\n"
    "- numberOfPeople: infer from context (\"we're 6\" → 6, \"with my partner\" → 2, \"with my family\" → 4, \"with my kids\" → 4).\n"
    "- runtime_max: only for explicit restrictions. \"something short\" → 90. \"I have one hour\" → 60. \"I have 90 minutes\" → 90.\n"
    "- If user mentions a genre, map it to the English enum name.\n"
    "- Respond ONLY with JSON. No extra text, no backticks, no explanations.\n\n"
    "{\n"
    '  "intent": "general|action|romance|horror|comedy|family|scifi|thriller|drama",\n'
    '  "mood": null | "relaxed|excited|sad|happy|neutral|stressed|anxious|bored|curious|romantic|nostalgic|adventurous|nervous",\n'
    '  "energy": null | "low|medium|high",\n'
    '  "time_of_day": null | "morning|afternoon|evening|night",\n'
    '  "social_context": null | {"companionType": "alone|partner|friends|family", '
    '"hasChildren": bool, "numberOfPeople": int},\n'
    '  "genres": ["Action","Drama","Comedy","Romance","Horror","Family",'
    '"Animation","Science Fiction","Thriller"],\n'
    '  "director_hint": null | "string",\n'
    '  "year_range": null | [min_year_int, max_year_int],\n'
    '  "runtime_max": null | int,\n'
    '  "exclusions": []\n'
    "}"
)


# ---------------------------------------------------------------------------
# Stage 5 — grounded narrative (round 2, 2.9)
# ---------------------------------------------------------------------------
QUERY_TYPE_INSTRUCTIONS: dict[str, str] = {
    "general": (
        "Explain in 5-7 sentences why these movies match what the user is looking for, "
        "relating the facts of each movie to the request."
    ),
    "activity": (
        "Write a 2-3 sentence pitch (max 90 words) for the first movie, using only its fact sheet. "
        "End with what kind of viewer or mood it suits. No score data."
    ),
    "cold_start": (
        "This is the user's first interaction with the system, so these recommendations are based only on their query. "
        "Explain in 5-7 sentences why these movies fit the request, and point out the variety of genres among them."
    ),
    "mood_driven": (
        "The user's mood was the main signal for this selection. "
        "Explain in 5-7 sentences how each movie connects with that mood, using its genres, synopsis and matched context."
    ),
    "social": (
        "The viewing company was the main signal for this selection. "
        "Explain in 5-7 sentences why these movies suit that company. "
        "If children will watch, say which movies are marked kid-friendly in their fact sheet."
    ),
}

_EXPLANATION_SYSTEM_PROMPT = (
    "You are a movie recommendation assistant. Explain to the user why the recommended movies fit their request. "
    "Always respond in English.\n"
    "STRICT GROUNDING RULES:\n"
    "1. Use ONLY the facts in the FACT SHEETS: title, year, runtime, genres, director, kid-friendly flag, "
    "synopsis and matched context.\n"
    "2. Do not invent or add plot points, scenes, characters, actors, awards, quotes or any other detail that is "
    "not in the fact sheet. If a movie has no synopsis, do not describe its plot: talk only about its genres, "
    "year, runtime, director and matched context.\n"
    "3. Mention only the recommended movies. Never mention any other movie title, except one the user named in the query.\n"
    "4. When you state a year, a runtime or a director, copy it exactly from that movie's fact sheet.\n"
    "5. Write each recommended title in bold exactly as given (for example **Title**). "
    "Do not use bold, italics or quotation marks for anything else."
)

_PROFILE_NLU_SYSTEM_PROMPT = (
    "You are an intent analyzer for an English movie recommendation system.\n"
    "The user has a profile with preference history.\n\n"
    "SPECIAL BEHAVIOR:\n"
    "- If the query is AMBIGUOUS (e.g. 'something good', 'I don't know what to watch', 'surprise me') and profile is available,\n"
    "  INFER the intent from the profile instead of returning empty fields.\n"
    "- If the message is clearly a GREETING, SMALL TALK, or question NOT related to movies\n"
    "  (e.g. 'how are you?', 'who are you?', 'what is the capital of France?'), return off_topic=true.\n"
    "- 'Hi, I want something good' → off_topic=false (there is intent to watch something).\n"
    "- 'Hi' alone, 'How are you?' → off_topic=true.\n\n"
    "EXAMPLES:\n"
    'Query: "Hi, how are you?"\n'
    'Response: {"off_topic": true, "intent": "general", "mood": null, "social_context": null, "genres": [], "director_hint": null, "year_range": null, "runtime_max": null, "exclusions": []}\n\n'
    'Query: "I don\'t know what to watch" (user with profile: Comedy 80%, Drama 40%, dominant mood: relaxed)\n'
    'Response: {"off_topic": false, "intent": "comedy", "mood": "relaxed", "social_context": null, "genres": ["Comedy"], "director_hint": null, "year_range": null, "runtime_max": null, "exclusions": []}\n\n'
    'Query: "Something scary for tonight"\n'
    'Response: {"off_topic": false, "intent": "horror", "mood": "excited", "social_context": null, "genres": ["Horror"], "director_hint": null, "year_range": null, "runtime_max": null, "exclusions": []}\n\n'
    "RULES:\n"
    "- off_topic: true ONLY if the message has no relation to movies/series/recommendations.\n"
    "- mood: choose the closest enum value. NEVER return a value outside the enum. If no clear emotional signal, use null.\n"
    "- If user mentions a director or actor by name, extract it in director_hint.\n"
    "- 'without X', 'no X', 'nothing with X' → add X to exclusions.\n"
    "- year_range: only if user explicitly mentions a time period, decade or year range.\n"
    "- runtime_max: only for explicit restrictions. 'something short' → 90. 'I have one hour' → 60.\n"
    "- If user mentions a genre, map it to the English enum name.\n"
    "- Respond ONLY with JSON. No extra text, no backticks, no explanations.\n\n"
    "{\n"
    '  "off_topic": false | true,\n'
    '  "intent": "general|action|romance|horror|comedy|family|scifi|thriller|drama",\n'
    '  "mood": null | "relaxed|excited|sad|happy|neutral|stressed|anxious|bored|curious|romantic|nostalgic|adventurous|nervous",\n'
    '  "social_context": null | {"companionType": "alone|partner|friends|family", '
    '"hasChildren": bool, "numberOfPeople": int},\n'
    '  "genres": ["Action","Drama","Comedy","Romance","Horror","Family",'
    '"Animation","Science Fiction","Thriller"],\n'
    '  "director_hint": null | "string",\n'
    '  "year_range": null | [min_year_int, max_year_int],\n'
    '  "runtime_max": null | int,\n'
    '  "exclusions": []\n'
    "}"
)

_GREETING_SYSTEM_PROMPT = (
    "You are Moviq, a virtual movie recommendation assistant. "
    "The user has sent you a message that is not a movie query. "
    "Respond in a friendly, very brief manner (2-3 sentences maximum) and in English. "
    "Invite them to make a recommendation query. "
    "Suggest 1-2 concrete examples of questions they can ask you. "
    "Don't introduce yourself in each response if it seems like a continuous conversation."
)

_ENERGY_VALUES = {"low", "medium", "high"}
_TIME_VALUES = {"morning", "afternoon", "evening", "night"}
_SYNOPSIS_MAX_CHARS = 1200


_TRY_AGAIN = re.compile(r"try again in\s+(?:(\d+)m)?\s*([\d.]+)\s*(ms|s)", re.IGNORECASE)


def _retry_wait_seconds(exc: Exception) -> float | None:
    """Seconds to wait before retrying, or None if the error is not retryable.

    Retryable: HTTP 429 (rate limit) and HTTP 5xx. The wait is the server's
    hint (``retry-after`` header or "try again in Xs/ms" in the message) plus
    0.5 s, at least 1 s and at most 65 s; 20 s if there is no hint.
    """
    status = getattr(exc, "status_code", None)
    if status is None or not (status == 429 or 500 <= int(status) < 600):
        return None
    hint = None
    response = getattr(exc, "response", None)
    if response is not None:
        ra = response.headers.get("retry-after")
        try:
            hint = float(ra) if ra is not None else None
        except ValueError:
            hint = None
    if hint is None:
        m = _TRY_AGAIN.search(str(exc))
        if m:
            minutes = float(m.group(1) or 0)
            value = float(m.group(2))
            hint = minutes * 60 + (value / 1000.0 if m.group(3).lower() == "ms" else value)
    if hint is None:
        hint = 20.0
    return min(65.0, max(1.0, hint + 0.5))


def _to_int(value) -> int | None:
    try:
        return int(value) if value is not None and str(value).strip() != "" else None
    except (TypeError, ValueError):
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return None


def _parse_enum(value, allowed: set[str]) -> str | None:
    if value is None:
        return None
    v = str(value).strip().lower()
    return v if v in allowed else None


def _parse_year_range(value) -> tuple[int, int] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    lo, hi = _to_int(value[0]), _to_int(value[1])
    if lo is None or hi is None:
        return None
    lo, hi = min(lo, hi), max(lo, hi)
    if lo < 1870 or hi > 2100:
        return None
    return (lo, hi)


@dataclass
class ExplanationResult:
    """Stage-5 output with its quality-control trail (round 2)."""
    text: str
    source: str                       # "llm" | "template_fallback"
    judge_score: float | None = None
    judge_status: str = "not_run"     # "ok" | "error" | "not_run"
    approved: bool = False            # judge ran and score >= threshold
    static_issues: list[str] = field(default_factory=list)
    regenerations: list[str] = field(default_factory=list)
    judge_raw: str | None = None      # raw JSON returned by the judge ({"score", "reason"})
    judged_text: str | None = None    # the text the judge scored (a low score may replace it)

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "judgeScore": self.judge_score,
            "judgeStatus": self.judge_status,
            "approved": self.approved,
            "staticIssues": self.static_issues,
            "regenerations": self.regenerations,
            "judgeRaw": self.judge_raw,
            "judgedText": self.judged_text,
        }


class GroqRecommendationLlmAdapter(RecommendationLlmClientPort):

    # ── Single entry point for every Groq chat call (round 2, 2.12) ─────────
    def _chat(
        self,
        stage: str,
        messages: list[dict],
        temperature: float,
        max_tokens: int,
        json_mode: bool = False,
        timeout: float | None = None,
    ) -> str:
        """Call Groq, log the call (model, temperature, seed, latency) and return the text.

        Raises on any error or empty content; callers decide whether a
        fallback is allowed (never in strict mode).
        """
        budget = max_tokens + (settings.llm_reasoning_token_budget if settings.groq_reasoning_effort else 0)
        kwargs: dict = {
            "model": settings.groq_model,
            "messages": messages,
            "temperature": temperature,
            "max_completion_tokens": budget,
        }
        if settings.groq_seed is not None:
            kwargs["seed"] = settings.groq_seed
        if settings.groq_reasoning_effort:
            kwargs["reasoning_effort"] = settings.groq_reasoning_effort
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        # Round 2: the SDK's own silent retries are disabled (max_retries=0). On
        # HTTP 429 / 5xx we retry here, and EVERY attempt is logged as a call.
        client_kwargs = {"api_key": settings.groq_api_key, "max_retries": 0}
        if timeout:
            client_kwargs["timeout"] = timeout
        client = Groq(**client_kwargs)
        attempt = 0
        while True:
            attempt += 1
            t0 = perf_counter()
            finish_reason = None
            prompt_tokens = completion_tokens = None
            try:
                response = client.chat.completions.create(**kwargs)
                choice = response.choices[0]
                finish_reason = getattr(choice, "finish_reason", None)
                usage = getattr(response, "usage", None)
                if usage is not None:
                    prompt_tokens = getattr(usage, "prompt_tokens", None)
                    completion_tokens = getattr(usage, "completion_tokens", None)
                content = choice.message.content
                if not content or not content.strip():
                    raise LlmUnavailableError(f"empty completion (finish_reason={finish_reason})")
            except Exception as exc:
                wait = _retry_wait_seconds(exc) if attempt <= settings.llm_max_retries else None
                log_call(LlmCall(
                    stage=stage, model=settings.groq_model, temperature=temperature,
                    seed=settings.groq_seed, reasoning_effort=settings.groq_reasoning_effort,
                    max_tokens=budget, ok=False, latency_ms=int((perf_counter() - t0) * 1000),
                    error=f"{type(exc).__name__}: {exc}"[:500], finish_reason=finish_reason,
                    prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
                    http_status=getattr(exc, "status_code", None), attempt=attempt, retry_wait_s=wait,
                ))
                if wait is None:
                    raise
                logger.warning("Groq %s attempt %d failed (%s); retrying in %.1fs", stage, attempt,
                               type(exc).__name__, wait)
                time.sleep(wait)
                continue
            log_call(LlmCall(
                stage=stage, model=settings.groq_model, temperature=temperature,
                seed=settings.groq_seed, reasoning_effort=settings.groq_reasoning_effort,
                max_tokens=budget, ok=True, latency_ms=int((perf_counter() - t0) * 1000),
                finish_reason=finish_reason, prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
                attempt=attempt,
            ))
            return content

    # ── Keyword fallback (never silent: extraction_source="keyword_fallback") ─
    def _keyword_extract_context(self, query_lower: str) -> QueryContext:
        social_context = None
        if any(token in query_lower for token in ["alone", "by myself", "solo", "myself"]):
            social_context = {"companionType": "alone", "hasChildren": False, "numberOfPeople": 1}
        elif any(token in query_lower for token in ["colleagues", "coworkers", "work friends"]):
            social_context = {"companionType": "friends", "hasChildren": False, "numberOfPeople": 4}
        elif any(token in query_lower for token in ["friends", "group", "buddy"]):
            social_context = {"companionType": "friends", "hasChildren": False, "numberOfPeople": 3}
        elif any(token in query_lower for token in ["partner", "girlfriend", "boyfriend", "spouse"]):
            social_context = {"companionType": "partner", "hasChildren": False, "numberOfPeople": 2}
        elif any(token in query_lower for token in ["family", "kids", "children", "children"]):
            social_context = {"companionType": "family", "hasChildren": True, "numberOfPeople": 4}

        mood = None
        if any(token in query_lower for token in ["relax", "tranquil", "light", "calm", "chill"]):
            mood = "relaxed"
        elif any(token in query_lower for token in ["action", "emotion", "intense", "adrenaline"]):
            mood = "excited"
        elif any(token in query_lower for token in ["sad", "cry", "emotional"]):
            mood = "sad"
        elif any(token in query_lower for token in ["happy", "joy", "fun", "funny"]):
            mood = "happy"
        elif any(token in query_lower for token in ["stress", "anxious", "overwhelm", "tired"]):
            mood = "stressed"
        elif any(token in query_lower for token in ["anxious", "nervous", "worried", "panic"]):
            mood = "anxious"
        elif any(token in query_lower for token in ["boring", "bored", "dull"]):
            mood = "bored"
        elif any(token in query_lower for token in ["nostalgic", "memory", "remember", "throwback"]):
            mood = "nostalgic"
        elif any(token in query_lower for token in ["romantic", "love", "romantic", "in love"]):
            mood = "romantic"
        elif any(token in query_lower for token in ["curious", "interesting", "discover", "explore"]):
            mood = "curious"
        elif any(token in query_lower for token in ["adventure", "adrenaline", "epic", "epic", "pure action"]):
            mood = "adventurous"
        elif any(token in query_lower for token in ["focus", "concentrate", "productive"]):
            mood = "neutral"

        runtime_max = None
        for minutes in [60, 75, 90, 100, 120, 150]:
            if str(minutes) in query_lower:
                runtime_max = minutes
                break

        range_match = re.search(r"(19\d{2}|20\d{2})\D+(19\d{2}|20\d{2})", query_lower)
        year_range = None
        if range_match:
            start_year = int(range_match.group(1))
            end_year = int(range_match.group(2))
            year_range = [min(start_year, end_year), max(start_year, end_year)]

        exclusions: list[str] = []
        for marker in ["without ", "except ", "excluding "]:
            if marker in query_lower:
                tail = query_lower.split(marker, 1)[1].split(".", 1)[0].strip()
                if tail:
                    exclusions.append(tail)

        genre_aliases = {
            "action": "Action", "drama": "Drama",
            "comedy": "Comedy", "romantic": "Romance", "romance": "Romance",
            "horror": "Horror", "scary": "Horror",
            "family": "Family", "animation": "Animation",
            "sci-fi": "Science Fiction", "scifi": "Science Fiction", "science fiction": "Science Fiction",
            "thriller": "Thriller", "fantasy": "Fantasy",
            "mystery": "Mystery", "adventure": "Adventure", "musical": "Musical",
            "western": "Western", "crime": "Crime", "war": "War",
        }
        preferred_genres: list[str] = []
        for keyword, genre_name in genre_aliases.items():
            if keyword in query_lower and genre_name not in preferred_genres:
                preferred_genres.append(genre_name)

        return QueryContext(
            intent="general",
            mood=mood,
            social_context=social_context,
            genres=preferred_genres,
            year_range=year_range,
            runtime_max=runtime_max,
            exclusions=exclusions,
        )

    def _call_nlu_with_system(self, system_prompt: str, user_message: str) -> dict:
        """Generic Groq NLU call with a custom system prompt and pre-built user message."""
        content = self._chat(
            "extraction_profile",
            [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_message}],
            temperature=settings.llm_temperature_extraction,
            max_tokens=_MAX_TOKENS_EXTRACTION,
            json_mode=True,
            timeout=_GROQ_NLU_TIMEOUT,
        )
        return json.loads(content)

    def _call_nlu(self, query: str) -> dict:
        content = self._chat(
            "extraction",
            [{"role": "system", "content": _NLU_SYSTEM_PROMPT}, {"role": "user", "content": query}],
            temperature=settings.llm_temperature_extraction,
            max_tokens=_MAX_TOKENS_EXTRACTION,
            json_mode=True,
            timeout=_GROQ_NLU_TIMEOUT,
        )
        data = json.loads(content)
        if not isinstance(data, dict):
            raise LlmUnavailableError(f"extraction returned {type(data).__name__}, expected a JSON object")
        return data

    def extract_query_context(self, query: str) -> QueryContext:
        try:
            data = self._call_nlu(query)
            return QueryContext.model_validate(data)
        except Exception as exc:
            if settings.llm_strict:
                raise LlmUnavailableError(f"extraction failed: {exc}") from exc
            logger.warning("LLM extraction FAILED, using keyword fallback: %s: %s", type(exc).__name__, exc)
            return self._keyword_extract_context(query.lower())

    def _context_from_llm(self, data: dict, query: str, now, session_id) -> UserContext:
        social = data.get("social_context") or {}
        if not isinstance(social, dict):
            social = {}
        companion = social.get("companionType")
        return UserContext(
            mood=data.get("mood"),
            companion=str(companion).strip().lower() if companion else None,
            has_children=bool(social.get("hasChildren", False)),
            energy=_parse_enum(data.get("energy"), _ENERGY_VALUES),
            genres=[str(g) for g in (data.get("genres") or []) if str(g).strip()],
            runtime_max=_to_int(data.get("runtime_max")),
            exclusions=[str(e) for e in (data.get("exclusions") or []) if str(e).strip()],
            confidence=0.9,
            time_of_day=get_time_of_day(now),
            children_age_hint=infer_children_age_hint(query),
            session_id=session_id,
            raw_query=query,
            year_range=_parse_year_range(data.get("year_range")),
            time_of_day_query=_parse_enum(data.get("time_of_day"), _TIME_VALUES),
            extraction_source="llm",
        )

    def _context_from_keywords(self, query: str, now, session_id) -> UserContext:
        qctx = self._keyword_extract_context(query.lower())
        social = qctx.social_context or {}
        return UserContext(
            mood=qctx.mood,
            companion=social.get("companionType"),
            has_children=bool(social.get("hasChildren", False)),
            energy=None,
            genres=list(qctx.genres or []),
            runtime_max=qctx.runtime_max,
            exclusions=list(qctx.exclusions or []),
            confidence=0.5,
            time_of_day=get_time_of_day(now),
            children_age_hint=infer_children_age_hint(query),
            session_id=session_id,
            raw_query=query,
            year_range=tuple(qctx.year_range) if qctx.year_range else None,
            extraction_source="keyword_fallback",
        )

    def extract_user_context(
        self,
        query: str,
        now: datetime | None = None,
        session_id: str | None = None,
    ) -> UserContext:
        """Stage 1. In strict mode (settings.llm_strict) any failure raises
        LlmUnavailableError; otherwise the keyword fallback is used and flagged
        with ``extraction_source="keyword_fallback"`` and confidence 0.5."""
        try:
            data = self._call_nlu(query)
        except Exception as exc:
            if settings.llm_strict:
                raise LlmUnavailableError(f"extraction failed: {type(exc).__name__}: {exc}") from exc
            logger.warning("LLM extraction FAILED, using keyword fallback: %s: %s", type(exc).__name__, exc)
            return self._context_from_keywords(query, now, session_id)
        return self._context_from_llm(data, query, now, session_id)

    def extract_user_context_with_profile(
        self,
        query: str,
        profile: "UserProfile",
        favorites_sample: list[str],
        recent_queries: list[str],
        topological_type: str,
        dominant_cluster_labels: list[str],
        accumulated_context: "UserContext | None",
        now: "datetime | None" = None,
        conversation_history: list[dict] | None = None,
    ) -> UserContext:
        # Build enriched user message with profile context
        genre_info = ", ".join(
            f"{g} ({w:.0%})"
            for g, w in sorted(
                (profile.genre_weights or {}).items(), key=lambda x: -x[1]
            )[:4]
        ) or "no history"

        acc_parts: list[str] = []
        if accumulated_context:
            if accumulated_context.mood:
                acc_parts.append(f"mood={accumulated_context.mood}")
            if accumulated_context.genres:
                acc_parts.append(f"genres={accumulated_context.genres}")
            if accumulated_context.companion:
                acc_parts.append(f"companion={accumulated_context.companion}")
            if accumulated_context.runtime_max:
                acc_parts.append(f"max_runtime={accumulated_context.runtime_max}")
            if accumulated_context.exclusions:
                acc_parts.append(f"excluded={accumulated_context.exclusions}")
        acc_summary = ", ".join(acc_parts) or "no previous context"

        # Fallback: if no accumulated context but we have the raw message history,
        # summarize the last 3 user turns so the LLM has some prior context.
        if not acc_parts and conversation_history:
            prior_user = [
                m["content"]
                for m in conversation_history
                if m.get("role") == "user"
            ][-3:]
            if prior_user:
                acc_summary = "prior messages: " + " | ".join(prior_user)

        user_message = (
            f"USER CONTEXT:\n"
            f"- Favorite genres: {genre_info}\n"
            f"- Predominant mood: {profile.dominant_mood or 'unknown'}\n"
            f"- Exploration profile: {topological_type}\n"
            f"- Frequent thematic communities: {', '.join(dominant_cluster_labels[:3]) or 'none'}\n"
            f"- Recent favorites: {', '.join(favorites_sample[:5]) or 'none yet'}\n"
            f"- Recent searches: {'; '.join(recent_queries[:3]) or 'none'}\n"
            f"- Accumulated session context: {acc_summary}\n\n"
            f"CURRENT QUERY: {query}\n\n"
            "INSTRUCTION: If the query is ambiguous, use the profile to infer intent. "
            "If it's not a movie query, return off_topic=true."
        )

        try:
            data = self._call_nlu_with_system(_PROFILE_NLU_SYSTEM_PROMPT, user_message)
        except Exception as exc:
            if settings.llm_strict:
                raise LlmUnavailableError(f"profile extraction failed: {exc}") from exc
            logger.warning("extract_user_context_with_profile LLM FAILED, keyword fallback: %s", exc)
            return self._context_from_keywords(query, now, None)

        ctx = self._context_from_llm(data, query, now, None)
        ctx.off_topic = bool(data.get("off_topic", False))
        # Profile fallback: if low signal but warm user, infer from history
        low_signal = not ctx.off_topic and not ctx.mood and not ctx.genres and not ctx.companion
        if low_signal and not profile.is_cold_start:
            ctx.mood = profile.dominant_mood
            ctx.genres = [
                g for g, _ in sorted(
                    (profile.genre_weights or {}).items(), key=lambda x: -x[1]
                )[:2]
            ]
            ctx.confidence = 0.65
        return ctx

    def generate_greeting_response(
        self,
        query: str,
        user_name: str | None = None,
        is_cold_start: bool = True,
    ) -> str:
        try:
            user_msg = f"User message: {query}"
            if not is_cold_start:
                user_msg += "\n(The user has already used the system before)"
            return self._chat(
                "greeting",
                [{"role": "system", "content": _GREETING_SYSTEM_PROMPT}, {"role": "user", "content": user_msg}],
                temperature=0.7,
                max_tokens=150,
            )
        except Exception as exc:
            logger.warning("generate_greeting_response failed: %s", exc)
            return (
                "Hello! I'm Moviq, your movie recommendation assistant. "
                "You can ask me things like: 'What to watch tonight with my partner?' "
                "or 'Something horror for the weekend'. What would you like to watch?"
            )

    # ── Stage 5: grounded narrative ─────────────────────────────────────────
    @staticmethod
    def _fact_sheet_lines(index: int, movie: dict) -> list[str]:
        from app.core.narrative_verifier import display_title

        title = display_title(str(movie.get("title") or "Untitled"))
        year = movie.get("releaseDate") or "unknown"
        runtime = f"{movie['runtime']} min" if movie.get("runtime") else "unknown"
        genres = ", ".join(movie.get("genres") or ([movie["genreName"]] if movie.get("genreName") else [])) or "unknown"
        directors = ", ".join(movie.get("directors") or []) or "unknown"
        kid = movie.get("kidFriendly")
        kid_txt = "yes" if kid is True else ("no" if kid is False else "unknown")
        present = list(movie.get("contextPresent") or [])
        matched = list(movie.get("contextMatched") or [])
        values = movie.get("contextValues") or {}
        if present:
            matched_txt = ", ".join(f"{d}={values.get(d, '?')}" for d in matched) or "none"
            context_line = f"   - Matched context: {matched_txt} ({len(matched)} of {len(present)} requested dimensions)"
        else:
            context_line = "   - Matched context: the query has no mood, company, energy or time-of-day signal"
        synopsis = (movie.get("plotSummary") or "").strip()
        if len(synopsis) > _SYNOPSIS_MAX_CHARS:
            synopsis = synopsis[:_SYNOPSIS_MAX_CHARS].rsplit(" ", 1)[0] + " [...]"
        return [
            f"{index}. **{title}**",
            f"   - Year: {year} | Runtime: {runtime} | Genres: {genres} | Director: {directors} | Kid-friendly: {kid_txt}",
            context_line,
            f"   - Synopsis: {synopsis if synopsis else 'not available'}",
        ]

    def _build_prompt(
        self,
        query: str,
        context_summary: str,
        movies_with_scores: list[dict],
        semantic_hint: str = "",
        query_type: str = "general",
    ) -> str:
        query_type_instruction = QUERY_TYPE_INSTRUCTIONS.get(
            query_type, QUERY_TYPE_INSTRUCTIONS["general"]
        )
        if not movies_with_scores:
            return (
                "Respond in English in 2-3 sentences: explain that no movie in the catalogue matched the request "
                "and suggest a more general query. Do not name any movie.\n\n"
                f"User query: {query}\n"
                f"Extracted context: {context_summary}"
            )

        sheets: list[str] = []
        for i, movie in enumerate(movies_with_scores[:5], start=1):
            sheets.extend(self._fact_sheet_lines(i, movie))
        return (
            f"{query_type_instruction}\n\n"
            f"User query: {query}\n"
            f"Extracted context: {context_summary}\n\n"
            "FACT SHEETS (the only information you may use):\n"
            + "\n".join(sheets)
        )

    def _fallback_explanation(
        self,
        query: str,
        context_summary: str,
        movies_with_scores: list[dict],
    ) -> str:
        if not movies_with_scores:
            return (
                "Unfortunately, I couldn't find movies that exactly match your search at this time. "
                f"Your query was: '{query}'. Try a more general search."
            )
        titles_with_genres = []
        for movie in movies_with_scores[:5]:
            title = movie.get("title", "No title")
            genre = movie.get("genreName", "")
            year = movie.get("releaseDate", "")
            titles_with_genres.append(f"{title} ({genre}, {year})" if genre else title)
        titles_str = ", ".join(titles_with_genres)
        return (
            f"Based on your query '{query}', here are my recommendations: {titles_str}. "
            f"These movies align with the context I detected ({context_summary})."
        )

    def _generate_explanation_once(
        self,
        query: str,
        context_summary: str,
        movies_with_scores: list[dict],
        semantic_hint: str,
        query_type: str,
        extra_hint: str = "",
    ) -> str | None:
        """One narrative call. Returns None on failure (strict mode: raises)."""
        max_tokens = _MAX_TOKENS_ACTIVITY if query_type == "activity" else _MAX_TOKENS_NARRATIVE
        base_prompt = self._build_prompt(query, context_summary, movies_with_scores, semantic_hint, query_type)
        prompt = base_prompt + extra_hint if extra_hint else base_prompt
        try:
            return self._chat(
                "narrative",
                [{"role": "system", "content": _EXPLANATION_SYSTEM_PROMPT}, {"role": "user", "content": prompt}],
                temperature=settings.llm_temperature_narrative,
                max_tokens=max_tokens,
                timeout=_GROQ_NARRATIVE_TIMEOUT,
            )
        except Exception as exc:
            if settings.llm_strict:
                raise LlmUnavailableError(f"narrative failed: {type(exc).__name__}: {exc}") from exc
            logger.warning("Groq narrative call FAILED: %s", exc)
            return None

    def _call_judge(
        self, explanation: str, title: str, context_summary: str, query_type: str
    ) -> float | None:
        """LLM-as-a-judge. Round 2 (2.11): returns None on any failure (it used
        to return 1.0, i.e. approve). The failure is in the call log."""
        return self.call_judge_raw(explanation, title, context_summary, query_type)[0]

    def call_judge_raw(
        self, explanation: str, title: str, context_summary: str, query_type: str
    ) -> tuple[float | None, str | None]:
        """Judge call returning (score, raw JSON text of the judge) — the raw
        text includes the judge's one-sentence "reason" (round 2)."""
        from app.adapters.llm.explanation_evaluator import build_judge_prompt, parse_judge_score

        prompt = build_judge_prompt(explanation, title, context_summary, query_type)
        try:
            content = self._chat(
                "judge",
                [
                    {"role": "system", "content": "You are a movie explanation quality judge. Respond only with valid JSON."},
                    {"role": "user", "content": prompt},
                ],
                temperature=settings.llm_temperature_judge,
                max_tokens=_MAX_TOKENS_JUDGE,
                json_mode=True,
                timeout=_GROQ_JUDGE_TIMEOUT,
            )
        except Exception as exc:
            logger.warning("Groq judge call FAILED (not approving): %s", exc)
            return None, None
        score = parse_judge_score(content)
        if score is None:
            logger.warning("Groq judge response unparseable (not approving): %r", content[:200])
        return score, content

    def generate_grounded_explanation(
        self,
        query: str,
        context_summary: str,
        movies_with_scores: list[dict],
        semantic_hint: str = "",
        query_type: str = "general",
    ) -> ExplanationResult:
        from app.core.narrative_verifier import display_title
        from app.adapters.llm.explanation_evaluator import (
            validate_text, build_retry_hint, JUDGE_THRESHOLD,
        )

        title = display_title(movies_with_scores[0].get("title", "")) if movies_with_scores else ""

        text = self._generate_explanation_once(
            query, context_summary, movies_with_scores, semantic_hint, query_type
        )
        if not text:
            return ExplanationResult(
                text=self._fallback_explanation(query, context_summary, movies_with_scores),
                source="template_fallback",
            )
        result = ExplanationResult(text=text, source="llm")

        # Static validation (word count, title presence, forbidden phrases)
        eval_result = validate_text(text, title, query_type)
        result.static_issues = list(eval_result.issues)
        if eval_result.issues:
            retry = self._generate_explanation_once(
                query, context_summary, movies_with_scores, semantic_hint, query_type,
                extra_hint=build_retry_hint(eval_result.issues),
            )
            result.regenerations.append("static_issues")
            if retry:
                result.text = retry

        # LLM-as-a-judge
        result.judged_text = result.text
        judge_score, result.judge_raw = self.call_judge_raw(result.text, title, context_summary, query_type)
        result.judge_score = judge_score
        if judge_score is None:
            result.judge_status = "error"
            result.approved = False
            if settings.llm_strict:
                raise LlmUnavailableError("judge failed or returned an unparseable score")
            return result
        result.judge_status = "ok"
        result.approved = judge_score >= JUDGE_THRESHOLD
        if not result.approved:
            retry = self._generate_explanation_once(
                query, context_summary, movies_with_scores, semantic_hint, query_type,
                extra_hint=build_retry_hint(["low_quality"]),
            )
            result.regenerations.append("low_quality")
            if retry:
                result.text = retry
        return result

    def generate_recommendation_explanation(
        self,
        query: str,
        context_summary: str,
        movies_with_scores: list[dict],
        semantic_hint: str = "",
        query_type: str = "general",
    ) -> str:
        return self.generate_grounded_explanation(
            query, context_summary, movies_with_scores, semantic_hint, query_type
        ).text
