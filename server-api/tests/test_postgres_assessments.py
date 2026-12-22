"""Deleting a check-in in a real Postgres (stage 8, commit 6a). The in-memory tests can't see how the database driver answers.

Opt in with CARDIOXAI_TEST_DATABASE_URL pointing to a disposable database that has every migration. Fictional patients.
"""

import os
from uuid import uuid4

import psycopg2
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import auth, chatbot_records, score_card, storage
from app.services.chatbot_lookups import answer

DSN = os.getenv("CARDIOXAI_TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not DSN, reason="requires disposable Postgres")
CARD = {"score_card": {"card_version": score_card.CARD_VERSION, "factors": []}}


def sql(query: str, **params) -> list[dict]:
    return storage._query_database(query, params)


@pytest.fixture
def people(monkeypatch):
    """Two patients: the first has an older check-in with a plan (7%) and a newer one with its own plan (12%)."""
    monkeypatch.setenv("DATABASE_URL", DSN)
    for module in (storage, chatbot_records.appointments):
        monkeypatch.setattr(module, "database_enabled", lambda: True)
    patient, other = str(uuid4()), str(uuid4())
    for user in (patient, other):
        sql("insert into auth.users (id) values (%(id)s) returning id", id=user)
    made = {"patient": patient, "other": other}
    for name, user, risk, when in (("old", patient, 0.07, "2026-12-01T02:00:00Z"), ("new", patient, 0.12, "2026-12-20T02:00:00Z"), ("theirs", other, 0.2, "2026-12-10T02:00:00Z")):
        row = sql(
            """insert into public.assessments (user_id, risk_score, risk_category, confidence_level, prediction_method, explanation, assessed_at, created_at)
               values (%(user)s, %(risk)s, 'low', 'high', %(method)s, %(card)s, %(at)s, %(at)s) returning assessment_id""",
            user=user, risk=risk, method=score_card.PREDICTION_METHOD, card=CARD, at=when,
        )[0]["assessment_id"]
        sql("insert into public.assessments_input (assessment_id, age, systolic_bp, diastolic_bp) values (%(id)s, 60, 120, 80) returning assessment_id", id=row)
        plan = sql("insert into public.action_plans (user_id, assessment_id, title) values (%(user)s, %(id)s, %(title)s) returning action_plan_id", user=user, id=row, title=f"Plan {name}")[0]["action_plan_id"]
        sql("insert into public.action_items (action_plan_id, title) values (%(plan)s, %(title)s) returning action_item_id", plan=plan, title=f"Action {name}")
        made[name], made[f"{name}_plan"] = row, plan
    return made


@pytest.fixture
def client(people, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, auth.verified_actor, lambda: auth.Actor(people["patient"], "GENERAL_USER"))
    return TestClient(app, raise_server_exceptions=False)


def rows(assessment_id: str) -> tuple[int, int]:
    """How many assessment and answer rows are left."""
    return tuple(sql(f"select count(*) as n from public.{table} where assessment_id = %(id)s", id=assessment_id)[0]["n"] for table in ("assessments", "assessments_input"))


def test_deleting_the_newest_brings_back_the_one_before(client, people):
    assert client.delete(f"/api/patient-assessments/{people['new']}").status_code == 200
    assert rows(people["new"]) == (0, 0) and rows(people["old"]) == (1, 1)
    history = client.get(f"/api/patient-assessments/history/{people['patient']}").json()["items"]
    assert [item["assessment_id"] for item in history] == [people["old"]]
    plan = client.get(f"/api/action-plans/assessment/{people['old']}").json()["action_plan"]
    assert plan["title"] == "Plan old" and [item["title"] for item in plan["items"]] == ["Action old"]
    assert client.get(f"/api/action-plans/assessment/{people['new']}").status_code == 404
    records = chatbot_records.Records(people["patient"])
    assert "7%" in answer("latest_risk", records, {}) and "Action old" in answer("plan", records, {})
    # The deleted check-in's plan is kept, only unlinked.
    assert sql("select assessment_id from public.action_plans where action_plan_id = %(id)s", id=people["new_plan"]) == [{"assessment_id": None}]


def test_deleting_an_older_one_leaves_the_newest_alone(client, people):
    assert client.delete(f"/api/patient-assessments/{people['old']}").status_code == 200
    assert "12%" in answer("latest_risk", chatbot_records.Records(people["patient"]), {})


def test_another_patients_check_in_is_not_touched(client, people):
    assert client.delete(f"/api/patient-assessments/{people['theirs']}").status_code == 404
    assert client.delete(f"/api/patient-assessments/{people['theirs']}?user_id={people['other']}").status_code == 403
    assert rows(people["theirs"]) == (1, 1)


def test_a_second_delete_is_not_found(client, people):
    assert [client.delete(f"/api/patient-assessments/{people['new']}").status_code for _ in range(2)] == [200, 404]


def test_a_failure_part_way_deletes_nothing(client, people):
    """The database refuses to remove the assessment itself: its answers must still be there."""
    sql("""create or replace function public.test_refuse_delete() returns trigger language plpgsql as $$ begin raise exception 'refused'; end $$; select 1 as ok""")
    sql("create trigger test_refuse after delete on public.assessments for each row execute function public.test_refuse_delete(); select 1 as ok")
    try:
        assert client.delete(f"/api/patient-assessments/{people['new']}").status_code == 500
        assert rows(people["new"]) == (1, 1)
    finally:
        sql("drop trigger test_refuse on public.assessments; select 1 as ok")


def test_the_answers_go_with_their_assessment(people):
    """The single delete relies on this rule in the schema (migration 003)."""
    rule = sql("select confdeltype::text as rule from pg_constraint where conrelid = 'public.assessments_input'::regclass and confrelid = 'public.assessments'::regclass")
    assert rule == [{"rule": "c"}]
    with pytest.raises(psycopg2.errors.ForeignKeyViolation):
        sql("insert into public.assessments_input (assessment_id) values (%(id)s) returning assessment_id", id=str(uuid4()))
