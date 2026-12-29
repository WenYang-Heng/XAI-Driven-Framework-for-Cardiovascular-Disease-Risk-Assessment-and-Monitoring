"""Saving patient check-ins in a real Postgres, before and after the migration that adds the Tehran answers.

Opt in with CARDIOXAI_TEST_DATABASE_URL pointing to a disposable database that has every migration. Everything goes through the
HTTP route; only server-ml's answers are replaced. Fictional patients.
"""

import os
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import auth, chatbot_records, ml_client, score_card, storage
from tests import tehran_ml
from tests.test_patient_tehran import ANSWERS, NEW_COLUMNS, OLD_ANSWERS
from tests.test_simulator import card

DSN = os.getenv("CARDIOXAI_TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not DSN, reason="requires disposable Postgres")
MIGRATION = Path(__file__).resolve().parents[2] / "supabase/migrations/20261230120000_patient_tehran_inputs.sql"


def sql(query: str, **params) -> list[dict]:
    return storage._query_database(query, params)


def run(script: str) -> None:
    with storage.database_operation() as connection, connection.cursor() as cursor:
        cursor.execute(script)


@pytest.fixture
def patient(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", DSN)
    for module in (storage, chatbot_records.appointments):
        monkeypatch.setattr(module, "database_enabled", lambda: True)
    user = str(uuid4())
    sql("insert into auth.users (id) values (%(id)s) returning id", id=user)

    async def old(request):
        inputs, missing = score_card.card_inputs(request)
        return score_card.build_prediction(request, card(inputs), missing)

    async def new(payload):
        inputs = {key: value for key, value in payload.items() if key != "model_name"}
        return {**tehran_ml.answer(inputs), "available": True, "peers": None}

    monkeypatch.setattr(ml_client, "predict_score_card_patient_risk", old)
    monkeypatch.setattr(ml_client, "predict_context", new)
    monkeypatch.setitem(app.dependency_overrides, auth.verified_actor, lambda: auth.Actor(user, "GENERAL_USER"))
    return user


@pytest.fixture
def unmigrated(patient):
    """The schema as the live database has it now."""
    drop = ", ".join(f"drop column if exists {name}" for name in sorted(NEW_COLUMNS))
    run(f"alter table public.assessments_input {drop}")
    yield
    run(MIGRATION.read_text(encoding="utf-8"))


client = TestClient(app, raise_server_exceptions=False)


def save(user, answers, monkeypatch, model):
    monkeypatch.setenv("PATIENT_RISK_MODEL", model)
    return client.post("/api/patient-assessments", json={**answers, "user_id": user})


def saved(user):
    return client.get(f"/api/patient-assessments/history/{user}").json()["items"]


def rows(user):
    return tuple(sql(query, user=user)[0]["n"] for query in (
        "select count(*) as n from public.assessments where user_id = %(user)s",
        "select count(*) as n from public.assessments_input i join public.assessments a using (assessment_id) where a.user_id = %(user)s",
    ))


CARD, TEHRAN = "fasterrisk_score_card", "tehran_network"


def test_the_rollback_works_before_the_migration(patient, unmigrated, monkeypatch):
    assert save(patient, OLD_ANSWERS, monkeypatch, CARD).status_code == 200
    item, = saved(patient)
    assert (item["systolic_bp"], item["weight"], item["hdl_cholesterol"], item["earlier_stroke"]) == (130, 82, None, None) and rows(patient) == (1, 1)


def test_the_tehran_form_before_the_migration_fails_cleanly(patient, unmigrated, monkeypatch):
    save(patient, OLD_ANSWERS, monkeypatch, CARD)
    before = saved(patient)
    for _ in range(2):  # also when the patient tries again
        response = save(patient, ANSWERS, monkeypatch, TEHRAN)
        assert response.status_code == 503 and response.json()["detail"]["code"] == "NOT_SAVED"
    assert rows(patient) == (1, 1) and saved(patient) == before


def test_both_forms_work_after_the_migration(patient, monkeypatch):
    assert save(patient, OLD_ANSWERS, monkeypatch, CARD).status_code == 200
    assert save(patient, ANSWERS, monkeypatch, TEHRAN).status_code == 200
    newest, older = saved(patient)
    for name in ("total_cholesterol", "hdl_cholesterol", "fasting_glucose", "systolic_bp", "bp_medication", "earlier_heart_disease", "earlier_stroke", "diabetes_history"):
        assert newest[name] == ANSWERS[name], name
    assert newest["risk_score"] == pytest.approx(tehran_ml.risk({"sex": 1, "age": 58, "current_smoker": 1, "bp_meds": 0, "diabetes": 0, "tot_chol": 232.0, "hdl": 42.5, "sys_bp": 148, "glucose": 104.5, "prevalent_stroke": 0, "prevalent_chd": 0}))
    assert older["hdl_cholesterol"] is None and rows(patient) == (2, 2)


def test_no_percentage_is_stored_as_none(patient, monkeypatch):
    for changes, category in (({"earlier_stroke": "yes"}, "high"), ({"age": 25}, None)):
        assert save(patient, {**ANSWERS, **changes}, monkeypatch, TEHRAN).status_code == 200
        assert (saved(patient)[0]["risk_score"], saved(patient)[0]["risk_category"]) == (None, category)


def test_answers_that_cannot_be_written_take_the_result_with_them(patient, monkeypatch):
    assert save(patient, ANSWERS, monkeypatch, TEHRAN).status_code == 200
    before = saved(patient)
    run("alter table public.assessments_input add constraint refuse_for_test check (age <> 61) not valid")
    try:
        assert save(patient, {**ANSWERS, "age": 61}, monkeypatch, TEHRAN).status_code == 503
        assert rows(patient) == (1, 1) and saved(patient) == before
        assert chatbot_records.Records(patient).latest["assessment_id"] == before[0]["assessment_id"]
    finally:
        run("alter table public.assessments_input drop constraint refuse_for_test")
    assert save(patient, {**ANSWERS, "age": 61}, monkeypatch, TEHRAN).status_code == 200 and rows(patient) == (2, 2)
