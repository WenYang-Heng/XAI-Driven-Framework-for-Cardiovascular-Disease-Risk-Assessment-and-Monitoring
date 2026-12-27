"""Appointments API (routers/appointments.py, services/appointments.py).

Runs on the in-memory backend. Set APPOINTMENTS_TEST_DATABASE_URL to a disposable Postgres that has migration 017
plus stand-ins for auth.users, user_profiles, assessments and reminders to run the same tests against real SQL;
every table it touches is truncated between tests, so never point it at a real database.

The clock is fixed at Friday 2027-01-01 00:00 UTC (08:00 in Kuala Lumpur). Default hours are Mon-Fri 09:00-12:00
and 14:00-17:00, Sat 09:00-12:00, 30-minute slots, 2 hours' notice, 60-day window, 24-hour cancellation cutoff.
"""

import os
from datetime import UTC, datetime

import pytest
from fastapi import Header, HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.services import appointments, auth, database, storage

DOCTOR = "00000000-0000-4000-8000-0000000000d1"
DOCTOR_2 = "00000000-0000-4000-8000-0000000000d2"
PATIENT = "00000000-0000-4000-8000-0000000000a1"
PATIENT_2 = "00000000-0000-4000-8000-0000000000a2"
ACCOUNTS = {
    "doctor": (DOCTOR, "DOMAIN_EXPERT", "Dr. Aina Test"),
    "doctor2": (DOCTOR_2, "DOMAIN_EXPERT", "Dr. Ben Test"),
    "patient": (PATIENT, "GENERAL_USER", "Pat One"),
    "patient2": (PATIENT_2, "GENERAL_USER", "Pat Two"),
}
NOW = datetime(2027, 1, 1, tzinfo=UTC)
KL = "Asia/Kuala_Lumpur"
MON_0900 = "2027-01-04T01:00:00.000Z"  # Monday 09:00 in Kuala Lumpur
MON_0930 = "2027-01-04T01:30:00.000Z"
MON_1400 = "2027-01-04T06:00:00.000Z"
FRI_1100 = "2027-01-01T03:00:00.000Z"  # today 11:00 local, inside the 24-hour cutoff
MONDAY = {"from": "2027-01-03T16:00:00Z", "to": "2027-01-04T16:00:00Z"}  # Monday 00:00-24:00 in Kuala Lumpur
TEST_DATABASE_URL = os.getenv("APPOINTMENTS_TEST_DATABASE_URL", "")
TABLES = (
    "public.appointments, public.availability_exceptions, public.availability_rules, public.doctor_patient_assignments,"
    " public.doctor_schedule_settings, public.doctor_profiles, public.reminders, public.assessments,"
    " public.user_profiles, auth.users"
)

client = TestClient(app)


def sql(query: str, **params) -> list[dict]:
    return storage._query_database(query, params)


@pytest.fixture(autouse=True)
def backend(monkeypatch):
    def signed_in(test_session: str = Header("patient")):
        if test_session not in ACCOUNTS:
            raise HTTPException(401, "Sign in to continue.")
        user_id, role, _ = ACCOUNTS[test_session]
        return auth.Actor(user_id, role)

    monkeypatch.setitem(app.dependency_overrides, auth.verified_actor, signed_in)
    monkeypatch.setattr(appointments, "_now", lambda: NOW)
    for name in ("DATABASE_URL", "DB_USER", "DB_PASSWORD", "DB_HOST", "DB_NAME", "user", "password", "host", "dbname"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(storage, "SUPABASE_URL", "")

    if TEST_DATABASE_URL:
        monkeypatch.setenv("DATABASE_URL", TEST_DATABASE_URL)
        # conftest keeps storage in memory; the clinician's pages write through it, so it needs the same database.
        monkeypatch.setattr(storage, "database_enabled", database.database_enabled)
        sql(f"truncate {TABLES} cascade; select 1")
        for offset, (user_id, role, name) in enumerate(ACCOUNTS.values()):
            sql(
                """
                insert into auth.users (id, raw_app_meta_data, created_at)
                values (%(id)s, jsonb_build_object('role', %(role)s), now() + make_interval(secs => %(offset)s))
                returning id
                """,
                id=user_id, role=role, offset=offset,
            )
            sql(
                "insert into public.user_profiles (user_id, full_name, role) values (%(id)s, %(name)s, %(role)s) returning user_id",
                id=user_id, name=name, role=role,
            )
    else:
        appointments.reset_memory()
        storage._reminders.clear()
        storage._assessments.clear()
        storage._profiles.clear()
        storage._patient_cases.clear()
        storage._profiles.extend(
            {"user_id": user_id, "full_name": name, "role": role} for user_id, role, name in ACCOUNTS.values()
        )
    yield
    if not TEST_DATABASE_URL:
        appointments.reset_memory()
        storage._reminders.clear()
        storage._assessments.clear()
        storage._profiles.clear()
        storage._patient_cases.clear()


# ---------- helpers ----------


def call(method: str, path: str, who: str = "patient", **kwargs):
    return client.request(method, f"/api/appointments{path}", headers={"test-session": who}, **kwargs)


def ok(response) -> dict:
    assert response.status_code == 200, response.text
    return response.json()


def error_code(response, status: int, code: str) -> dict:
    assert response.status_code == status, response.text
    body = response.json()
    assert body["code"] == code and body["success"] is False and body["message"]
    return body


def book(starts_at: str = MON_0900, who: str = "patient", **extra) -> dict:
    body = {"starts_at": starts_at, "reason": "Blood pressure review", "doctor_id": DOCTOR, **extra}
    return ok(call("POST", "", who, json=body))


def reminders_of(user_id: str) -> list[dict]:
    if TEST_DATABASE_URL:
        rows = sql("select * from public.reminders where user_id = %(id)s order by reminder_time", id=user_id)
    else:
        rows = sorted((r for r in storage._reminders if r["user_id"] == user_id), key=lambda r: str(r["reminder_time"]))
    return [{**row, "reminder_time": appointments.iso(row["reminder_time"])} for row in rows]


def assignment_of(patient_id: str) -> str | None:
    return appointments._assigned_doctor(patient_id)


def appointment_count() -> int:
    if TEST_DATABASE_URL:
        return sql("select count(*) as n from public.appointments")[0]["n"]
    return len(appointments._appointments)


def set_role(user_id: str, role: str) -> None:
    if TEST_DATABASE_URL:
        sql(
            "update auth.users set raw_app_meta_data = jsonb_build_object('role', %(role)s) where id = %(id)s returning id",
            id=user_id, role=role,
        )
    else:
        next(p for p in storage._profiles if p["user_id"] == user_id)["role"] = role


def add_risk(user_id: str, category: str) -> None:
    if TEST_DATABASE_URL:
        sql(
            "insert into public.assessments (user_id, risk_category, assessed_at) values (%(id)s, %(c)s, now()) returning user_id",
            id=user_id, c=category,
        )
    else:
        storage._assessments.append({"user_id": user_id, "risk_category": category, "assessed_at": "2026-12-30T00:00:00+00:00"})


def slot_starts(who: str = "patient", **query) -> list[str]:
    body = ok(call("GET", "/me/availability", who, params={**MONDAY, "tz": KL, "doctor_id": DOCTOR, **query}))
    return [slot["starts_at"] for day in body["days"] for slot in day["slots"]]


def schedule(who: str = "doctor") -> dict:
    return ok(call("GET", "/doctor/schedule", who, params={"from": "2027-01-01T00:00:00Z", "to": "2027-01-10T00:00:00Z"}))


# ---------- sign-in and roles ----------


def test_requests_without_sign_in_are_refused():
    assert call("GET", "/me/doctor", "nobody").status_code == 401


def test_patient_cannot_use_clinician_endpoints():
    error_code(call("GET", "/doctor/schedule", params={"from": MON_0900, "to": MON_1400}), 403, "NOT_ALLOWED")
    error_code(call("PUT", "/doctor/availability", json={}), 403, "NOT_ALLOWED")


def test_body_cannot_name_a_user_or_patient():
    error_code(call("POST", "", json={"starts_at": MON_0900, "doctor_id": DOCTOR, "reason": "Review", "user_id": PATIENT_2}), 422, "INVALID_INPUT")
    error_code(call("POST", "", json={"starts_at": MON_0900, "doctor_id": DOCTOR, "reason": "Review", "patient_name": "X"}), 422, "INVALID_INPUT")


def test_malformed_ids_and_times_are_invalid_input():
    error_code(call("POST", "/not-a-uuid/cancel", json={}), 422, "INVALID_INPUT")
    error_code(call("POST", "", json={"starts_at": "2027-01-04T09:00:00", "doctor_id": DOCTOR, "reason": "Review"}), 422, "INVALID_INPUT")
    error_code(call("POST", "", json={"starts_at": MON_0900, "doctor_id": DOCTOR, "reason": "   "}), 422, "INVALID_INPUT")


# ---------- lazy doctor set-up and assignment ----------


def test_first_schedule_visit_creates_profile_settings_and_default_hours():
    first = schedule()
    assert first["doctor"] == {
        "doctor_id": DOCTOR, "full_name": "Dr. Aina Test", "specialty": "", "clinic_name": "", "clinic_address": "",
        "timezone": KL, "accepting_new_patients": True,
    }
    assert first["availability"]["settings"] == {
        "doctor_id": DOCTOR, "slot_minutes": 30, "buffer_minutes": 0, "min_notice_minutes": 120,
        "booking_window_days": 60, "cancel_cutoff_hours": 24,
    }
    hours = sorted((r["weekday"], r["start_time"], r["end_time"]) for r in first["availability"]["rules"])
    assert hours == sorted(
        [(d, "09:00", "12:00") for d in range(1, 6)] + [(d, "14:00", "17:00") for d in range(1, 6)] + [(6, "09:00", "12:00")]
    )
    assert first["exceptions"] == [] and first["appointments"] == []
    again = schedule()
    assert [r["rule_id"] for r in again["availability"]["rules"]] == [r["rule_id"] for r in first["availability"]["rules"]]


def test_schedule_accepts_today_plus_a_view_months_ahead():
    # The Schedule page loads from today to the week being viewed, e.g. ten months ahead.
    ok(call("GET", "/doctor/schedule", "doctor", params={"from": "2027-01-01T00:00:00Z", "to": "2027-11-01T00:00:00Z"}))
    error_code(
        call("GET", "/doctor/schedule", "doctor", params={"from": "2027-01-01T00:00:00Z", "to": "2028-03-01T00:00:00Z"}),
        422, "INVALID_INPUT",
    )


def doctor_choices(who: str = "patient") -> list[str]:
    return [item["doctor"]["doctor_id"] for item in ok(call("GET", "/me/doctors", who))["items"]]


def set_accepting(who: str, accepting: bool) -> None:
    profile = {"specialty": "", "clinic_name": "", "clinic_address": "", "timezone": KL, "accepting_new_patients": accepting}
    ok(call("PUT", "/doctor/profile", who, json=profile))


def test_a_new_patient_has_no_doctor_until_they_choose():
    schedule("doctor")
    assert ok(call("GET", "/me/doctor")) == {"success": True, "doctor": None, "policy": None}
    assert assignment_of(PATIENT) is None


def test_patients_choose_from_clinicians_accepting_new_patients():
    schedule("doctor"), schedule("doctor2")
    [first, second] = ok(call("GET", "/me/doctors"))["items"]
    assert [first["doctor"]["full_name"], second["doctor"]["full_name"]] == ["Dr. Aina Test", "Dr. Ben Test"]
    assert "accepting_new_patients" not in first["doctor"]
    assert first["policy"] == {"slot_minutes": 30, "booking_window_days": 60, "cancel_cutoff_hours": 24, "min_notice_minutes": 120}
    assert assignment_of(PATIENT) is None  # looking is not choosing
    set_accepting("doctor", False)
    assert doctor_choices() == [DOCTOR_2]


def test_clinicians_who_have_not_opened_their_schedule_can_still_be_chosen():
    schedule("doctor")
    assert doctor_choices() == [DOCTOR, DOCTOR_2]
    set_accepting("doctor", False)
    assert doctor_choices() == [DOCTOR_2]
    book(doctor_id=DOCTOR_2)  # with the default hours
    assert assignment_of(PATIENT) == DOCTOR_2


def test_a_clinician_without_a_saved_name_is_not_called_your_doctor():
    if TEST_DATABASE_URL:
        sql("update public.user_profiles set full_name = null where user_id = %(id)s returning user_id", id=DOCTOR_2)
    else:
        next(p for p in storage._profiles if p["user_id"] == DOCTOR_2)["full_name"] = None
    names = [item["doctor"]["full_name"] for item in ok(call("GET", "/me/doctors"))["items"]]
    assert names == ["Clinician (name not added)", "Dr. Aina Test"]


@pytest.mark.skipif(not TEST_DATABASE_URL, reason="only the database knows the current Auth role")
def test_an_account_that_is_no_longer_a_clinician_cannot_be_chosen():
    schedule("doctor"), schedule("doctor2")
    set_role(DOCTOR, "GENERAL_USER")
    assert doctor_choices() == [DOCTOR_2]


def test_no_doctor_available():
    set_role(DOCTOR, "GENERAL_USER")
    set_role(DOCTOR_2, "GENERAL_USER")
    assert doctor_choices() == []
    error_code(call("POST", "", json={"starts_at": MON_0900, "reason": "Review", "doctor_id": DOCTOR}), 403, "NOT_ALLOWED")


def test_first_booking_is_with_the_chosen_clinician_and_permanent():
    schedule("doctor"), schedule("doctor2")
    assert book(doctor_id=DOCTOR_2)["appointment"]["doctor_id"] == DOCTOR_2
    assert assignment_of(PATIENT) == DOCTOR_2
    set_accepting("doctor2", False)
    assert ok(call("GET", "/me/doctor"))["doctor"]["doctor_id"] == DOCTOR_2  # still theirs
    # Later bookings need no choice and cannot switch to someone else.
    ok(call("POST", "", json={"starts_at": MON_0930, "reason": "Review"}))
    error_code(call("POST", "", json={"starts_at": MON_1400, "reason": "Review", "doctor_id": DOCTOR}), 403, "NOT_ALLOWED")
    error_code(call("GET", "/me/availability", params={**MONDAY, "doctor_id": DOCTOR}), 403, "NOT_ALLOWED")


def test_a_first_booking_needs_a_choice():
    schedule("doctor")
    error_code(call("POST", "", json={"starts_at": MON_0900, "reason": "Review"}), 422, "INVALID_INPUT")
    error_code(call("GET", "/me/availability", params=MONDAY), 422, "INVALID_INPUT")
    assert assignment_of(PATIENT) is None and appointment_count() == 0


def test_a_clinician_not_accepting_new_patients_cannot_be_chosen():
    schedule("doctor2")
    set_accepting("doctor", False)
    error_code(call("POST", "", json={"starts_at": MON_0900, "reason": "Review", "doctor_id": DOCTOR}), 403, "NOT_ALLOWED")
    error_code(call("GET", "/me/availability", params={**MONDAY, "doctor_id": DOCTOR}), 403, "NOT_ALLOWED")
    assert assignment_of(PATIENT) is None


def test_each_clinicians_own_times_are_shown_before_choosing():
    schedule("doctor2")
    book(doctor_id=DOCTOR_2, who="patient2")
    assert MON_0900 not in slot_starts(doctor_id=DOCTOR_2)
    schedule("doctor")
    assert MON_0900 in slot_starts(doctor_id=DOCTOR)


def test_a_failed_first_booking_leaves_the_choice_open():
    book()
    error_code(call("POST", "", "patient2", json={"starts_at": MON_0900, "reason": "Review", "doctor_id": DOCTOR}), 409, "SLOT_TAKEN")
    assert assignment_of(PATIENT_2) is None


# ---------- availability ----------


def test_availability_lists_open_slots_and_the_first_available():
    body = ok(call("GET", "/me/availability", params={**MONDAY, "tz": KL, "doctor_id": DOCTOR}))
    assert [day["date"] for day in body["days"]] == ["2027-01-04"]
    starts = [slot["starts_at"] for slot in body["days"][0]["slots"]]
    assert len(starts) == 12 and starts[0] == MON_0900 and starts[-1] == "2027-01-04T08:30:00.000Z"
    assert body["days"][0]["slots"][0]["ends_at"] == MON_0930
    # Now is Friday 08:00 local; two hours' notice makes Friday 10:00 the first bookable time.
    assert body["first_available"] == {"starts_at": "2027-01-01T02:00:00.000Z", "ends_at": "2027-01-01T02:30:00.000Z"}
    book()
    assert MON_0900 not in slot_starts()


def test_availability_groups_by_the_requested_timezone():
    body = ok(call("GET", "/me/availability", params={"from": "2027-01-04T00:00:00Z", "to": "2027-01-05T00:00:00Z", "tz": "UTC", "doctor_id": DOCTOR}))
    assert [day["date"] for day in body["days"]] == ["2027-01-04"]


@pytest.mark.parametrize(
    "params",
    [
        {**MONDAY, "tz": "Mars/Base"},
        {"from": "2027-01-01T00:00:00Z", "to": "2027-06-01T00:00:00Z"},
        {"from": MONDAY["to"], "to": MONDAY["from"]},
        {"from": "2027-01-04T00:00:00", "to": "2027-01-05T00:00:00Z"},
    ],
)
def test_availability_rejects_bad_ranges_and_timezones(params):
    error_code(call("GET", "/me/availability", params={**params, "doctor_id": DOCTOR}), 422, "INVALID_INPUT")


# ---------- booking ----------


def test_booking_saves_the_appointment_and_its_reminders():
    body = book(patient_notes="  Fasting  ", reminder_offsets=["day", "hour"], email=True, timezone=KL)
    appointment = body["appointment"]
    assert appointment["doctor_id"] == DOCTOR and appointment["patient_id"] == PATIENT
    assert (appointment["starts_at"], appointment["ends_at"]) == (MON_0900, MON_0930)
    assert appointment["status"] == "scheduled" and appointment["reason"] == "Blood pressure review"
    assert appointment["patient_notes"] == "Fasting" and appointment["rescheduled_from"] is None
    assert [(r["offset"], r["reminder_time"]) for r in body["reminders"]] == [
        ("day", "2027-01-03T01:00:00.000Z"), ("hour", "2027-01-04T00:00:00.000Z"),
    ]
    stored = reminders_of(PATIENT)
    assert [r["reminder_time"] for r in stored] == ["2027-01-03T01:00:00.000Z", "2027-01-04T00:00:00.000Z"]
    assert all(r["linked_item"] == f"appointment:{appointment['appointment_id']}" for r in stored)
    assert all(r["email_enabled"] and r["repeat_interval"] == "once" and r["status"] == "scheduled" for r in stored)
    assert stored[0]["title"] == "Appointment with Dr. Aina Test"
    assert stored[0]["description"] == "1 day before: Mon, 4 Jan 2027 at 9:00 AM."
    upcoming = ok(call("GET", "/me/appointments", params={"scope": "upcoming"}))["items"]
    assert [item["appointment_id"] for item in upcoming] == [appointment["appointment_id"]]


def test_reminders_already_in_the_past_are_skipped():
    body = book(FRI_1100, reminder_offsets=["day", "hour"])
    assert [r["offset"] for r in body["reminders"]] == ["hour"]
    assert len(reminders_of(PATIENT)) == 1


def test_double_booking_is_refused_and_leaves_nothing_behind():
    book()
    error_code(call("POST", "", "patient2", json={"starts_at": MON_0900, "doctor_id": DOCTOR, "reason": "Review", "reminder_offsets": ["day"]}), 409, "SLOT_TAKEN")
    assert assignment_of(PATIENT_2) is None
    assert reminders_of(PATIENT_2) == [] and appointment_count() == 1


@pytest.mark.parametrize(
    "starts_at",
    [
        "2027-01-04T01:10:00Z",  # not on the slot grid
        "2027-01-03T01:00:00Z",  # Sunday: no hours
        "2027-01-04T05:00:00Z",  # lunch break (13:00 local)
        "2027-01-01T01:00:00Z",  # Friday 09:00: inside two hours' notice
        "2027-03-08T01:00:00Z",  # past the 60-day booking window
    ],
)
def test_times_that_are_not_open_slots_are_refused(starts_at):
    error_code(call("POST", "", json={"starts_at": starts_at, "doctor_id": DOCTOR, "reason": "Review"}), 409, "SLOT_TAKEN")


@pytest.mark.skipif(not TEST_DATABASE_URL, reason="the no-overlap constraint exists only in Postgres")
def test_database_constraint_catches_a_race_the_slot_check_missed(monkeypatch):
    book()
    # Simulate a request whose slot check ran before the first booking committed.
    monkeypatch.setattr(
        appointments, "_assert_slot_open",
        lambda doctor, starts_at, ignore_id=None: appointments.engine.Slot(
            appointments.engine.as_utc(starts_at), appointments.engine.as_utc(MON_0930)
        ),
    )
    error_code(call("POST", "", "patient2", json={"starts_at": MON_0900, "doctor_id": DOCTOR, "reason": "Review", "reminder_offsets": ["day"]}), 409, "SLOT_TAKEN")
    assert assignment_of(PATIENT_2) is None and reminders_of(PATIENT_2) == [] and appointment_count() == 1


def test_failure_while_saving_reminders_rolls_back_the_booking(monkeypatch):
    def broken(values):
        raise RuntimeError("reminder store unavailable")

    with monkeypatch.context() as patched:
        patched.setattr(appointments, "_insert_reminder", broken)
        failing = TestClient(app, raise_server_exceptions=False)
        response = failing.post(
            "/api/appointments", headers={"test-session": "patient"},
            json={"starts_at": MON_0900, "doctor_id": DOCTOR, "reason": "Review", "reminder_offsets": ["hour"]},
        )
    assert response.status_code == 500
    assert appointment_count() == 0 and assignment_of(PATIENT) is None
    assert MON_0900 in slot_starts()


# ---------- cancelling ----------


def test_patient_cancels_their_appointment_and_its_reminders_go():
    appointment = book(reminder_offsets=["day", "hour"])["appointment"]
    cancelled = ok(call("POST", f"/{appointment['appointment_id']}/cancel", json={"reason": "  Feeling better "}))["appointment"]
    assert cancelled["status"] == "cancelled" and cancelled["cancel_reason"] == "Feeling better"
    assert reminders_of(PATIENT) == []
    assert MON_0900 in slot_starts()
    assert ok(call("GET", "/me/appointments", params={"scope": "upcoming"}))["items"] == []
    past = ok(call("GET", "/me/appointments", params={"scope": "past"}))["items"]
    assert [item["appointment_id"] for item in past] == [appointment["appointment_id"]]


def test_cancel_inside_the_cutoff_is_too_late():
    appointment_id = book(FRI_1100)["appointment"]["appointment_id"]
    body = error_code(call("POST", f"/{appointment_id}/cancel", json={}), 400, "CANCEL_TOO_LATE")
    assert "24 hours" in body["message"] and "cancelled" in body["message"]
    body = error_code(call("POST", f"/{appointment_id}/reschedule", json={"starts_at": MON_0900}), 400, "CANCEL_TOO_LATE")
    assert "rescheduled" in body["message"]


def test_cancelled_appointment_cannot_be_changed_again():
    appointment_id = book()["appointment"]["appointment_id"]
    ok(call("POST", f"/{appointment_id}/cancel", json={}))
    error_code(call("POST", f"/{appointment_id}/cancel", json={}), 403, "NOT_ALLOWED")
    error_code(call("POST", f"/{appointment_id}/reschedule", json={"starts_at": MON_1400}), 403, "NOT_ALLOWED")


def test_someone_elses_appointment_is_not_found():
    appointment_id = book()["appointment"]["appointment_id"]
    error_code(call("POST", f"/{appointment_id}/cancel", "patient2", json={}), 404, "NOT_FOUND")
    error_code(call("POST", f"/{appointment_id}/reschedule", "patient2", json={"starts_at": MON_1400}), 404, "NOT_FOUND")
    schedule("doctor2")
    error_code(call("PATCH", f"/{appointment_id}", "doctor2", json={"status": "completed"}), 404, "NOT_FOUND")
    error_code(call("POST", "/00000000-0000-4000-8000-000000000999/cancel", json={}), 404, "NOT_FOUND")


# ---------- rescheduling ----------


def test_reschedule_links_old_and_new_and_moves_reminders():
    original = book(patient_notes="Fasting", reminder_offsets=["day", "hour"], timezone=KL)["appointment"]
    ok(call("PATCH", f"/{original['appointment_id']}", "doctor", json={"doctor_notes": "Bring BP diary"}))
    body = ok(call("POST", f"/{original['appointment_id']}/reschedule", json={"starts_at": MON_1400, "timezone": KL}))
    replacement = body["appointment"]
    assert replacement["appointment_id"] != original["appointment_id"]
    assert replacement["rescheduled_from"] == original["appointment_id"]
    assert replacement["starts_at"] == MON_1400 and replacement["status"] == "scheduled"
    assert replacement["reason"] == "Blood pressure review" and replacement["patient_notes"] == "Fasting"
    assert replacement["doctor_notes"] is None

    past = ok(call("GET", "/me/appointments", params={"scope": "past"}))["items"]
    assert [(p["appointment_id"], p["status"], p["cancel_reason"], p["doctor_notes"]) for p in past] == [
        (original["appointment_id"], "cancelled", "Rescheduled", "Bring BP diary")
    ]
    stored = reminders_of(PATIENT)
    assert [r["reminder_time"] for r in stored] == ["2027-01-03T06:00:00.000Z", "2027-01-04T05:00:00.000Z"]
    assert all(r["linked_item"] == f"appointment:{replacement['appointment_id']}" for r in stored)
    assert stored[1]["description"] == "1 hour before: Mon, 4 Jan 2027 at 2:00 PM."
    assert [r["offset"] for r in body["reminders"]] == ["day", "hour"]
    assert MON_0900 in slot_starts() and MON_1400 not in slot_starts()


def test_reschedule_may_overlap_the_booking_it_replaces():
    original = book(MON_0930)["appointment"]  # 09:30-10:00
    settings = {"slot_minutes": 60, "buffer_minutes": 0, "min_notice_minutes": 120, "booking_window_days": 60, "cancel_cutoff_hours": 24}
    rules = [{"weekday": 1, "start_time": "09:00", "end_time": "12:00"}]
    ok(call("PUT", "/doctor/availability", "doctor", json={"settings": settings, "rules": rules}))
    replacement = ok(call("POST", f"/{original['appointment_id']}/reschedule", json={"starts_at": MON_0900}))["appointment"]
    assert (replacement["starts_at"], replacement["ends_at"]) == (MON_0900, "2027-01-04T02:00:00.000Z")


def test_reschedule_to_the_same_time_or_a_taken_slot_changes_nothing():
    mine = book(reminder_offsets=["hour"])["appointment"]
    book(MON_1400, "patient2")
    error_code(call("POST", f"/{mine['appointment_id']}/reschedule", json={"starts_at": MON_0900}), 422, "INVALID_INPUT")
    error_code(call("POST", f"/{mine['appointment_id']}/reschedule", json={"starts_at": MON_1400}), 409, "SLOT_TAKEN")
    upcoming = ok(call("GET", "/me/appointments"))["items"]
    assert [(u["appointment_id"], u["status"]) for u in upcoming] == [(mine["appointment_id"], "scheduled")]
    assert [r["linked_item"] for r in reminders_of(PATIENT)] == [f"appointment:{mine['appointment_id']}"]


def test_reschedule_drops_reminders_that_would_be_in_the_past():
    original = book(reminder_offsets=["day", "hour"])["appointment"]
    body = ok(call("POST", f"/{original['appointment_id']}/reschedule", json={"starts_at": FRI_1100}))
    assert [r["offset"] for r in body["reminders"]] == ["hour"]
    assert [r["reminder_time"] for r in reminders_of(PATIENT)] == ["2027-01-01T02:00:00.000Z"]


# ---------- clinician updates ----------


def test_clinician_marks_completed_and_reminders_are_removed():
    appointment_id = book(reminder_offsets=["day", "hour"])["appointment"]["appointment_id"]
    updated = ok(call("PATCH", f"/{appointment_id}", "doctor", json={"status": "completed", "doctor_notes": " Stable "}))["appointment"]
    assert updated["status"] == "completed" and updated["doctor_notes"] == "Stable"
    assert updated["patient_name"] == "Pat One"
    assert reminders_of(PATIENT) == []
    error_code(call("PATCH", f"/{appointment_id}", "doctor", json={"status": "no_show"}), 403, "NOT_ALLOWED")
    notes = ok(call("PATCH", f"/{appointment_id}", "doctor", json={"doctor_notes": "Follow up in 3 months"}))["appointment"]
    assert notes["doctor_notes"] == "Follow up in 3 months" and notes["status"] == "completed"


@pytest.mark.parametrize("status,cancel_reason", [("cancelled", "Cancelled by clinic"), ("no_show", None)])
def test_clinic_cancel_and_no_show_remove_reminders(status, cancel_reason):
    appointment_id = book(reminder_offsets=["hour"])["appointment"]["appointment_id"]
    updated = ok(call("PATCH", f"/{appointment_id}", "doctor", json={"status": status}))["appointment"]
    assert updated["status"] == status and updated["cancel_reason"] == cancel_reason
    assert reminders_of(PATIENT) == []


def test_patient_cannot_update_as_clinician():
    appointment_id = book()["appointment"]["appointment_id"]
    error_code(call("PATCH", f"/{appointment_id}", json={"status": "completed"}), 403, "NOT_ALLOWED")
    error_code(call("PATCH", f"/{appointment_id}", "doctor", json={"status": "scheduled"}), 422, "INVALID_INPUT")


def test_schedule_shows_patient_names_and_latest_risk():
    add_risk(PATIENT, "high")
    book()
    book(MON_1400, "patient2")
    rows = schedule()["appointments"]
    assert [(r["starts_at"], r["patient_name"], r["risk_level"]) for r in rows] == [
        (MON_0900, "Pat One", "high"), (MON_1400, "Pat Two", None),
    ]


# ---------- hours editor ----------


def test_saving_hours_replaces_rules_and_settings():
    settings = {"slot_minutes": 20, "buffer_minutes": 0, "min_notice_minutes": 60, "booking_window_days": 30, "cancel_cutoff_hours": 12}
    rules = [{"weekday": 1, "start_time": "10:00", "end_time": "11:00"}]
    saved = ok(call("PUT", "/doctor/availability", "doctor", json={"settings": settings, "rules": rules}))
    assert saved["settings"] == {"doctor_id": DOCTOR, **settings}
    assert [(r["weekday"], r["start_time"], r["end_time"]) for r in saved["rules"]] == [(1, "10:00", "11:00")]
    assert slot_starts() == ["2027-01-04T02:00:00.000Z", "2027-01-04T02:20:00.000Z", "2027-01-04T02:40:00.000Z"]
    assert ok(call("GET", "/me/doctors"))["items"][0]["policy"]["cancel_cutoff_hours"] == 12


@pytest.mark.parametrize(
    "change",
    [
        {"settings": {"slot_minutes": 5}},
        {"rules": [{"weekday": 7, "start_time": "09:00", "end_time": "10:00"}]},
        {"rules": [{"weekday": 1, "start_time": "11:00", "end_time": "10:00"}]},
        {"rules": [{"weekday": 1, "start_time": "9:00", "end_time": "10:00"}]},
    ],
)
def test_invalid_hours_are_refused(change):
    body = {
        "settings": {"slot_minutes": 30, "buffer_minutes": 0, "min_notice_minutes": 120, "booking_window_days": 60, "cancel_cutoff_hours": 24},
        "rules": [{"weekday": 1, "start_time": "09:00", "end_time": "12:00"}],
    }
    body = {key: ({**body[key], **change[key]} if key == "settings" and key in change else change.get(key, body[key])) for key in body}
    error_code(call("PUT", "/doctor/availability", "doctor", json=body), 422, "INVALID_INPUT")


def test_preview_lists_bookings_a_change_would_leave_outside_hours():
    book()
    afternoons = [{"weekday": 1, "start_time": "14:00", "end_time": "17:00"}]
    affected = ok(call("POST", "/doctor/availability/preview", "doctor", json={"rules": afternoons}))["items"]
    assert [(a["starts_at"], a["patient_name"]) for a in affected] == [(MON_0900, "Pat One")]
    day_off = [{"date": "2027-01-04", "kind": "unavailable"}]
    assert len(ok(call("POST", "/doctor/availability/preview", "doctor", json={"exceptions": day_off}))["items"]) == 1
    assert ok(call("POST", "/doctor/availability/preview", "doctor", json={}))["items"] == []


def test_time_off_and_extra_hours_change_open_slots():
    schedule()
    day_off = ok(call("POST", "/doctor/exceptions", "doctor", json={"date": "2027-01-04", "kind": "unavailable", "note": " Leave "}))["exception"]
    assert day_off["note"] == "Leave" and day_off["start_time"] is None and day_off["doctor_id"] == DOCTOR
    assert slot_starts() == []
    extra = {"date": "2027-01-04", "kind": "extra", "start_time": "18:00", "end_time": "19:00"}
    ok(call("POST", "/doctor/exceptions", "doctor", json=extra))
    assert slot_starts() == ["2027-01-04T10:00:00.000Z", "2027-01-04T10:30:00.000Z"]
    listed = schedule()["exceptions"]
    assert [(e["kind"], e["start_time"]) for e in listed] == [("unavailable", None), ("extra", "18:00")]
    error_code(call("DELETE", f"/doctor/exceptions/{day_off['exception_id']}", "doctor2"), 404, "NOT_FOUND")
    ok(call("DELETE", f"/doctor/exceptions/{day_off['exception_id']}", "doctor"))
    assert len(slot_starts()) == 14


@pytest.mark.parametrize(
    "item",
    [
        {"date": "2027-01-04", "kind": "extra"},
        {"date": "2027-01-04", "kind": "unavailable", "start_time": "10:00"},
        {"date": "2027-01-04", "kind": "unavailable", "start_time": "11:00", "end_time": "10:00"},
        {"date": "2027-01-04", "kind": "holiday"},
    ],
)
def test_invalid_time_off_is_refused(item):
    error_code(call("POST", "/doctor/exceptions", "doctor", json=item), 422, "INVALID_INPUT")


def test_clinic_details_are_shown_to_patients():
    profile = {
        "specialty": "Cardiologist", "clinic_name": "Test Heart Clinic", "clinic_address": "1 Jalan Ujian",
        "timezone": KL, "accepting_new_patients": True,
    }
    saved = ok(call("PUT", "/doctor/profile", "doctor", json=profile))["doctor"]
    assert saved["clinic_name"] == "Test Heart Clinic" and saved["accepting_new_patients"] is True
    doctor = ok(call("GET", "/me/doctors"))["items"][0]["doctor"]
    assert (doctor["specialty"], doctor["clinic_name"], doctor["clinic_address"]) == ("Cardiologist", "Test Heart Clinic", "1 Jalan Ujian")
    body = book(reminder_offsets=["hour"], timezone=KL)
    assert reminders_of(PATIENT)[0]["description"] == "1 hour before: Mon, 4 Jan 2027 at 9:00 AM, Test Heart Clinic."
    assert body["appointment"]["doctor_id"] == DOCTOR
    error_code(call("PUT", "/doctor/profile", "doctor", json={**profile, "timezone": "Nowhere/City"}), 422, "INVALID_INPUT")


# ---------- The clinician's Patients page ----------


def clinician(method: str, path: str, who: str = "doctor", **kwargs):
    return client.request(method, f"/api/clinician{path}", headers={"test-session": who}, **kwargs)


def patient_list(who: str = "doctor", **params) -> list[dict]:
    return ok(clinician("GET", "/patients", who, params=params))["items"]


def test_a_patient_who_books_appears_in_their_doctors_patient_list():
    assert patient_list() == []
    book()
    [row] = patient_list()
    assert row["display_name"] == "Pat One"
    assert row["linked_user_id"] == PATIENT and row["assigned_clinician_id"] == assignment_of(PATIENT) == DOCTOR
    assert row["latest_result_id"] is None
    assert patient_list(q="pat one") == [row]
    # Opening the list again never adds the patient twice, and the record opens.
    assert [item["patient_case_id"] for item in patient_list()] == [row["patient_case_id"]]
    detail = ok(clinician("GET", f"/patients/{row['patient_case_id']}"))
    assert detail["patient"]["display_name"] == "Pat One"


def test_only_the_assigned_doctor_sees_an_app_patient():
    book()
    [row] = patient_list()
    assert patient_list("doctor2") == []
    assert clinician("GET", f"/patients/{row['patient_case_id']}", "doctor2").status_code == 404


def test_viewing_a_doctor_without_booking_does_not_share_the_patient():
    ok(call("GET", "/me/doctors"))
    slot_starts()
    assert assignment_of(PATIENT) is None
    assert patient_list() == []


def test_an_archived_app_patient_stays_archived():
    book()
    [row] = patient_list()
    ok(clinician("POST", f"/patients/{row['patient_case_id']}/archive", json={"clinician_id": DOCTOR, "reason": "Transferred"}))
    assert patient_list() == []
    assert [item["patient_case_id"] for item in patient_list(archived=True)] == [row["patient_case_id"]]


def test_an_app_patient_moved_to_another_doctor_moves_lists():
    book()
    [row] = patient_list()
    ok(call("GET", "/doctor/schedule", "doctor2", params=MONDAY))  # sets up the second doctor's profile
    if TEST_DATABASE_URL:  # an administrator moves a patient by replacing the row
        sql("delete from public.doctor_patient_assignments where patient_id = %(id)s returning patient_id", id=PATIENT)
    else:
        appointments._assignments.pop(PATIENT)
    appointments._assign(PATIENT, DOCTOR_2)
    assert [item["patient_case_id"] for item in patient_list("doctor2")] == [row["patient_case_id"]]
    assert patient_list() == []


def test_an_app_patient_becomes_assessable_once_the_date_of_birth_is_added():
    book()
    [row] = patient_list()
    path = f"/patients/{row['patient_case_id']}"
    assert "age" in ok(clinician("GET", f"{path}/prefill"))["missing"]
    ok(clinician("PATCH", path, json={"clinician_id": DOCTOR, "date_of_birth": "1970-05-01"}))
    assert "age" not in ok(clinician("GET", f"{path}/prefill"))["missing"]
