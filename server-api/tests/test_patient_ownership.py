"""Assessments and reminders belong to the signed-in patient: no token -> 401, someone else's account -> 403,
someone else's record -> 404, and a refused request never changes data or sends an email.

`/simulate` stays open on purpose: it scores the values it is sent, reads no saved record and stores nothing.
"""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.routers import reminders as reminders_router
from app.services import auth, ml_client, storage
from tests.conftest import USER
from tests.test_score_card import BODY, predict

OTHER = "00000000-0000-0000-0000-00000000beef"
SOON = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()


def reminder_body(user_id: str = USER) -> dict:
    return {"user_id": user_id, "title": "Evening walk", "reminder_time": SOON}


@pytest.fixture(autouse=True)
def records(monkeypatch):
    """One assessment and one reminder for each of two patients, and a mailbox instead of real email."""
    sent = []

    async def send(reminder_id, user_id, **_):
        if not storage.get_reminder(reminder_id, user_id):
            return None
        sent.append(reminder_id)
        return {"reminder_id": reminder_id, "status": "sent"}

    async def card(request):
        return predict(request)

    async def skip(*_args, **_kwargs):
        return None

    monkeypatch.setattr(storage, "send_test_reminder_email", send)
    monkeypatch.setattr(storage, "ensure_user_profile", skip)
    monkeypatch.setattr(storage, "log_activity", skip)
    monkeypatch.setattr(ml_client, "predict_score_card_patient_risk", card)
    monkeypatch.setattr(storage, "_assessments", [{"assessment_id": f"a-{u}", "user_id": u, "created_at": "2026-12-01"} for u in (USER, OTHER)])
    monkeypatch.setattr(storage, "_assessment_inputs", [{"assessment_id": f"a-{u}", "age": 50} for u in (USER, OTHER)])
    monkeypatch.setattr(storage, "_reminders", [
        {"reminder_id": f"r-{u}", "user_id": u, "title": "Walk", "status": "scheduled", "reminder_time": SOON} for u in (USER, OTHER)
    ])
    return sent


def snapshot():
    return repr((storage._assessments, storage._assessment_inputs, storage._reminders))


def calls(owner: str, claimed: str) -> list[tuple]:
    """Every protected operation on `owner`'s records, sent with `claimed` as the account id."""
    return [
        ("POST", "/api/patient-assessments", {**BODY, "user_id": claimed}),
        ("GET", f"/api/patient-assessments/history/{claimed}", None),
        ("DELETE", f"/api/patient-assessments/a-{owner}?user_id={claimed}", None),
        ("GET", f"/api/reminders/{claimed}", None),
        ("POST", "/api/reminders", reminder_body(claimed)),
        ("PATCH", f"/api/reminders/r-{owner}?user_id={claimed}", {"title": "Changed"}),
        ("DELETE", f"/api/reminders/r-{owner}?user_id={claimed}", None),
        ("POST", f"/api/reminders/r-{owner}/send-test-email?user_id={claimed}", {"to_email": "x@example.com"}),
    ]


def send(client: TestClient, call: tuple, **options):
    method, path, body = call
    return client.request(method, path, json=body, **options)


@pytest.mark.parametrize("index", range(8))
def test_signed_out_requests_are_refused(index, records):
    before = snapshot()
    assert send(TestClient(app), calls(USER, USER)[index]).status_code == 401
    assert snapshot() == before and records == []


@pytest.mark.parametrize("index", range(8))
def test_expired_sessions_are_refused(index, records, monkeypatch):
    def expired():
        raise HTTPException(401, "Your session has expired.")

    monkeypatch.setitem(app.dependency_overrides, auth.verified_actor, expired)
    before = snapshot()
    assert send(TestClient(app), calls(USER, USER)[index]).status_code == 401
    assert snapshot() == before and records == []


@pytest.mark.parametrize("index", range(8))
def test_another_account_id_is_refused(index, client, records):
    before = snapshot()
    assert send(client, calls(OTHER, OTHER)[index]).status_code == 403
    assert snapshot() == before and records == []


@pytest.mark.parametrize("index", [2, 5, 6, 7])
@pytest.mark.parametrize("claim", [True, False])
def test_another_patients_record_is_not_found(index, claim, client, records):
    """The right account id, or none at all, with someone else's record id."""
    method, path, body = calls(OTHER, USER)[index]
    before = snapshot()
    assert send(client, (method, path if claim else path.split("?")[0], body)).status_code == 404
    assert snapshot() == before and records == []


@pytest.mark.parametrize("role", ["DOMAIN_EXPERT", "ADMIN"])
def test_staff_accounts_get_no_blanket_access(role, monkeypatch, records):
    """Clinicians reach patients through /api/clinician, never through the patient's own routes."""
    monkeypatch.setitem(app.dependency_overrides, auth.verified_actor, lambda: auth.Actor("staff-1", role))
    before = snapshot()
    for call in calls(USER, USER):
        assert send(TestClient(app), call).status_code == 403
    assert snapshot() == before and records == []


def test_a_patient_manages_their_own_records(client, records):
    history = client.get(f"/api/patient-assessments/history/{USER}").json()["items"]
    assert [item["assessment_id"] for item in history] == [f"a-{USER}"]
    assert client.post("/api/patient-assessments", json=BODY).status_code == 200
    assert client.delete(f"/api/patient-assessments/a-{USER}?user_id={USER}").status_code == 200

    created = client.post("/api/reminders", json=reminder_body()).json()["reminder"]
    assert created["user_id"] == USER
    listed = {item["reminder_id"] for item in client.get(f"/api/reminders/{USER}").json()["items"]}
    assert listed == {f"r-{USER}", created["reminder_id"]}
    own = f"/api/reminders/r-{USER}"
    assert client.patch(own, json={"title": "Changed"}).json()["reminder"]["title"] == "Changed"
    assert client.post(f"{own}/send-test-email", json={}).status_code == 200 and records == [f"r-{USER}"]
    assert client.delete(own).status_code == 200


def test_a_failed_read_is_not_an_empty_history(client, monkeypatch):
    def down(_user_id):
        raise ConnectionError("database unreachable")

    monkeypatch.setattr(storage, "patient_assessment_history", down)
    response = client.get(f"/api/patient-assessments/history/{USER}")
    assert response.status_code == 503 and response.json()["detail"]["code"] == "HISTORY_UNAVAILABLE"
    assert "database" not in response.text


# ---------------------------------------------------------------- scheduled processing


@pytest.fixture
def processor(monkeypatch):
    runs = []

    async def process(limit, dry_run):
        runs.append((limit, dry_run))
        return {"processed": 0}

    monkeypatch.setattr(storage, "process_due_reminder_emails", process)
    return runs


def test_processor_is_closed_until_a_token_is_configured(processor, monkeypatch):
    monkeypatch.setattr(reminders_router, "REMINDER_PROCESSOR_TOKEN", "")
    for headers in ({}, {"X-Reminder-Processor-Token": ""}, {"X-Reminder-Processor-Token": "guess"}):
        assert TestClient(app).post("/api/reminders/process-due", headers=headers).status_code == 503
    assert processor == []


def test_processor_needs_its_token_not_a_patient_session(client, processor, monkeypatch):
    monkeypatch.setattr(reminders_router, "REMINDER_PROCESSOR_TOKEN", "test-token")
    assert client.post("/api/reminders/process-due").status_code == 403
    assert client.post("/api/reminders/process-due", headers={"X-Reminder-Processor-Token": "wrong"}).status_code == 403
    assert processor == []
    accepted = TestClient(app).post("/api/reminders/process-due?dry_run=true", headers={"X-Reminder-Processor-Token": "test-token"})
    assert accepted.status_code == 200 and processor == [(25, True)]
