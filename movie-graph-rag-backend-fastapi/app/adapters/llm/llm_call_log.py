"""Per-request registry of LLM calls (CHANGELOG_ROUND2.md, 2.12).

Every call made through ``GroqRecommendationLlmAdapter._chat`` is appended to
the recorder active in the current context, so the use case can report the
model, temperature, seed and number of calls of each recommendation.
"""
from __future__ import annotations

import contextvars
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from typing import Iterator


class LlmUnavailableError(RuntimeError):
    """Raised in strict mode when an LLM call fails or returns unusable output."""


@dataclass
class LlmCall:
    stage: str                     # "extraction" | "narrative" | "judge" | "baseline_llm_only" | ...
    model: str
    temperature: float
    seed: int | None
    reasoning_effort: str | None
    max_tokens: int
    ok: bool
    latency_ms: int
    error: str | None = None
    finish_reason: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    http_status: int | None = None     # HTTP status of a failed attempt (429 = rate limit)
    attempt: int = 1                   # 1 = first try; >1 = our own retry after a 429/5xx
    retry_wait_s: float | None = None  # wait applied after this failed attempt (None if not retried)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class LlmCallRecorder:
    calls: list[LlmCall] = field(default_factory=list)

    @property
    def n_calls(self) -> int:
        return len(self.calls)

    def summary(self) -> dict:
        temps: dict[str, float] = {}
        for c in self.calls:
            temps.setdefault(c.stage, c.temperature)
        return {
            "model": self.calls[0].model if self.calls else None,
            "seed": self.calls[0].seed if self.calls else None,
            "reasoningEffort": self.calls[0].reasoning_effort if self.calls else None,
            "temperatures": temps,
            "calls": self.n_calls,
            "failedCalls": sum(1 for c in self.calls if not c.ok),
            "rateLimited": sum(1 for c in self.calls if c.http_status == 429),
            "retries": sum(1 for c in self.calls if c.attempt > 1),
            "callLog": [c.to_dict() for c in self.calls],
        }


_current: contextvars.ContextVar[tuple[LlmCallRecorder, ...]] = contextvars.ContextVar(
    "llm_call_recorders", default=()
)


@contextmanager
def record_llm_calls() -> Iterator[LlmCallRecorder]:
    """Collect every LLM call made inside the ``with`` block.

    Recorders nest: a call is logged in every active recorder, so an outer
    recorder (e.g. the evaluation runner) still counts the calls of a request
    that raised before returning its own summary.
    """
    recorder = LlmCallRecorder()
    token = _current.set(_current.get() + (recorder,))
    try:
        yield recorder
    finally:
        _current.reset(token)


def log_call(call: LlmCall) -> None:
    for recorder in _current.get():
        recorder.calls.append(call)
