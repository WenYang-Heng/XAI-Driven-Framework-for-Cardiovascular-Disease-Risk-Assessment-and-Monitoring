"""Phase 4: reassessment timing, AI reproducibility, and the removed check-in code."""

from datetime import date
from pathlib import Path

import pytest

from app.services import action_plan_ai_service, action_plan_service
from app.services.action_plan_constraints import rules
from tests.conftest import DEFAULT_INPUT, DEFAULT_TOP_FACTORS, PREFS, USER, generate, make_assessment


# ---------- Reassessment by risk tier ----------


@pytest.mark.parametrize("tier", ["low", "moderate", "high"])
def test_reassessment_interval_follows_the_risk_tier(client, patient, tier):
    patient(make_assessment(risk_category=tier, top_factors=DEFAULT_TOP_FACTORS), DEFAULT_INPUT)
    plan = generate(client)
    months = rules()["reassessment"]["interval_months"][tier]
    assert plan["reassessment"]["interval_months"] == months and plan["reassessment"]["risk_category"] == tier
    created = date.fromisoformat(plan["created_at"][:10])
    due = date.fromisoformat(plan["reassessment"]["due_date"])
    assert (due.year - created.year) * 12 + due.month - created.month == months


def test_month_arithmetic_handles_short_months():
    assert action_plan_service._add_months(date(2026, 8, 31), 6) == date(2027, 2, 28)
    assert action_plan_service._add_months(date(2026, 11, 21), 3) == date(2027, 2, 21)


def test_plans_without_a_saved_tier_have_no_reassessment(client, patient):
    from app.services import storage

    plan = generate(client)
    stored = next(row for row in storage._action_plans if row["action_plan_id"] == plan["action_plan_id"])
    stored["generation_metadata"].pop("risk_category")
    loaded = client.get(f"/api/action-plans/assessment/a-1?user_id={USER}").json()["action_plan"]
    assert loaded["reassessment"] is None


# ---------- AI reproducibility ----------


def test_prompt_version_model_and_temperature_are_saved(client, patient, monkeypatch):
    monkeypatch.setenv("OPENAI_ACTION_PLAN_MODEL", "gpt-4.1-mini")  # a model that takes a temperature
    from app.models import ActionPlanPayload
    from tests.test_api_action_plans import ai_item

    monkeypatch.setattr(action_plan_ai_service, "openai_available", lambda: True)
    items = [ai_item("smoking", "habits", "Quit"), ai_item("weight", "diet", "Portions"), ai_item("weight", "exercise", "Walk")]
    monkeypatch.setattr(action_plan_ai_service, "generate_ai_action_plan",
                        lambda a, i, p, c=None: (ActionPlanPayload(title="t", summary="s", disclaimer="d", items=items), {"145", "92"}))
    plan = generate(client)
    settings = plan["generation"]
    assert settings["prompt_version"].startswith(action_plan_ai_service.PROMPT_VERSION + "+")
    assert settings["ai_model"] == action_plan_ai_service.action_plan_model()
    assert settings["temperature"] <= 0.3


def test_fallback_plans_record_no_ai_model(client, patient):
    assert generate(client)["generation"]["ai_model"] is None


def test_ai_calls_use_a_low_temperature(monkeypatch):
    monkeypatch.setenv("OPENAI_ACTION_PLAN_MODEL", "gpt-4.1-mini")  # a model that takes a temperature
    calls = []

    class FakeResponses:
        def create(self, **kwargs):
            calls.append(kwargs)
            raise RuntimeError("stop after capturing the request")

    class FakeClient:
        responses = FakeResponses()

    monkeypatch.setattr(action_plan_ai_service, "_client", lambda: FakeClient())
    monkeypatch.setattr(action_plan_ai_service, "_guideline_excerpts", lambda factors: [])
    with pytest.raises(RuntimeError):
        action_plan_ai_service.generate_ai_action_plan(make_assessment(), DEFAULT_INPUT, PREFS, None)
    assert calls[0]["temperature"] == action_plan_ai_service.temperature() <= 0.3


# ---------- Quality report counts (used by scripts/eval_action_plans.py) ----------


def test_quality_report_counts_checks(client, patient, monkeypatch):
    from app.models import ActionPlanPayload
    from tests.test_api_action_plans import ai_item

    monkeypatch.setattr(action_plan_ai_service, "openai_available", lambda: True)
    items = [ai_item("smoking", "habits", "Quit", next_step="Ask about statins"), ai_item("weight", "diet", "Portions"),
             ai_item("weight", "exercise", "Walk")]
    monkeypatch.setattr(action_plan_ai_service, "generate_ai_action_plan",
                        lambda a, i, p, c=None: (ActionPlanPayload(title="t", summary="s", disclaimer="d", items=items), {"145", "92"}))
    monkeypatch.setattr(action_plan_ai_service, "generate_ai_alternative_item", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    quality = generate(client)["quality"]
    assert quality["items_checked"] == 3 and quality["issue_counts"].get("medication") == 1


# ---------- Dead code removed ----------


def test_check_in_endpoints_are_gone(client, patient):
    plan = generate(client)
    item_id = plan["items"][0]["action_item_id"]
    response = client.post(f"/api/action-plans/{plan['action_plan_id']}/items/{item_id}/checkins", json={"user_id": USER, "check_date": "2026-11-21"})
    assert response.status_code in (404, 405)
    assert "checkins" not in plan["items"][0]


def test_patient_migration_drops_the_unused_tables_and_never_creates_them():
    migrations = Path(__file__).resolve().parents[2] / "supabase" / "migrations"
    sql = (migrations / "015_patient_engagement.sql").read_text(encoding="utf-8")
    assert "drop table if exists public.action_item_checkins" in sql
    assert "drop table if exists public.action_plan_week_reviews" in sql
    assert "create table if not exists public.action_item_checkins" not in sql
    assert "create table if not exists public.action_plan_week_reviews" not in sql


@pytest.mark.parametrize("generator", ["legacy", "slots"])
def test_gpt5_mini_requests_send_a_reasoning_effort_and_no_temperature(monkeypatch, generator):
    calls = []

    class FakeResponses:
        def create(self, **kwargs):
            calls.append(kwargs)
            raise RuntimeError("stop after capturing the request")

    class FakeClient:
        responses = FakeResponses()

    monkeypatch.setenv("OPENAI_ACTION_PLAN_MODEL", "gpt-5-mini")
    monkeypatch.delenv("OPENAI_ACTION_PLAN_REASONING_EFFORT", raising=False)
    monkeypatch.setattr(action_plan_ai_service, "_client", lambda: FakeClient())
    monkeypatch.setattr(action_plan_ai_service, "_guideline_excerpts", lambda factors: [])
    with pytest.raises(RuntimeError):
        if generator == "legacy":
            action_plan_ai_service.generate_ai_action_plan(make_assessment(), DEFAULT_INPUT, PREFS, None)
        else:
            request = action_plan_ai_service._slot_request({"slots": []})
            action_plan_ai_service._create(**request)
    assert "temperature" not in calls[0]
    assert calls[0]["reasoning"] == {"effort": "minimal"} and calls[0]["model"] == "gpt-5-mini"
