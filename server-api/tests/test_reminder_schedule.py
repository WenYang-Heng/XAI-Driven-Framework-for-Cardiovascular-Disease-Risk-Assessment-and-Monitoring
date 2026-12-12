"""Reminder repeats follow the patient's local days, not UTC days."""

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.models import ReminderRequest, ReminderUpdateRequest
from app.services.storage import _format_local_time, _next_reminder_time, _reminder_email_body

# Monday 7 Dec 2026, 07:00 in Malaysia (UTC+8) is Sunday 6 Dec, 23:00 UTC.
MONDAY_7AM_MYT = "2026-12-06T23:00:00+00:00"


def reminder(**overrides):
    return {"reminder_time": MONDAY_7AM_MYT, "timezone": "Asia/Kuala_Lumpur", "repeat_interval": "once", **overrides}


def next_utc(**overrides) -> str | None:
    value = _next_reminder_time(reminder(**overrides))
    return datetime.fromisoformat(value).astimezone(UTC).strftime("%Y-%m-%dT%H:%M") if value else None


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"repeat_interval": "once"}, None),
        ({"repeat_interval": "daily"}, "2026-12-07T23:00"),  # Tue 07:00 MYT
        ({"repeat_interval": "weekly"}, "2026-12-13T23:00"),  # Mon 14 Dec 07:00 MYT
        ({"repeat_interval": "monday"}, "2026-12-13T23:00"),  # was Tue 8 Dec (UTC weekday bug)
        ({"repeat_interval": "wednesday"}, "2026-12-08T23:00"),  # Wed 9 Dec 07:00 MYT
        (
            {"repeat_interval": "custom", "custom_mode": "selected_days", "selected_days": ["monday", "wednesday", "friday"]},
            "2026-12-08T23:00",  # Wed 9 Dec 07:00 MYT, was Tue 8 Dec
        ),
        (
            {"repeat_interval": "custom", "custom_mode": "selected_days", "selected_days": ["monday"]},
            "2026-12-13T23:00",
        ),
        ({"repeat_interval": "custom", "custom_mode": "interval", "custom_interval": 30, "custom_unit": "minutes"}, "2026-12-06T23:30"),
        ({"repeat_interval": "custom", "custom_mode": "interval", "custom_interval": 8, "custom_unit": "hours"}, "2026-12-07T07:00"),
        ({"repeat_interval": "custom", "custom_mode": "interval", "custom_interval": 3, "custom_unit": "days"}, "2026-12-09T23:00"),
        ({"repeat_interval": "custom", "custom_mode": "interval", "custom_interval": 2, "custom_unit": "weeks"}, "2026-12-20T23:00"),
    ],
)
def test_next_time_follows_local_days(overrides, expected):
    assert next_utc(**overrides) == expected


def test_missing_timezone_uses_default_malaysia():
    assert next_utc(timezone=None, repeat_interval="monday") == "2026-12-13T23:00"


def test_selected_days_stored_as_json_text():
    assert next_utc(repeat_interval="custom", custom_mode="selected_days", selected_days='["monday", "friday"]') == "2026-12-10T23:00"


def test_daily_keeps_local_time_across_dst():
    # London clocks go back on Sun 25 Oct 2026: 08:00 BST (07:00 UTC) the day before, 08:00 GMT (08:00 UTC) after.
    value = _next_reminder_time(
        {"reminder_time": "2026-10-24T07:00:00+00:00", "timezone": "Europe/London", "repeat_interval": "daily"}
    )
    assert value == "2026-10-25T08:00:00+00:00"


def test_hour_interval_is_elapsed_time_across_dst():
    value = _next_reminder_time(
        {
            "reminder_time": "2026-10-25T00:30:00+00:00",
            "timezone": "Europe/London",
            "repeat_interval": "custom",
            "custom_mode": "interval",
            "custom_interval": 1,
            "custom_unit": "hours",
        }
    )
    assert value == "2026-10-25T01:30:00+00:00"


def test_next_time_accepts_database_datetime():
    value = _next_reminder_time(reminder(reminder_time=datetime(2026, 12, 6, 23, 0, tzinfo=UTC), repeat_interval="monday"))
    assert value == "2026-12-13T23:00:00+00:00"


def test_email_shows_local_time():
    assert _format_local_time(reminder()) == "Monday, 7 December 2026, 7:00 AM"
    body = _reminder_email_body({**reminder(), "title": "Morning walk"})
    assert "Scheduled time: Monday, 7 December 2026, 7:00 AM" in body
    assert "2026-12-06T23:00" not in body


def test_request_validates_timezone():
    future = "2099-01-01T00:00:00Z"
    assert ReminderRequest(user_id="u", title="Walk", reminder_time=future, timezone="Asia/Kuala_Lumpur").timezone == "Asia/Kuala_Lumpur"
    assert ReminderRequest(user_id="u", title="Walk", reminder_time=future).timezone is None
    with pytest.raises(ValidationError):
        ReminderRequest(user_id="u", title="Walk", reminder_time=future, timezone="Mars/Olympus")
    with pytest.raises(ValidationError):
        ReminderUpdateRequest(timezone="not a zone")


# --- Skipping occurrences that are already past when the processor runs -------------------------------------

AT = datetime.fromisoformat


def next_after_now(now: str, **overrides) -> str | None:
    value = _next_reminder_time(reminder(**overrides), now=AT(now))
    return datetime.fromisoformat(value).astimezone(UTC).strftime("%Y-%m-%dT%H:%M") if value else None


def test_fast_repeat_jumps_past_now_instead_of_falling_behind():
    # Every minute from 23:00, processed at 23:05: next is 23:06, not 23:01.
    every_minute = {"repeat_interval": "custom", "custom_mode": "interval", "custom_interval": 1, "custom_unit": "minutes"}
    assert next_after_now("2026-12-06T23:05:00+00:00", **every_minute) == "2026-12-06T23:06"
    # An occurrence exactly at `now` counts as already sent.
    every_5 = {**every_minute, "custom_interval": 5}
    assert next_after_now("2026-12-06T23:05:00+00:00", **every_5) == "2026-12-06T23:10"


def test_hour_interval_skips_missed_hours():
    every_8h = {"repeat_interval": "custom", "custom_mode": "interval", "custom_interval": 8, "custom_unit": "hours"}
    assert next_after_now("2026-12-07T20:00:00+00:00", **every_8h) == "2026-12-07T23:00"


def test_paused_daily_reminder_skips_to_next_local_day():
    # Last due Mon 07:00 MYT; processed Thu 10 Dec 07:30 MYT after a pause: next is Fri 11 Dec 07:00 MYT.
    assert next_after_now("2026-12-09T23:30:00+00:00", repeat_interval="daily") == "2026-12-10T23:00"


def test_paused_weekday_reminder_keeps_its_weekday():
    # Every Monday 07:00 MYT, processed Sun 20 Dec: next is Mon 21 Dec 07:00 MYT.
    assert next_after_now("2026-12-20T00:00:00+00:00", repeat_interval="monday") == "2026-12-20T23:00"
    days = {"repeat_interval": "custom", "custom_mode": "selected_days", "selected_days": ["monday", "friday"]}
    # Processed Sat 12 Dec MYT: Fri 11 Dec has passed, next is Mon 14 Dec 07:00 MYT.
    assert next_after_now("2026-12-12T04:00:00+00:00", **days) == "2026-12-13T23:00"


def test_on_time_run_is_unchanged():
    assert next_after_now("2026-12-06T23:02:00+00:00", repeat_interval="daily") == "2026-12-07T23:00"
    assert next_after_now("2026-12-06T23:02:00+00:00", repeat_interval="once") is None


def test_processor_moves_overdue_repeat_into_the_future(monkeypatch):
    import asyncio

    from app.services import storage

    overdue = {
        **reminder(reminder_time="2026-01-01T00:00:00+00:00"),
        "reminder_id": "r1",
        "user_id": "u1",
        "user_email": "patient@example.com",
        "title": "Walk",
        "repeat_interval": "custom",
        "custom_mode": "interval",
        "custom_interval": 1,
        "custom_unit": "minutes",
    }
    marked = {}

    async def fake_send(to, subject, body):
        return type("Result", (), {"provider": "test", "message_id": "m1"})()

    async def fake_log(*args, **kwargs):
        return None

    monkeypatch.setattr(storage, "due_email_reminders", lambda limit: [overdue])
    monkeypatch.setattr(storage, "send_reminder_email", fake_send)
    monkeypatch.setattr(storage, "log_activity", fake_log)
    monkeypatch.setattr(storage, "mark_reminder_notified", lambda rid, error=None, next_time=None: marked.update(next_time=next_time))

    before = datetime.now(UTC)
    result = asyncio.run(storage.process_due_reminder_emails())

    assert result["sent"] == 1
    next_time = datetime.fromisoformat(marked["next_time"])
    assert before < next_time <= datetime.now(UTC) + timedelta(minutes=1)
