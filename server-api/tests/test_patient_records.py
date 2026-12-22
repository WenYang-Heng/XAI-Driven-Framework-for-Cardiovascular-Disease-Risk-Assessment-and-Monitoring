"""Check the signed-in user's profile, check-ins and reminders without sending mail."""
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routers import reminders
from app.services import auth, database, ml_client, storage
from tests.test_score_card import predict, request as check_in


def reminder(user_id):
    return {
        "user_id": user_id,
        "title": "Demo",
        "reminder_time": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
        "email_enabled": False,
    }


@pytest.mark.parametrize("signed_in", [False, True])
def test_patient_routes_require_the_matching_session(monkeypatch, signed_in):
    owner, record = str(uuid4()), str(uuid4())
    if signed_in:
        actor = auth.Actor(str(uuid4()), "GENERAL_USER")
        monkeypatch.setitem(app.dependency_overrides, auth.verified_actor, lambda: actor)
    client = TestClient(app)
    for method, path, payload in [
        ("POST", "/profile", {"user_id": owner}),
        ("GET", f"/profile/{owner}", None),
        ("POST", "/patient-assessments", check_in(user_id=owner).model_dump(mode="json")),
        ("GET", f"/patient-assessments/history/{owner}", None),
        ("DELETE", f"/patient-assessments/{record}?user_id={owner}", None),
        ("POST", "/reminders", reminder(owner)),
        ("GET", f"/reminders/{owner}", None),
        ("PATCH", f"/reminders/{record}?user_id={owner}", {"status": "completed"}),
        ("POST", f"/reminders/{record}/send-test-email?user_id={owner}", {}),
        ("DELETE", f"/reminders/{record}?user_id={owner}", None),
    ]:
        response = client.request(method, "/api" + path, json=payload)
        assert response.status_code == (403 if signed_in else 401), (method, path, response.text)


@pytest.mark.parametrize("postgres", [
    False,
    pytest.param(True, marks=pytest.mark.skipif(
        not os.getenv("CARDIOXAI_TEST_DATABASE_URL"), reason="requires disposable Postgres",
    )),
])
def test_signup_profile_and_patient_records_are_isolated(monkeypatch, postgres):
    owner, other = str(uuid4()), str(uuid4())
    for name in ("_profiles", "_assessment_inputs", "_assessments", "_reminders", "_activity_logs"):
        monkeypatch.setattr(storage, name, [])
    if postgres:
        monkeypatch.setenv("DATABASE_URL", os.environ["CARDIOXAI_TEST_DATABASE_URL"])
        monkeypatch.setattr(storage, "database_enabled", database.database_enabled)
        storage._query_database(
            "insert into auth.users (id) values (%(owner)s), (%(other)s) returning id",
            {"owner": owner, "other": other},
        )

    async def score(payload):
        return predict(payload)

    monkeypatch.setattr(ml_client, "predict_score_card_patient_risk", score)
    actor = auth.Actor(owner, "GENERAL_USER")
    monkeypatch.setitem(app.dependency_overrides, auth.verified_actor, lambda: actor)
    client = TestClient(app)
    profile = client.post("/api/profile", json={
        "user_id": owner, "email": f"{owner}@example.invalid", "full_name": "Demo Patient", "role": "ADMIN",
    })
    assert profile.status_code == 200, profile.text
    assert client.get(f"/api/profile/{owner}").json()["profile"]["role"] == "GENERAL_USER"
    created = client.post("/api/patient-assessments", json=check_in(user_id=owner).model_dump(mode="json"))
    assert created.status_code == 200, created.text
    assessment_id = created.json()["assessment_id"]
    saved = client.post("/api/reminders", json=reminder(owner))
    assert saved.status_code == 200, saved.text
    reminder_id = saved.json()["reminder"]["reminder_id"]

    # A different account can supply its own ID and still must not touch the owner's rows.
    actor = auth.Actor(other, "GENERAL_USER")
    assert client.get(f"/api/patient-assessments/history/{other}").json()["items"] == []
    assert client.get(f"/api/reminders/{other}").json()["items"] == []
    assert client.delete(f"/api/patient-assessments/{assessment_id}?user_id={other}").status_code == 404
    path = f"/api/reminders/{reminder_id}"
    assert client.patch(f"{path}?user_id={other}", json={"title": "Edited"}).status_code == 404
    assert client.post(f"{path}/send-test-email?user_id={other}", json={}).status_code == 404
    assert client.delete(f"{path}?user_id={other}").status_code == 404

    actor = auth.Actor(owner, "GENERAL_USER")
    history = client.get(f"/api/patient-assessments/history/{owner}").json()["items"]
    assert len(history) == 1 and history[0]["assessment_input_id"] == created.json()["assessment_input_id"]
    assert client.get(f"/api/reminders/{owner}").json()["items"][0]["title"] == "Demo"
    updated = client.patch(f"{path}?user_id={owner}", json={"status": "completed"})
    assert updated.json()["reminder"]["status"] == "completed"
    assert client.delete(f"{path}?user_id={owner}").status_code == 200
    assert client.get(f"/api/reminders/{owner}").json()["items"] == []
    endpoint = f"/api/patient-assessments/{assessment_id}?user_id={owner}"
    assert client.delete(endpoint).status_code == 200
    assert client.delete(endpoint).status_code == 404
    assert client.get(f"/api/patient-assessments/history/{owner}").json()["items"] == []
    if postgres:
        assert not storage._query_database(
            "select 1 from public.assessments_input where assessment_id = %(id)s", {"id": assessment_id},
        )
    assert not storage._assessment_inputs


def test_reminder_processor_requires_a_configured_token(monkeypatch):
    async def dry_run_only(*, limit, dry_run):
        assert dry_run and limit == 25
        return {"processed": 0}

    client = TestClient(app)
    url = "/api/reminders/process-due?dry_run=true"
    monkeypatch.setattr(storage, "process_due_reminder_emails", dry_run_only)
    monkeypatch.setattr(reminders, "REMINDER_PROCESSOR_TOKEN", "")
    assert client.post(url).status_code == 503
    monkeypatch.setattr(reminders, "REMINDER_PROCESSOR_TOKEN", "test-only")
    assert client.post(url).status_code == 403
    assert client.post(url, headers={"X-Reminder-Processor-Token": "wrong"}).status_code == 403
    assert client.post(url, headers={"X-Reminder-Processor-Token": "test-only"}).status_code == 200
