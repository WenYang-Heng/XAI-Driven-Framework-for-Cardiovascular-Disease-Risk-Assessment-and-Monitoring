"""Limits the requests that can spend OpenAI credit, because the chatbot is open to anyone with the link.

One chat message, new plan or swap is one use. Uses are kept in memory: the API runs as a single process, and a restart
starts the count again. Without an OpenAI key nothing costs money, so nothing is limited.
"""

import math
import os
from collections import deque
from time import monotonic
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from app.services import ai_events


PERSON_SECONDS = 10 * 60
DAY_SECONDS = 24 * 60 * 60
PER_PERSON = 30  # in 10 minutes (AI_LIMIT_PER_PERSON)
PER_DAY = 500  # everyone together (AI_LIMIT_PER_DAY)

_uses: deque[tuple[float, str]] = deque()  # (time, person), oldest first


def visitor_address(request: Request) -> str:
    """The IP address for someone who is not signed in. Caddy adds the last one; any before it came from the visitor."""
    forwarded = request.headers.get("x-forwarded-for", "").rsplit(",", 1)[-1].strip()
    return forwarded or (request.client.host if request.client else "unknown")


VisitorAddress = Annotated[str, Depends(visitor_address)]


def count_use(person: str, feature: ai_events.Feature) -> None:
    """Record one use, or answer 429 if this person or the whole site has reached a limit. No `await` in here, so two
    requests can never take the same last use."""
    if not os.getenv("OPENAI_API_KEY"):
        return
    now = monotonic()
    while _uses and _uses[0][0] <= now - DAY_SECONDS:
        _uses.popleft()
    recent = [time for time, who in _uses if who == person and time > now - PERSON_SECONDS]
    per_person, per_day = _limit("AI_LIMIT_PER_PERSON", PER_PERSON), _limit("AI_LIMIT_PER_DAY", PER_DAY)
    if per_person and len(recent) >= per_person:
        _refuse(feature, "You've reached the limit for now.", recent[-per_person] + PERSON_SECONDS - now)
    if per_day and len(_uses) >= per_day:
        _refuse(feature, "The AI assistant has reached its daily limit.", _uses[-per_day][0] + DAY_SECONDS - now)
    _uses.append((now, person))


def _limit(name: str, default: int) -> int:
    """0 turns a limit off. A missing or mistyped value keeps the default, so a typo never removes the limit."""
    value = os.getenv(name, "").strip()
    return int(value) if value.isdecimal() else default


def _refuse(feature: ai_events.Feature, reason: str, seconds: float) -> None:
    ai_events.record(feature, "limit_reached")
    minutes = math.ceil(seconds / 60)
    amount, unit = (minutes, "minute") if minutes < 60 else (math.ceil(minutes / 60), "hour")
    raise HTTPException(
        429,
        f"{reason} Please try again in {amount} {unit}{'' if amount == 1 else 's'}.",
        headers={"Retry-After": str(math.ceil(seconds))},
    )
