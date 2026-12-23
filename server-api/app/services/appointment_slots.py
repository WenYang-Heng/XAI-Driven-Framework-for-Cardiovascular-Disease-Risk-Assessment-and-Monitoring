"""Pure appointment availability maths: no database access.

Port of frontend/src/lib/appointments/slots.ts. The server re-runs it when a patient books, because the slot list the
browser showed can be stale. Keep both files in step: same rules, same boundaries.

- Weekly rules and exceptions are wall-clock times in the doctor's IANA timezone; every instant here is UTC.
- Weekdays use 0 = Sunday ... 6 = Saturday (JavaScript Date#getDay), as stored in availability_rules.day_of_week.
- A full-day 'unavailable' exception (no times) drops the weekly hours for that date but keeps that date's 'extra'
  hours; a timed 'unavailable' exception removes its range; 'extra' adds a range.
- Working ranges are cut into slot_minutes slots separated by buffer_minutes. A slot is hidden when it overlaps a
  scheduled appointment widened by the buffer on both sides, starts before now + min_notice_minutes, starts after
  now + booking_window_days, or starts outside [range_from, range_to).
- Wall-clock times that do not exist or happen twice on a daylight-saving change use the offset in force before the
  change (zoneinfo fold=0).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

ExceptionKind = Literal["unavailable", "extra"]
Range = tuple[datetime, datetime]

DAY = timedelta(days=1)


@dataclass(frozen=True)
class AvailabilityRule:
    day_of_week: int
    start_time: time
    end_time: time


@dataclass(frozen=True)
class AvailabilityException:
    exception_date: date
    kind: ExceptionKind
    start_time: time | None = None
    end_time: time | None = None


@dataclass(frozen=True)
class Booking:
    start_time: datetime
    end_time: datetime
    status: str = "scheduled"


@dataclass(frozen=True)
class SlotSettings:
    slot_minutes: int
    buffer_minutes: int
    min_notice_minutes: int
    booking_window_days: int


@dataclass(frozen=True)
class Slot:
    starts_at: datetime
    ends_at: datetime


@dataclass(frozen=True)
class AvailabilityDay:
    """Calendar date in the timezone the slots were grouped by, and its slots in time order."""

    date: date
    slots: tuple[Slot, ...]


# ---------- Input helpers ----------


def as_utc(value: datetime | str) -> datetime:
    """An aware datetime in UTC. Accepts ISO strings ('Z' allowed); naive values are refused, not guessed."""
    moment = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError(f"Datetime must include a timezone: {value!r}")
    return moment.astimezone(UTC)


def as_time(value: time | str) -> time:
    return time.fromisoformat(value) if isinstance(value, str) else value


def as_date(value: date | str) -> date:
    if isinstance(value, datetime):
        raise TypeError("Expected a calendar date, not a datetime.")
    return date.fromisoformat(value) if isinstance(value, str) else value


def js_weekday(day: date) -> int:
    """0 = Sunday ... 6 = Saturday."""
    return day.isoweekday() % 7


def _to_instant(day: date, clock: time, zone: ZoneInfo) -> datetime:
    return datetime.combine(day, clock, tzinfo=zone).astimezone(UTC)


def dates_between(first: date, last: date) -> list[date]:
    """Every date from first to last, both included."""
    return [first + timedelta(days=offset) for offset in range((last - first).days + 1)]


# ---------- Range maths ----------


def _merge_ranges(ranges: Iterable[Range]) -> list[Range]:
    merged: list[Range] = []
    for start, end in sorted((item for item in ranges if item[1] > item[0]), key=lambda item: item[0]):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _subtract_range(ranges: list[Range], cut: Range) -> list[Range]:
    result: list[Range] = []
    for start, end in ranges:
        if cut[1] <= start or cut[0] >= end:
            result.append((start, end))
            continue
        result.extend(part for part in ((start, cut[0]), (cut[1], end)) if part[1] > part[0])
    return result


def get_working_ranges(
    day: date | str,
    rules: Sequence[AvailabilityRule],
    exceptions: Sequence[AvailabilityException],
    time_zone: str,
) -> list[Range]:
    """Working ranges (UTC instants) for one calendar date in the doctor's timezone, after exceptions."""
    day = as_date(day)
    zone = ZoneInfo(time_zone)
    day_exceptions = [item for item in exceptions if as_date(item.exception_date) == day]

    def timed(start: time | str | None, end: time | str | None) -> Range | None:
        if start is None or end is None:
            return None
        return _to_instant(day, as_time(start), zone), _to_instant(day, as_time(end), zone)

    extra = [r for item in day_exceptions if item.kind == "extra" and (r := timed(item.start_time, item.end_time))]

    if any(item.kind == "unavailable" and item.start_time is None for item in day_exceptions):
        return _merge_ranges(extra)

    weekday = js_weekday(day)
    weekly = [r for rule in rules if rule.day_of_week == weekday and (r := timed(rule.start_time, rule.end_time))]
    open_ranges = _merge_ranges([*weekly, *extra])

    for item in day_exceptions:
        if item.kind == "unavailable" and (cut := timed(item.start_time, item.end_time)):
            open_ranges = _subtract_range(open_ranges, cut)
    return open_ranges


# ---------- Slots ----------


def generate_slots(
    *,
    rules: Sequence[AvailabilityRule],
    exceptions: Sequence[AvailabilityException],
    appointments: Sequence[Booking],
    settings: SlotSettings,
    time_zone: str,
    range_from: datetime | str,
    range_to: datetime | str,
    now: datetime | str,
    display_time_zone: str | None = None,
) -> list[AvailabilityDay]:
    """Open slots starting in [range_from, range_to), grouped by date in display_time_zone (default: time_zone)."""
    start_of_range = as_utc(range_from)
    end_of_range = as_utc(range_to)
    current = as_utc(now)
    earliest = current + timedelta(minutes=settings.min_notice_minutes)
    latest = current + timedelta(days=settings.booking_window_days)
    slot_length = timedelta(minutes=settings.slot_minutes)
    buffer = timedelta(minutes=settings.buffer_minutes)
    if slot_length <= timedelta(0) or end_of_range <= start_of_range:
        return []

    busy = [
        (as_utc(item.start_time) - buffer, as_utc(item.end_time) + buffer)
        for item in appointments
        if item.status == "scheduled"
    ]

    zone = ZoneInfo(time_zone)
    display_zone = ZoneInfo(display_time_zone or time_zone)
    # One extra day each side so slots near midnight in another display timezone are not lost.
    days = dates_between((start_of_range - DAY).astimezone(zone).date(), (end_of_range + DAY).astimezone(zone).date())

    starts: set[datetime] = set()
    for day in days:
        for range_start, range_end in get_working_ranges(day, rules, exceptions, time_zone):
            start = range_start
            while start + slot_length <= range_end:
                end = start + slot_length
                clashes = any(start < busy_end and busy_start < end for busy_start, busy_end in busy)
                in_window = earliest <= start <= latest and start_of_range <= start < end_of_range
                if in_window and not clashes:
                    starts.add(start)
                start += slot_length + buffer

    grouped: dict[date, list[Slot]] = {}
    for start in sorted(starts):
        grouped.setdefault(start.astimezone(display_zone).date(), []).append(Slot(start, start + slot_length))
    return [AvailabilityDay(day, tuple(slots)) for day, slots in grouped.items()]


def is_within_working_hours(
    starts_at: datetime | str,
    ends_at: datetime | str,
    rules: Sequence[AvailabilityRule],
    exceptions: Sequence[AvailabilityException],
    time_zone: str,
) -> bool:
    """True when the whole booking sits inside one of the doctor's working ranges for its start date."""
    start = as_utc(starts_at)
    end = as_utc(ends_at)
    day = start.astimezone(ZoneInfo(time_zone)).date()
    return any(
        range_start <= start and end <= range_end
        for range_start, range_end in get_working_ranges(day, rules, exceptions, time_zone)
    )
