"""Counts for the AI Assistant admin page (docs/ai-assistant-monitoring.md).

One row per chat message and per action plan request: what happened, never who asked or what was said. Counting must never
delay or break a reply, "call 999" above all, so rows are written in the background and a failed write is only logged.
"""

import sys
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from time import monotonic
from typing import Any, Literal

from app.services import openai_models, storage
from app.services.openai_models import AICall


Feature = Literal["chatbot", "action_plan"]
Outcome = Literal["ai_answer", "prepared", "off_topic", "blocked", "unavailable", "emergency", "limit_reached", "error"]

MAX_PER_MINUTE = 60  # the chatbot is open to anyone, and emergency messages have no usage limit

_events: deque[dict[str, Any]] = deque(maxlen=50_000)  # used when there is no database
_recorded: deque[float] = deque(maxlen=MAX_PER_MINUTE)
_writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ai-events")


def record(
    feature: Feature, outcome: Outcome, reason: str | None = None, model: str | None = None, call: AICall | None = None
) -> None:
    """`reason` is a fixed code, never an error message: those can quote what the patient wrote."""
    try:
        now = monotonic()
        if len(_recorded) == MAX_PER_MINUTE and _recorded[0] > now - 60:
            return
        _recorded.append(now)
        usage = call.usage if call else {}
        _save({
            "created_at": storage._now(),
            "feature": feature,
            "outcome": outcome,
            "reason": reason,
            "model": model,
            **{key: usage.get(key, 0) for key in ("input_tokens", "cached_input_tokens", "cache_write_tokens", "output_tokens")},
            "cost_usd": openai_models.cost_usd(model, usage) if model and usage else None,
            "latency_ms": call.latency_ms if call else None,
        })
    except Exception as error:
        _log_failure(error)


def _save(event: dict[str, Any]) -> None:
    if storage.database_enabled():
        _writer.submit(_write, event)
    else:
        _events.append(event)


def _write(event: dict[str, Any]) -> None:
    try:
        storage._insert_database("ai_events", event)
    except Exception as error:
        _log_failure(error)


def _log_failure(error: Exception) -> None:
    print(f"[ai-events] not counted: {type(error).__name__}", file=sys.stderr, flush=True)


def failure_reason(error: Exception) -> str:
    """Why an AI request failed, as a fixed code."""
    if isinstance(error, openai_models.IncompleteResponse):
        return "cut_off"
    if "OPENAI_API_KEY" in str(error):
        return "no_key"
    if "Timeout" in type(error).__name__:
        return "timeout"
    if type(error).__name__ == "APIConnectionError":
        return "no_connection"
    status = getattr(error, "status_code", None)
    if status == 429:
        return "openai_limit"  # too many requests, or no credit left
    if status and status < 500:
        return "rejected"
    return "openai_error" if status or str(error).startswith("OpenAI stream") else "other"


def clear() -> None:
    _events.clear()
    _recorded.clear()
