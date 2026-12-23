"""One simple goal per action: {target, sessions_per_week, suggested_days}. There is no fixed schedule."""

import re
from typing import Any

WEEK_ORDER = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
# Order used to add days when sessions grow, keeping them spread across the week.
DAY_FILL_ORDER = ["monday", "wednesday", "friday", "tuesday", "thursday", "saturday", "sunday"]

_MINUTES = re.compile(r"(\d+)(?:\s*(?:-|–|to)\s*(\d+))?\s*-?\s*(?:min|mins|minute|minutes)\b(?!\s*(?:a|per|each|every)\s+week)", re.IGNORECASE)


def spread_days(count: int, preferred: list[str]) -> list[str]:
    """`count` weekdays, keeping the preferred ones first and spreading any extras; in week order."""
    if count <= 0:
        return []
    preferred = [day for day in WEEK_ORDER if day in set(preferred)]
    if len(preferred) >= count:
        step = len(preferred) / count
        chosen = [preferred[int(index * step)] for index in range(count)]
    else:
        chosen = preferred + [day for day in DAY_FILL_ORDER if day not in preferred][: count - len(preferred)]
    return [day for day in WEEK_ORDER if day in set(chosen)]


def session_minutes(text: str) -> int | None:
    """Longest per-session minutes mentioned in a target (weekly totals ignored)."""
    values = [int(value) for match in _MINUTES.finditer(str(text)) for value in match.groups() if value]
    return max(values) if values else None


def tidy_goal(target: str, sessions: int, days: list[str], session_cap: int = 7) -> dict[str, Any]:
    """Sessions within 1..cap; days unique, in week order and matching the session count (none for a one-off)."""
    count = max(1, min(int(sessions or 1), session_cap))
    days = [day for day in WEEK_ORDER if day in set(days or [])]
    if days and len(days) != count:
        days = spread_days(count, days)
    return {"target": str(target or "").strip(), "sessions_per_week": count, "suggested_days": days}


def saved_goal(extra: dict[str, Any]) -> dict[str, Any] | None:
    """An item's goal from its stored extras.

    Current plans store `goal`. Plans saved with weekly steps store `weeks` + `current_week`: their goal is the
    step they were on. Plans without either have no goal (the card shows the next step only).
    """
    goal = extra.get("goal")
    if isinstance(goal, dict) and goal.get("target"):
        return tidy_goal(goal["target"], int(goal.get("sessions_per_week") or 1), list(goal.get("suggested_days") or []))
    weeks = extra.get("weeks") or []
    if weeks:
        step = weeks[max(1, min(int(extra.get("current_week") or 1), len(weeks))) - 1]
        sessions = max(1, int(step.get("sessions_per_week") or 1) + int(extra.get("sessions_adjust") or 0))
        return tidy_goal(step.get("target") or step.get("step") or "", sessions, list(step.get("suggested_days") or []))
    return None
