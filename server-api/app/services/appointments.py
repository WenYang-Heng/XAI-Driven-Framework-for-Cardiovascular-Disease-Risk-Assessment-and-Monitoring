"""Doctor-patient appointments: doctor setup, open slots, booking, rescheduling, cancelling and clinic updates.

Mirrors clinical.py: Postgres when DATABASE_URL (or DB_*) is set, in-memory dicts and lists otherwise. Each public
function runs as one unit of work (`_unit`): a single database transaction, or in memory a lock plus a snapshot that
is restored if anything fails. So an appointment and its reminders are saved, moved or removed together.

Callers pass the signed-in account id from services/auth.py; nothing here takes a user id from a request body.
Tables come from supabase/migrations/017_appointments.sql; responses use the field names of
frontend/src/lib/appointments/types.ts. Appointment reminders are ordinary rows in public.reminders linked by
linked_item = "appointment:<id>".
"""

import copy
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import psycopg2.errors

from app.services import appointment_slots as engine
from app.services import storage
from app.services.database import database_enabled, visit_transaction

ErrorCode = Literal["SLOT_TAKEN", "CANCEL_TOO_LATE", "NOT_FOUND", "NOT_ALLOWED", "INVALID_INPUT"]


class AppointmentError(Exception):
    """A rule the request broke; `code` matches frontend/src/lib/appointments/errors.ts."""

    def __init__(self, code: ErrorCode, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


SLOT_TAKEN_MESSAGE = "That time was just taken — here are the latest times."

DEFAULT_TIMEZONE = "Asia/Kuala_Lumpur"
# Same values as the column defaults in migration 017 (used in memory mode).
DEFAULT_SETTINGS = {
    "slot_minutes": 30,
    "buffer_minutes": 0,
    "min_notice_minutes": 120,
    "booking_window_days": 60,
    "cancel_cutoff_hours": 24,
}
# Weekly hours given to a clinician the first time they are used as a doctor: Mon-Fri 09:00-12:00 and
# 14:00-17:00, Saturday 09:00-12:00 (0 = Sunday).
DEFAULT_HOURS = [
    *((weekday, "09:00", "12:00") for weekday in range(1, 6)),
    *((weekday, "14:00", "17:00") for weekday in range(1, 6)),
    (6, "09:00", "12:00"),
]

REMINDER_OFFSETS: dict[str, tuple[timedelta, str]] = {
    "day": (timedelta(days=1), "1 day before"),
    "hour": (timedelta(hours=1), "1 hour before"),
}
# Reminders need this much lead time so none is created in the past (same as the frontend).
MIN_REMINDER_LEAD = timedelta(minutes=2)
LINK_PREFIX = "appointment:"
# Longest range a patient's slot query may ask for (the booking page loads two months at a time).
MAX_RANGE = timedelta(days=120)
# The doctor's schedule always loads today as well (for "Up next"), so browsing months ahead widens the range.
MAX_SCHEDULE_RANGE = timedelta(days=400)


def _now() -> datetime:
    return datetime.now(UTC)


# =========================
# UNIT OF WORK
# =========================
_doctors: dict[str, dict[str, Any]] = {}
_settings: dict[str, dict[str, Any]] = {}
_rules: list[dict[str, Any]] = []
_exceptions: list[dict[str, Any]] = []
_assignments: dict[str, dict[str, Any]] = {}
_appointments: list[dict[str, Any]] = []
_memory_lock = threading.RLock()


def _memory_stores() -> list[Any]:
    return [_doctors, _settings, _rules, _exceptions, _assignments, _appointments, storage._reminders]


def reset_memory() -> None:
    for store in _memory_stores()[:-1]:
        store.clear()


@contextmanager
def _unit() -> Iterator[None]:
    if database_enabled():
        # One connection for every query inside; committed at the end, rolled back on any error.
        with visit_transaction():
            try:
                yield
            except psycopg2.errors.ExclusionViolation as error:
                # appointments_no_overlap: another booking for this doctor got there first.
                raise AppointmentError("SLOT_TAKEN", SLOT_TAKEN_MESSAGE) from error
        return

    with _memory_lock:
        saved = copy.deepcopy(_memory_stores())
        try:
            yield
        except BaseException:
            for store, before in zip(_memory_stores(), saved):
                store.clear()
                if isinstance(store, dict):
                    store.update(before)
                else:
                    store.extend(before)
            raise


def _q(sql: str, **params: Any) -> list[dict[str, Any]]:
    return storage._query_database(sql, params)


# =========================
# VALUE HELPERS
# =========================
def iso(value: datetime | str) -> str:
    """UTC instant in the same format as JavaScript's Date#toISOString."""
    moment = engine.as_utc(value)
    return f"{moment:%Y-%m-%dT%H:%M:%S}.{moment.microsecond // 1000:03d}Z"


def _clock(value: time | str | None) -> str | None:
    if value is None:
        return None
    return value.strftime("%H:%M") if isinstance(value, time) else value[:5]


def _day(value: date | str) -> str:
    return value.isoformat() if isinstance(value, date) else value


def _zone(name: str | None, fallback: str | None = None) -> str | None:
    value = name or fallback
    if value is None:
        return None
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise AppointmentError("INVALID_INPUT", "Use an IANA timezone name such as Asia/Kuala_Lumpur.") from error
    return value


def _check_range(start: datetime, end: datetime, limit: timedelta = MAX_RANGE) -> tuple[datetime, datetime]:
    start, end = engine.as_utc(start), engine.as_utc(end)
    if end <= start:
        raise AppointmentError("INVALID_INPUT", "The end of the range must be after its start.")
    if end - start > limit:
        raise AppointmentError("INVALID_INPUT", f"Ask for at most {limit.days} days at a time.")
    return start, end


def _clean(text: str | None) -> str | None:
    return (text or "").strip() or None


def _link(appointment_id: str) -> str:
    return f"{LINK_PREFIX}{appointment_id}"


# =========================
# DOCTORS
# =========================
def _profile(user_id: str) -> dict[str, Any] | None:
    return next((profile for profile in storage._profiles if profile.get("user_id") == user_id), None)


def _doctor(doctor_id: str) -> dict[str, Any] | None:
    """Doctor profile, booking rules and display name, or None when the doctor is not set up."""
    if database_enabled():
        rows = _q(
            """
            select dp.user_id, dp.specialty, dp.clinic, dp.address, dp.timezone, dp.accepting_new_patients,
                   s.slot_minutes, s.buffer_minutes, s.min_notice_minutes, s.booking_window_days,
                   s.cancel_cutoff_hours, up.full_name
            from public.doctor_profiles dp
            join public.doctor_schedule_settings s on s.doctor_id = dp.user_id
            left join public.user_profiles up on up.user_id = dp.user_id
            where dp.user_id = %(doctor_id)s
            """,
            doctor_id=doctor_id,
        )
        return rows[0] if rows else None
    profile, settings = _doctors.get(doctor_id), _settings.get(doctor_id)
    if not profile or not settings:
        return None
    return {**profile, **settings, "full_name": (_profile(doctor_id) or {}).get("full_name")}


def _ensure_doctor(doctor_id: str) -> dict[str, Any]:
    """Doctor profile and booking rules for a clinician, created with defaults (and default hours) the first time."""
    if database_enabled():
        created = _q(
            """
            insert into public.doctor_profiles (user_id) values (%(doctor_id)s)
            on conflict (user_id) do nothing
            returning user_id
            """,
            doctor_id=doctor_id,
        )
        _q(
            """
            insert into public.doctor_schedule_settings (doctor_id) values (%(doctor_id)s)
            on conflict (doctor_id) do nothing
            returning doctor_id
            """,
            doctor_id=doctor_id,
        )
        if created:
            _q(
                """
                insert into public.availability_rules (doctor_id, day_of_week, start_time, end_time)
                select %(doctor_id)s, day, start_at::time, end_at::time
                from unnest(%(days)s::smallint[], %(starts)s::text[], %(ends)s::text[]) as hours(day, start_at, end_at)
                returning id
                """,
                doctor_id=doctor_id,
                days=storage.PgArray(day for day, _, _ in DEFAULT_HOURS),
                starts=storage.PgArray(start for _, start, _ in DEFAULT_HOURS),
                ends=storage.PgArray(end for _, _, end in DEFAULT_HOURS),
            )
    else:
        if doctor_id not in _doctors:
            moment = _now()
            _doctors[doctor_id] = {
                "user_id": doctor_id,
                "specialty": "",
                "clinic": "",
                "address": "",
                "timezone": DEFAULT_TIMEZONE,
                "accepting_new_patients": True,
                "created_at": moment,
                "updated_at": moment,
            }
            _rules.extend(
                {"id": str(uuid4()), "doctor_id": doctor_id, "day_of_week": day, "start_time": start, "end_time": end}
                for day, start, end in DEFAULT_HOURS
            )
        _settings.setdefault(doctor_id, {"doctor_id": doctor_id, **DEFAULT_SETTINGS})
    doctor = _doctor(doctor_id)
    assert doctor is not None
    return doctor


def _clinician_directory() -> str:
    """Accounts whose current Auth role is clinician. A restricted server can use a private directory of clinician IDs
    and creation times. It needs no access to passwords, emails or any other Auth columns."""
    if os.getenv("CARDIOXAI_CLINICIAN_DIRECTORY") == "limited":
        return "select id, created_at from cardioxai_backend.clinician_directory"
    return "select id, created_at from auth.users where raw_app_meta_data ->> 'role' = 'DOMAIN_EXPERT'"


def _accepting_doctor_ids(patient_id: str) -> list[str]:
    """Clinicians a new patient can choose: everyone who hasn't turned new patients off, including clinicians who
    haven't opened their Schedule yet (they get the default profile and hours when first listed)."""
    if database_enabled():
        rows = _q(
            f"""
            select u.id as user_id from ({_clinician_directory()}) u
            left join public.doctor_profiles dp on dp.user_id = u.id
            where coalesce(dp.accepting_new_patients, true) and u.id <> %(patient_id)s
            order by u.id
            """,
            patient_id=patient_id,
        )
        return [str(row["user_id"]) for row in rows]
    clinicians = {profile["user_id"] for profile in storage._profiles if profile.get("role") == "DOMAIN_EXPERT"}
    return sorted(
        user_id for user_id in clinicians | set(_doctors)
        if user_id != patient_id and (user_id not in _doctors or _doctors[user_id]["accepting_new_patients"])
    )


def _assigned_doctor(patient_id: str) -> str | None:
    if database_enabled():
        rows = _q(
            "select doctor_id from public.doctor_patient_assignments where patient_id = %(patient_id)s",
            patient_id=patient_id,
        )
        return rows[0]["doctor_id"] if rows else None
    assignment = _assignments.get(patient_id)
    return assignment["doctor_id"] if assignment else None


def _assign(patient_id: str, doctor_id: str) -> str:
    """Saves the assignment if the patient has none yet; returns the doctor that is assigned afterwards."""
    if database_enabled():
        _q(
            """
            insert into public.doctor_patient_assignments (patient_id, doctor_id)
            values (%(patient_id)s, %(doctor_id)s)
            on conflict (patient_id) do nothing
            returning patient_id
            """,
            patient_id=patient_id,
            doctor_id=doctor_id,
        )
    else:
        _assignments.setdefault(
            patient_id, {"patient_id": patient_id, "doctor_id": doctor_id, "assigned_at": _now()}
        )
    assigned = _assigned_doctor(patient_id)
    assert assigned is not None
    return assigned


def _doctor_for_patient(patient_id: str, chosen_id: str | None) -> dict[str, Any]:
    """The patient's doctor, or the one they chose if they have none yet (not saved here: see `_assign_chosen`)."""
    assigned_id = _assigned_doctor(patient_id)
    if assigned_id is not None:
        if chosen_id not in (None, str(assigned_id)):
            raise AppointmentError("NOT_ALLOWED", "You already have a doctor, so you can't choose a different one here.")
        # An assignment always points at a doctor profile; its settings are created with it.
        return _doctor(assigned_id) or _ensure_doctor(assigned_id)
    if chosen_id is None:
        raise AppointmentError("INVALID_INPUT", "Choose a clinician first.")
    if chosen_id not in _accepting_doctor_ids(patient_id):
        raise AppointmentError("NOT_ALLOWED", "This clinician isn't taking new patients. Please choose another.")
    return _doctor(chosen_id) or _ensure_doctor(chosen_id)


def _assign_chosen(patient_id: str, chosen_id: str | None) -> dict[str, Any]:
    """The patient's doctor, saving their choice if they had none. The choice is permanent."""
    doctor = _doctor_for_patient(patient_id, chosen_id)
    if _assign(patient_id, str(doctor["user_id"])) != str(doctor["user_id"]):
        # Two first bookings at once with different clinicians: the first one saved wins.
        raise AppointmentError("NOT_ALLOWED", "You already have a doctor, so you can't choose a different one here.")
    return doctor


def _lock_doctor(doctor_id: str) -> None:
    """Serialises bookings for one doctor so the slot check and the insert cannot interleave."""
    if database_enabled():
        _q(
            "select doctor_id from public.doctor_schedule_settings where doctor_id = %(doctor_id)s for update",
            doctor_id=doctor_id,
        )


# =========================
# AVAILABILITY DATA
# =========================
def _rules_for(doctor_id: str) -> list[dict[str, Any]]:
    if database_enabled():
        rows = _q(
            """
            select id, doctor_id, day_of_week, start_time, end_time from public.availability_rules
            where doctor_id = %(doctor_id)s
            """,
            doctor_id=doctor_id,
        )
    else:
        rows = [rule for rule in _rules if rule["doctor_id"] == doctor_id]
    rules = [
        {**row, "start_time": _clock(row["start_time"]), "end_time": _clock(row["end_time"])} for row in rows
    ]
    return sorted(rules, key=lambda rule: (rule["day_of_week"], rule["start_time"], rule["end_time"]))


def _exceptions_for(doctor_id: str, first: date | None = None, last: date | None = None) -> list[dict[str, Any]]:
    if database_enabled():
        rows = _q(
            """
            select id, doctor_id, exception_date, kind, start_time, end_time, reason
            from public.availability_exceptions
            where doctor_id = %(doctor_id)s
              and (%(first)s::date is null or exception_date >= %(first)s::date)
              and (%(last)s::date is null or exception_date <= %(last)s::date)
            """,
            doctor_id=doctor_id,
            first=first,
            last=last,
        )
    else:
        rows = [
            item for item in _exceptions
            if item["doctor_id"] == doctor_id
            and (first is None or item["exception_date"] >= first.isoformat())
            and (last is None or item["exception_date"] <= last.isoformat())
        ]
    items = [
        {
            **row,
            "exception_date": _day(row["exception_date"]),
            "start_time": _clock(row["start_time"]),
            "end_time": _clock(row["end_time"]),
        }
        for row in rows
    ]
    return sorted(items, key=lambda item: f"{item['exception_date']}{item['start_time'] or ''}")


def _engine_rules(rules: list[dict[str, Any]]) -> list[engine.AvailabilityRule]:
    return [engine.AvailabilityRule(rule["day_of_week"], rule["start_time"], rule["end_time"]) for rule in rules]


def _engine_exceptions(items: list[dict[str, Any]]) -> list[engine.AvailabilityException]:
    return [
        engine.AvailabilityException(item["exception_date"], item["kind"], item["start_time"], item["end_time"])
        for item in items
    ]


def _slot_settings(doctor: dict[str, Any]) -> engine.SlotSettings:
    return engine.SlotSettings(
        slot_minutes=doctor["slot_minutes"],
        buffer_minutes=doctor["buffer_minutes"],
        min_notice_minutes=doctor["min_notice_minutes"],
        booking_window_days=doctor["booking_window_days"],
    )


def _open_days(
    doctor: dict[str, Any],
    start: datetime,
    end: datetime,
    display_time_zone: str | None = None,
    ignore_id: str | None = None,
) -> list[engine.AvailabilityDay]:
    doctor_id = doctor["user_id"]
    margin = timedelta(days=2)  # exception dates are doctor-local; a UTC date can be a day off either way
    busy = _appointments_between(doctor_id, start - timedelta(days=1), end + timedelta(days=1), scheduled_only=True)
    return engine.generate_slots(
        rules=_engine_rules(_rules_for(doctor_id)),
        exceptions=_engine_exceptions(_exceptions_for(doctor_id, (start - margin).date(), (end + margin).date())),
        appointments=[
            engine.Booking(item["start_time"], item["end_time"], item["status"])
            for item in busy
            if item["id"] != ignore_id
        ],
        settings=_slot_settings(doctor),
        time_zone=doctor["timezone"],
        range_from=start,
        range_to=end,
        now=_now(),
        display_time_zone=display_time_zone,
    )


def _assert_slot_open(doctor: dict[str, Any], starts_at: datetime, ignore_id: str | None = None) -> engine.Slot:
    """Re-runs slot generation for the requested start: the list the patient saw may be stale."""
    start = engine.as_utc(starts_at)
    for day in _open_days(doctor, start, start + timedelta(minutes=1), ignore_id=ignore_id):
        for slot in day.slots:
            if slot.starts_at == start:
                return slot
    raise AppointmentError("SLOT_TAKEN", SLOT_TAKEN_MESSAGE)


# =========================
# APPOINTMENT DATA
# =========================
def _appointment_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        **row,
        "start_time": engine.as_utc(row["start_time"]),
        "end_time": engine.as_utc(row["end_time"]),
        "created_at": engine.as_utc(row["created_at"]),
        "updated_at": engine.as_utc(row["updated_at"]),
    }


def _appointments_between(
    doctor_id: str, start: datetime, end: datetime, *, scheduled_only: bool = False
) -> list[dict[str, Any]]:
    """The doctor's appointments overlapping [start, end), in start order."""
    if database_enabled():
        rows = _q(
            """
            select * from public.appointments
            where doctor_id = %(doctor_id)s and start_time < %(end)s and end_time > %(start)s
              and (not %(scheduled_only)s or status = 'scheduled')
            order by start_time, id
            """,
            doctor_id=doctor_id,
            start=start,
            end=end,
            scheduled_only=scheduled_only,
        )
    else:
        rows = [
            item for item in _appointments
            if item["doctor_id"] == doctor_id
            and item["start_time"] < end
            and item["end_time"] > start
            and (not scheduled_only or item["status"] == "scheduled")
        ]
    return sorted((_appointment_row(row) for row in rows), key=lambda item: (item["start_time"], item["id"]))


def _find_appointment(
    appointment_id: str, *, patient_id: str | None = None, doctor_id: str | None = None, lock: bool = False
) -> dict[str, Any]:
    """The appointment if it belongs to the given patient or doctor. Someone else's is reported as not found."""
    if database_enabled():
        rows = _q(
            f"""
            select * from public.appointments
            where id = %(appointment_id)s
              and (%(patient_id)s::uuid is null or patient_id = %(patient_id)s::uuid)
              and (%(doctor_id)s::uuid is null or doctor_id = %(doctor_id)s::uuid)
            {"for update" if lock else ""}
            """,
            appointment_id=appointment_id,
            patient_id=patient_id,
            doctor_id=doctor_id,
        )
    else:
        rows = [
            item for item in _appointments
            if item["id"] == appointment_id
            and (patient_id is None or item["patient_id"] == patient_id)
            and (doctor_id is None or item["doctor_id"] == doctor_id)
        ]
    if not rows:
        raise AppointmentError("NOT_FOUND", "We couldn't find that appointment.")
    return _appointment_row(rows[0])


def _insert_appointment(values: dict[str, Any]) -> dict[str, Any]:
    if database_enabled():
        rows = _q(
            """
            insert into public.appointments
              (doctor_id, patient_id, start_time, end_time, status, reason, patient_notes, rescheduled_from)
            values
              (%(doctor_id)s, %(patient_id)s, %(start_time)s, %(end_time)s, 'scheduled', %(reason)s,
               %(patient_notes)s, %(rescheduled_from)s)
            returning *
            """,
            **values,
        )
        return _appointment_row(rows[0])
    moment = _now()
    row = {
        "id": str(uuid4()),
        "status": "scheduled",
        "doctor_notes": None,
        "cancel_reason": None,
        "created_at": moment,
        "updated_at": moment,
        **values,
    }
    _appointments.append(row)
    return dict(row)


_UPDATABLE = ("status", "cancel_reason", "doctor_notes")


def _update_appointment(appointment_id: str, changes: dict[str, Any]) -> dict[str, Any]:
    changes = {key: value for key, value in changes.items() if key in _UPDATABLE}
    if database_enabled():
        if not changes:
            return _find_appointment(appointment_id)
        assignments = ", ".join(f"{column} = %({column})s" for column in changes)  # columns from _UPDATABLE only
        rows = _q(
            f"update public.appointments set {assignments} where id = %(appointment_id)s returning *",
            appointment_id=appointment_id,
            **changes,
        )
        return _appointment_row(rows[0])
    row = next(item for item in _appointments if item["id"] == appointment_id)
    row.update(changes, updated_at=_now())
    return dict(row)


def _patients(patient_ids: list[str]) -> dict[str, dict[str, Any]]:
    """Display name and latest self-assessed risk category for each patient."""
    ids = sorted(set(patient_ids))
    if not ids:
        return {}
    if database_enabled():
        rows = _q(
            """
            select ids.patient_id::text as patient_id, up.full_name, latest.risk_category
            from unnest(%(ids)s::uuid[]) as ids(patient_id)
            left join public.user_profiles up on up.user_id = ids.patient_id
            left join lateral (
              select a.risk_category from public.assessments a
              where a.user_id = ids.patient_id and a.risk_category is not null
              order by a.assessed_at desc, a.created_at desc
              limit 1
            ) latest on true
            """,
            ids=storage.PgArray(ids),
        )
        return {row["patient_id"]: row for row in rows}
    result = {}
    for patient_id in ids:
        assessments = [
            item for item in storage._assessments
            if item.get("user_id") == patient_id and item.get("risk_category")
        ]
        assessments.sort(key=lambda item: str(item.get("assessed_at") or item.get("created_at") or ""))
        result[patient_id] = {
            "patient_id": patient_id,
            "full_name": (_profile(patient_id) or {}).get("full_name"),
            "risk_category": assessments[-1]["risk_category"] if assessments else None,
        }
    return result


# =========================
# REMINDERS (public.reminders, linked_item = "appointment:<id>")
# =========================
def _when_text(starts_at: datetime, time_zone: str) -> str:
    local = starts_at.astimezone(ZoneInfo(time_zone))
    clock = f"{local.hour % 12 or 12}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"
    return f"{local:%a}, {local.day} {local:%b %Y} at {clock}"


def _reminder_text(doctor: dict[str, Any], starts_at: datetime, label: str, time_zone: str) -> dict[str, str]:
    clinic = f", {doctor['clinic']}" if doctor.get("clinic") else ""
    return {
        "title": f"Appointment with {_doctor_name(doctor)}"[:160],
        "description": f"{label}: {_when_text(starts_at, time_zone)}{clinic}."[:500],
    }


def _insert_reminder(values: dict[str, Any]) -> dict[str, Any]:
    if database_enabled():
        rows = _q(
            """
            insert into public.reminders
              (user_id, title, description, reminder_time, linked_item, repeat_interval, status,
               email_enabled, notification_channel, timezone)
            values
              (%(user_id)s, %(title)s, %(description)s, %(reminder_time)s, %(linked_item)s, 'once', 'scheduled',
               %(email_enabled)s, 'email', %(timezone)s)
            returning reminder_id, reminder_time
            """,
            **values,
        )
        return rows[0]
    moment = iso(_now())
    reminder = {
        "reminder_id": str(uuid4()),
        "description": None,
        "repeat_interval": "once",
        "custom_mode": None,
        "custom_interval": None,
        "custom_unit": None,
        "selected_days": [],
        "status": "scheduled",
        "completed_at": None,
        "notified_at": None,
        "notification_channel": "email",
        "notification_error": None,
        "created_at": moment,
        "updated_at": moment,
        **values,
        "reminder_time": iso(values["reminder_time"]),
    }
    storage._reminders.append(reminder)
    return reminder


def _linked_reminders(patient_id: str, appointment_id: str) -> list[dict[str, Any]]:
    link = _link(appointment_id)
    if database_enabled():
        return _q(
            """
            select reminder_id, reminder_time, timezone from public.reminders
            where user_id = %(user_id)s and linked_item = %(link)s and status = 'scheduled'
            order by reminder_time
            """,
            user_id=patient_id,
            link=link,
        )
    return [
        reminder for reminder in storage._reminders
        if reminder.get("user_id") == patient_id
        and reminder.get("linked_item") == link
        and reminder.get("status") == "scheduled"
    ]


def _delete_reminders(patient_id: str, reminder_ids: list[str]) -> None:
    if not reminder_ids:
        return
    if database_enabled():
        _q(
            """
            delete from public.reminders
            where user_id = %(user_id)s and reminder_id = any(%(ids)s::uuid[])
            returning reminder_id
            """,
            user_id=patient_id,
            ids=storage.PgArray(reminder_ids),
        )
        return
    storage._reminders[:] = [
        reminder for reminder in storage._reminders
        if not (reminder.get("user_id") == patient_id and reminder.get("reminder_id") in reminder_ids)
    ]


def _remove_appointment_reminders(appointment: dict[str, Any]) -> int:
    reminders = _linked_reminders(appointment["patient_id"], appointment["id"])
    _delete_reminders(appointment["patient_id"], [reminder["reminder_id"] for reminder in reminders])
    return len(reminders)


def _create_reminders(
    appointment: dict[str, Any], doctor: dict[str, Any], offsets: list[str], email: bool, time_zone: str
) -> list[dict[str, Any]]:
    created = []
    for key, (lead, label) in REMINDER_OFFSETS.items():
        reminder_time = appointment["start_time"] - lead
        if key not in offsets or reminder_time <= _now() + MIN_REMINDER_LEAD:
            continue
        reminder = _insert_reminder(
            {
                "user_id": appointment["patient_id"],
                **_reminder_text(doctor, appointment["start_time"], label, time_zone),
                "reminder_time": reminder_time,
                "linked_item": _link(appointment["id"]),
                "email_enabled": email,
                "timezone": time_zone,
            }
        )
        created.append(
            {"offset": key, "label": label, "reminder_id": str(reminder["reminder_id"]), "reminder_time": iso(reminder_time)}
        )
    return created


def _move_reminders(
    original: dict[str, Any], replacement: dict[str, Any], doctor: dict[str, Any], time_zone: str
) -> list[dict[str, Any]]:
    """Points the original's reminders at the replacement with the same lead time; drops any now in the past."""
    moved, expired = [], []
    for reminder in _linked_reminders(original["patient_id"], original["id"]):
        lead = original["start_time"] - engine.as_utc(reminder["reminder_time"])
        reminder_time = replacement["start_time"] - lead
        if reminder_time <= _now() + MIN_REMINDER_LEAD:
            expired.append(reminder["reminder_id"])
            continue
        key, label = next(
            ((key, label) for key, (offset, label) in REMINDER_OFFSETS.items() if abs(offset - lead) < timedelta(minutes=1)),
            (None, "Reminder"),
        )
        values = {
            **_reminder_text(doctor, replacement["start_time"], label, reminder.get("timezone") or time_zone),
            "reminder_time": reminder_time,
            "linked_item": _link(replacement["id"]),
        }
        if database_enabled():
            _q(
                """
                update public.reminders
                set title = %(title)s, description = %(description)s, reminder_time = %(reminder_time)s,
                    linked_item = %(linked_item)s, notified_at = null, notification_error = null, updated_at = now()
                where reminder_id = %(reminder_id)s
                returning reminder_id
                """,
                reminder_id=reminder["reminder_id"],
                **values,
            )
        else:
            reminder.update(
                values, reminder_time=iso(reminder_time), notified_at=None, notification_error=None, updated_at=iso(_now())
            )
        moved.append(
            {"offset": key, "label": label, "reminder_id": str(reminder["reminder_id"]), "reminder_time": iso(reminder_time)}
        )
    _delete_reminders(original["patient_id"], [str(item) for item in expired])
    return moved


# =========================
# RESPONSE SHAPES (frontend/src/lib/appointments/types.ts)
# =========================
def _doctor_name(doctor: dict[str, Any]) -> str:
    return (doctor.get("full_name") or "").strip() or "Your doctor"


def _doctor_out(doctor: dict[str, Any], *, private: bool = False) -> dict[str, Any]:
    out = {
        "doctor_id": str(doctor["user_id"]),
        "full_name": _doctor_name(doctor),
        "specialty": doctor["specialty"],
        "clinic_name": doctor["clinic"],
        "clinic_address": doctor["address"],
        "timezone": doctor["timezone"],
    }
    if private:
        out["accepting_new_patients"] = doctor["accepting_new_patients"]
    return out


def _policy_out(doctor: dict[str, Any]) -> dict[str, Any]:
    return {key: doctor[key] for key in ("slot_minutes", "booking_window_days", "cancel_cutoff_hours", "min_notice_minutes")}


def _settings_out(doctor: dict[str, Any]) -> dict[str, Any]:
    return {"doctor_id": str(doctor["user_id"]), **{key: doctor[key] for key in DEFAULT_SETTINGS}}


def _rule_out(rule: dict[str, Any]) -> dict[str, Any]:
    return {
        "rule_id": str(rule["id"]),
        "doctor_id": str(rule["doctor_id"]),
        "weekday": rule["day_of_week"],
        "start_time": rule["start_time"],
        "end_time": rule["end_time"],
    }


def _exception_out(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "exception_id": str(item["id"]),
        "doctor_id": str(item["doctor_id"]),
        "date": item["exception_date"],
        "kind": item["kind"],
        "start_time": item["start_time"],
        "end_time": item["end_time"],
        "note": item["reason"],
    }


def _appointment_out(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "appointment_id": str(row["id"]),
        "doctor_id": str(row["doctor_id"]),
        "patient_id": str(row["patient_id"]),
        "starts_at": iso(row["start_time"]),
        "ends_at": iso(row["end_time"]),
        "status": row["status"],
        "reason": row["reason"],
        "patient_notes": row["patient_notes"],
        "doctor_notes": row["doctor_notes"],
        "cancel_reason": row["cancel_reason"],
        "rescheduled_from": str(row["rescheduled_from"]) if row["rescheduled_from"] else None,
        "created_at": iso(row["created_at"]),
        "updated_at": iso(row["updated_at"]),
    }


def _schedule_out(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    patients = _patients([str(row["patient_id"]) for row in rows])
    out = []
    for row in rows:
        patient = patients.get(str(row["patient_id"]), {})
        out.append(
            {
                **_appointment_out(row),
                "patient_name": (patient.get("full_name") or "").strip() or "Patient",
                "risk_level": patient.get("risk_category"),
            }
        )
    return out


def _days_out(days: list[engine.AvailabilityDay]) -> list[dict[str, Any]]:
    return [
        {"date": day.date.isoformat(), "slots": [{"starts_at": iso(s.starts_at), "ends_at": iso(s.ends_at)} for s in day.slots]}
        for day in days
    ]


# =========================
# PATIENT
# =========================
# Shared with action plan review (action_plan_directives, action_plan_review_service): one assignment rule.
def assigned_doctor_id(patient_id: str) -> str | None:
    """The patient's doctor from doctor_patient_assignments, or None."""
    return _assigned_doctor(patient_id)


def assign_doctor(patient_id: str, chosen_id: str | None = None) -> str:
    """The patient's doctor, saving the one they chose if they have none yet (same rules as booking).

    Raises AppointmentError when they still have to choose, or the choice isn't possible.
    """
    with _unit():
        return str(_assign_chosen(patient_id, chosen_id)["user_id"])


def patient_ids_for_doctor(doctor_id: str) -> list[str]:
    if database_enabled():
        rows = _q(
            "select patient_id from public.doctor_patient_assignments where doctor_id = %(doctor_id)s",
            doctor_id=doctor_id,
        )
        return [str(row["patient_id"]) for row in rows]
    return [patient_id for patient_id, row in _assignments.items() if row["doctor_id"] == doctor_id]


def patient_summaries(patient_ids: list[str]) -> dict[str, dict[str, Any]]:
    """Display name and latest risk category per patient."""
    return _patients(patient_ids)


def doctor_display_name(doctor_id: str) -> str:
    doctor = _doctor(doctor_id)
    if doctor is not None:
        return _doctor_name(doctor)
    if database_enabled():
        rows = _q("select full_name from public.user_profiles where user_id = %(doctor_id)s", doctor_id=doctor_id)
        name = rows[0].get("full_name") if rows else None
    else:
        name = (_profile(doctor_id) or {}).get("full_name")
    return (name or "").strip() or "Your doctor"


def my_doctor(patient_id: str) -> dict[str, Any]:
    """The assigned doctor and their booking rules; both None until the patient has chosen one."""
    with _unit():
        if _assigned_doctor(patient_id) is None:
            return {"doctor": None, "policy": None}
        doctor = _doctor_for_patient(patient_id, None)
        return {"doctor": _doctor_out(doctor), "policy": _policy_out(doctor)}


def doctors_to_choose(patient_id: str) -> list[dict[str, Any]]:
    """Clinicians accepting new patients, by name, with their booking rules."""
    with _unit():
        doctors = [_doctor(doctor_id) or _ensure_doctor(doctor_id) for doctor_id in _accepting_doctor_ids(patient_id)]
        # "Your doctor" (the usual stand-in for a missing name) would be wrong before the patient has chosen.
        named = [{**doctor, "full_name": (doctor["full_name"] or "").strip() or "Clinician (name not added)"} for doctor in doctors]
        named.sort(key=lambda doctor: (doctor["full_name"].lower(), str(doctor["user_id"])))
        return [{"doctor": _doctor_out(doctor), "policy": _policy_out(doctor)} for doctor in named]


def availability(
    patient_id: str, range_from: datetime, range_to: datetime, display_time_zone: str | None, chosen_id: str | None = None
) -> dict[str, Any]:
    start, end = _check_range(range_from, range_to)
    zone = _zone(display_time_zone)
    with _unit():
        doctor = _doctor_for_patient(patient_id, chosen_id)
        days = _open_days(doctor, start, end, zone)
        now = _now()
        upcoming = _open_days(doctor, now, now + timedelta(days=doctor["booking_window_days"] + 1), zone)
        first = upcoming[0].slots[0] if upcoming else None
        return {
            "days": _days_out(days),
            "first_available": {"starts_at": iso(first.starts_at), "ends_at": iso(first.ends_at)} if first else None,
        }


def list_my_appointments(patient_id: str, scope: Literal["upcoming", "past"]) -> list[dict[str, Any]]:
    """Upcoming: scheduled and not yet ended, soonest first. Past: everything else, most recent first."""
    with _unit():
        now = _now()
        if database_enabled():
            rows = [
                _appointment_row(row)
                for row in _q("select * from public.appointments where patient_id = %(patient_id)s", patient_id=patient_id)
            ]
        else:
            rows = [_appointment_row(item) for item in _appointments if item["patient_id"] == patient_id]
    is_upcoming = lambda row: row["status"] == "scheduled" and row["end_time"] > now  # noqa: E731
    chosen = [row for row in rows if is_upcoming(row) == (scope == "upcoming")]
    chosen.sort(key=lambda row: (row["start_time"], str(row["id"])), reverse=scope == "past")
    return [_appointment_out(row) for row in chosen]


def book(patient_id: str, request: dict[str, Any]) -> dict[str, Any]:
    reason = _clean(request.get("reason"))
    if not reason:
        raise AppointmentError("INVALID_INPUT", "Add a short reason for the visit.")
    with _unit():
        doctor = _assign_chosen(patient_id, request.get("doctor_id"))
        _lock_doctor(doctor["user_id"])
        slot = _assert_slot_open(doctor, request["starts_at"])
        appointment = _insert_appointment(
            {
                "doctor_id": str(doctor["user_id"]),
                "patient_id": patient_id,
                "start_time": slot.starts_at,
                "end_time": slot.ends_at,
                "reason": reason,
                "patient_notes": _clean(request.get("patient_notes")),
                "rescheduled_from": None,
            }
        )
        time_zone = _zone(request.get("timezone"), doctor["timezone"])
        reminders = _create_reminders(
            appointment, doctor, list(request.get("reminder_offsets") or []), bool(request.get("email")), time_zone
        )
        return {"appointment": _appointment_out(appointment), "reminders": reminders}


def _assert_before_cutoff(appointment: dict[str, Any], doctor: dict[str, Any], action: str) -> None:
    hours = doctor["cancel_cutoff_hours"]
    if appointment["start_time"] - _now() < timedelta(hours=hours):
        verb = "cancelled" if action == "cancel" else "rescheduled"
        raise AppointmentError(
            "CANCEL_TOO_LATE",
            f"Sessions can't be {verb} online within {hours} hours of the start time. Please contact the clinic directly.",
        )


def _assert_scheduled(appointment: dict[str, Any]) -> None:
    if appointment["status"] != "scheduled":
        raise AppointmentError("NOT_ALLOWED", "Only scheduled sessions can be changed.")


def cancel(patient_id: str, appointment_id: str, reason: str | None) -> dict[str, Any]:
    with _unit():
        appointment = _find_appointment(appointment_id, patient_id=patient_id, lock=True)
        _assert_scheduled(appointment)
        doctor = _ensure_doctor(str(appointment["doctor_id"]))
        _assert_before_cutoff(appointment, doctor, "cancel")
        cancelled = _update_appointment(appointment_id, {"status": "cancelled", "cancel_reason": _clean(reason)})
        _remove_appointment_reminders(cancelled)
        return _appointment_out(cancelled)


def reschedule(patient_id: str, appointment_id: str, starts_at: datetime, time_zone: str | None) -> dict[str, Any]:
    with _unit():
        doctor_id = str(_find_appointment(appointment_id, patient_id=patient_id)["doctor_id"])
        _lock_doctor(doctor_id)  # doctor first, then the appointment: the same order as booking
        original = _find_appointment(appointment_id, patient_id=patient_id, lock=True)
        _assert_scheduled(original)
        doctor = _ensure_doctor(doctor_id)
        _assert_before_cutoff(original, doctor, "reschedule")
        if engine.as_utc(starts_at) == original["start_time"]:
            raise AppointmentError("INVALID_INPUT", "Choose a different time from your current booking.")
        slot = _assert_slot_open(doctor, starts_at, ignore_id=original["id"])

        # Cancel first so the no-overlap constraint allows a new time that overlaps the old one.
        _update_appointment(appointment_id, {"status": "cancelled", "cancel_reason": "Rescheduled"})
        replacement = _insert_appointment(
            {
                "doctor_id": doctor_id,
                "patient_id": patient_id,
                "start_time": slot.starts_at,
                "end_time": slot.ends_at,
                "reason": original["reason"],
                "patient_notes": original["patient_notes"],
                "rescheduled_from": str(original["id"]),
            }
        )
        reminders = _move_reminders(original, replacement, doctor, _zone(time_zone, doctor["timezone"]))
        return {"appointment": _appointment_out(replacement), "reminders": reminders}


# =========================
# DOCTOR
# =========================
def doctor_schedule(doctor_id: str, range_from: datetime, range_to: datetime) -> dict[str, Any]:
    start, end = _check_range(range_from, range_to, MAX_SCHEDULE_RANGE)
    with _unit():
        doctor = _ensure_doctor(doctor_id)
        return {
            "doctor": _doctor_out(doctor, private=True),
            "availability": {"settings": _settings_out(doctor), "rules": [_rule_out(r) for r in _rules_for(doctor_id)]},
            "exceptions": [_exception_out(item) for item in _exceptions_for(doctor_id)],
            "appointments": _schedule_out(_appointments_between(doctor_id, start, end)),
        }


def update_appointment(doctor_id: str, appointment_id: str, update: dict[str, Any]) -> dict[str, Any]:
    status = update.get("status")
    with _unit():
        appointment = _find_appointment(appointment_id, doctor_id=doctor_id, lock=True)
        changes: dict[str, Any] = {}
        if status is not None:
            if appointment["status"] != "scheduled":
                raise AppointmentError("NOT_ALLOWED", "Only scheduled sessions can change status.")
            changes["status"] = status
            if status == "cancelled":
                changes["cancel_reason"] = "Cancelled by clinic"
        if "doctor_notes" in update and update["doctor_notes"] is not None:
            changes["doctor_notes"] = _clean(update["doctor_notes"])
        updated = _update_appointment(appointment_id, changes)
        if status is not None:
            _remove_appointment_reminders(updated)
        return _schedule_out([updated])[0]


def update_doctor_profile(doctor_id: str, profile: dict[str, Any]) -> dict[str, Any]:
    time_zone = _zone(profile["timezone"])
    values = {
        "specialty": profile["specialty"].strip(),
        "clinic": profile["clinic_name"].strip(),
        "address": profile["clinic_address"].strip(),
        "timezone": time_zone,
        "accepting_new_patients": profile["accepting_new_patients"],
    }
    with _unit():
        _ensure_doctor(doctor_id)
        if database_enabled():
            _q(
                """
                update public.doctor_profiles
                set specialty = %(specialty)s, clinic = %(clinic)s, address = %(address)s, timezone = %(timezone)s,
                    accepting_new_patients = %(accepting_new_patients)s
                where user_id = %(doctor_id)s
                returning user_id
                """,
                doctor_id=doctor_id,
                **values,
            )
        else:
            _doctors[doctor_id].update(values, updated_at=_now())
        doctor = _doctor(doctor_id)
        assert doctor is not None
        return _doctor_out(doctor, private=True)


def save_availability(doctor_id: str, settings: dict[str, Any], rules: list[dict[str, Any]]) -> dict[str, Any]:
    """Replaces the booking rules and every weekly range in one go."""
    with _unit():
        _ensure_doctor(doctor_id)
        if database_enabled():
            _q(
                f"""
                update public.doctor_schedule_settings
                set {", ".join(f"{key} = %({key})s" for key in DEFAULT_SETTINGS)}
                where doctor_id = %(doctor_id)s
                returning doctor_id
                """,
                doctor_id=doctor_id,
                **{key: settings[key] for key in DEFAULT_SETTINGS},
            )
            _q("delete from public.availability_rules where doctor_id = %(doctor_id)s returning id", doctor_id=doctor_id)
            if rules:
                _q(
                    """
                    insert into public.availability_rules (doctor_id, day_of_week, start_time, end_time)
                    select %(doctor_id)s, day, start_at::time, end_at::time
                    from unnest(%(days)s::smallint[], %(starts)s::text[], %(ends)s::text[]) as hours(day, start_at, end_at)
                    returning id
                    """,
                    doctor_id=doctor_id,
                    days=storage.PgArray(rule["weekday"] for rule in rules),
                    starts=storage.PgArray(rule["start_time"] for rule in rules),
                    ends=storage.PgArray(rule["end_time"] for rule in rules),
                )
        else:
            _settings[doctor_id].update({key: settings[key] for key in DEFAULT_SETTINGS})
            _rules[:] = [rule for rule in _rules if rule["doctor_id"] != doctor_id]
            _rules.extend(
                {
                    "id": str(uuid4()),
                    "doctor_id": doctor_id,
                    "day_of_week": rule["weekday"],
                    "start_time": rule["start_time"],
                    "end_time": rule["end_time"],
                }
                for rule in rules
            )
        doctor = _doctor(doctor_id)
        assert doctor is not None
        return {"settings": _settings_out(doctor), "rules": [_rule_out(rule) for rule in _rules_for(doctor_id)]}


def preview_availability_change(
    doctor_id: str, rules: list[dict[str, Any]] | None, exceptions: list[dict[str, Any]] | None
) -> list[dict[str, Any]]:
    """Future scheduled sessions that would fall outside working hours if the proposed rules/exceptions were saved."""
    with _unit():
        doctor = _ensure_doctor(doctor_id)
        proposed_rules = (
            [engine.AvailabilityRule(rule["weekday"], rule["start_time"], rule["end_time"]) for rule in rules]
            if rules is not None
            else _engine_rules(_rules_for(doctor_id))
        )
        proposed_exceptions = (
            [
                engine.AvailabilityException(item["date"], item["kind"], item["start_time"], item["end_time"])
                for item in exceptions
            ]
            if exceptions is not None
            else _engine_exceptions(_exceptions_for(doctor_id))
        )
        now = _now()
        upcoming = _appointments_between(doctor_id, now, datetime.max.replace(tzinfo=UTC), scheduled_only=True)
        affected = [
            item for item in upcoming
            if item["start_time"] > now
            and not engine.is_within_working_hours(
                item["start_time"], item["end_time"], proposed_rules, proposed_exceptions, doctor["timezone"]
            )
        ]
        return _schedule_out(affected)


def add_exception(doctor_id: str, item: dict[str, Any]) -> dict[str, Any]:
    values = {
        "exception_date": _day(item["date"]),
        "kind": item["kind"],
        "start_time": item.get("start_time"),
        "end_time": item.get("end_time"),
        "reason": _clean(item.get("note")),
    }
    with _unit():
        _ensure_doctor(doctor_id)
        if database_enabled():
            rows = _q(
                """
                insert into public.availability_exceptions (doctor_id, exception_date, kind, start_time, end_time, reason)
                values (%(doctor_id)s, %(exception_date)s, %(kind)s, %(start_time)s, %(end_time)s, %(reason)s)
                returning id, doctor_id, exception_date, kind, start_time, end_time, reason
                """,
                doctor_id=doctor_id,
                **values,
            )
            row = rows[0]
        else:
            row = {"id": str(uuid4()), "doctor_id": doctor_id, **values, "created_at": _now()}
            _exceptions.append(row)
        return _exception_out(
            {
                **row,
                "exception_date": _day(row["exception_date"]),
                "start_time": _clock(row["start_time"]),
                "end_time": _clock(row["end_time"]),
            }
        )


def remove_exception(doctor_id: str, exception_id: str) -> None:
    with _unit():
        if database_enabled():
            removed = _q(
                """
                delete from public.availability_exceptions
                where id = %(exception_id)s and doctor_id = %(doctor_id)s
                returning id
                """,
                exception_id=exception_id,
                doctor_id=doctor_id,
            )
        else:
            removed = [item for item in _exceptions if item["id"] == exception_id and item["doctor_id"] == doctor_id]
            _exceptions[:] = [item for item in _exceptions if item not in removed]
        if not removed:
            raise AppointmentError("NOT_FOUND", "We couldn't find that time-off entry.")
