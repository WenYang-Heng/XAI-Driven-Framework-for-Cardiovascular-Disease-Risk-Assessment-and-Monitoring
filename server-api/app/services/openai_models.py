"""Which OpenAI model the app uses and which request settings that model accepts.

Shared by the action-plan writers, the chatbot and the evaluation, so a model change happens in one place. Each
feature keeps its own prompt, schema, token limit and fallback.

gpt-4.1-mini shuts down on 2027-01-14 (https://developers.openai.com/api/docs/deprecations); OpenAI's replacement is
gpt-6-luna. Luna reasons at "medium" unless told otherwise. Our tasks are short and already checked by rules, so
the default here is "none": no hidden reasoning tokens to wait for, pay for, or run out of output limit on.
"""

import sys
import time
from dataclasses import dataclass, field
from typing import Any

DEFAULT_MODEL = "gpt-6-luna"

# USD per 1M tokens, OpenAI list prices (checked 2026-12-27). Input is billed at one of three rates: ordinary, read from or
# written to the prompt cache. Hidden reasoning tokens are part of the output tokens.
PRICES_USD_PER_MILLION = {
    DEFAULT_MODEL: {"input": 0.10, "cached_input": 0.01, "cache_write": 0.125, "output": 0.50},
}
USD_TO_MYR = 4.19  # the latest rate found on 2026-12-22 (dated 2026-12-17)

LUNA_EFFORTS = ("none", "low", "medium", "high", "xhigh", "max")
# (model name prefix, efforts it accepts, our default). The first match wins; any other model takes no effort.
_REASONING_MODELS: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("gpt-6-luna", LUNA_EFFORTS, "none"),
    ("gpt-6", ("low", "medium", "high"), "low"),  # not every GPT-6 model accepts "none"
    ("gpt-5", ("minimal", "low", "medium", "high"), "minimal"),
    ("o1", ("low", "medium", "high"), "low"),
    ("o3", ("low", "medium", "high"), "low"),
    ("o4", ("low", "medium", "high"), "low"),
)


def _family(model: str) -> tuple[tuple[str, ...], str] | None:
    name = model.strip().lower()
    if name.startswith("gpt-5-chat"):
        return None
    return next(((efforts, default) for prefix, efforts, default in _REASONING_MODELS if name.startswith(prefix)), None)


def is_reasoning_model(model: str) -> bool:
    return _family(model) is not None


def supported_efforts(model: str) -> tuple[str, ...]:
    family = _family(model)
    return family[0] if family else ()


def reasoning_effort(model: str, requested: str | None = None) -> str | None:
    """The effort to send, or None for a model without one. A value this model rejects (such as "minimal", left in
    .env from an older model) would fail every request, so the default is used and a line is logged."""
    family = _family(model)
    if family is None:
        return None
    efforts, default = family
    effort = (requested or "").strip().lower()
    if effort and effort not in efforts:
        print(f"[openai] reasoning effort {effort!r} is not supported by {model}; using {default!r}", file=sys.stderr, flush=True)
    return effort if effort in efforts else default


def request_settings(model: str, effort: str | None = None, temperature: float | None = None) -> dict[str, Any]:
    """The sampling part of a Responses API request. Reasoning models never get a temperature: OpenAI requires it to
    be removed at any effort but "none", and does not document it as accepted there."""
    chosen = reasoning_effort(model, effort)
    if chosen is not None:
        return {"reasoning": {"effort": chosen}}
    return {} if temperature is None else {"temperature": temperature}


def usage_counts(usage: Any) -> dict[str, int]:
    """Token counts from a Responses API usage object. input_tokens is the total: cached and cache-write tokens are
    parts of it with their own price. reasoning_tokens is part of output_tokens."""
    details = getattr(usage, "input_tokens_details", None)
    output_details = getattr(usage, "output_tokens_details", None)
    return {
        "input_tokens": int(getattr(usage, "input_tokens", 0) or 0),
        "cached_input_tokens": int(getattr(details, "cached_tokens", 0) or 0),
        "cache_write_tokens": int(getattr(details, "cache_write_tokens", 0) or 0),
        "output_tokens": int(getattr(usage, "output_tokens", 0) or 0),
        "reasoning_tokens": int(getattr(output_details, "reasoning_tokens", 0) or 0),
    }


def cost_usd(model: str, usage: dict[str, int]) -> float | None:
    """What one request cost, or None for a model without a known price. input_tokens is the total: a cached or
    cache-write token is billed at its own rate instead of the ordinary one."""
    price = PRICES_USD_PER_MILLION.get(model)
    if price is None:
        return None
    cached, written = usage.get("cached_input_tokens", 0), usage.get("cache_write_tokens", 0)
    ordinary = max(0, usage.get("input_tokens", 0) - cached - written)
    return (
        ordinary * price["input"] + cached * price["cached_input"] + written * price["cache_write"]
        + usage.get("output_tokens", 0) * price["output"]
    ) / 1_000_000


@dataclass
class AICall:
    """What one AI request used, for the admin counts. Stays empty when OpenAI sent no complete answer."""

    usage: dict[str, int] = field(default_factory=dict)
    latency_ms: int | None = None

    def finish(self, response: Any, started_at: float) -> None:
        self.usage = usage_counts(getattr(response, "usage", None))
        self.latency_ms = int((time.perf_counter() - started_at) * 1000)


class IncompleteResponse(RuntimeError):
    """The model stopped early (usually the output limit), so structured output can't be trusted."""


def incomplete_reason(response: Any) -> str | None:
    """Why a response is incomplete, or None when it finished."""
    if getattr(response, "status", None) != "incomplete":
        return None
    return str(getattr(getattr(response, "incomplete_details", None), "reason", None) or "unknown")
