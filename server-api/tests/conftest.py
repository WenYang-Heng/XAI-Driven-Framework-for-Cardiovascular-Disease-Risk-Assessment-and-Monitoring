"""Shared fixtures: in-memory persistence, a fictional patient, and no real OpenAI calls.

Tests never touch the database or the OpenAI API. `OPENAI_API_KEY` is cleared before the app is imported so the
AI generator fails fast and the rule-based path runs, unless a test stubs the AI functions.
"""

import os
import sys
from pathlib import Path

import pytest

os.environ["OPENAI_API_KEY"] = ""
# Tests choose the plan generator themselves (plan_generator fixture); .env never picks it.
os.environ["ACTION_PLAN_GENERATOR"] = "legacy"
# The number check is off by default; ACTION_PLAN_V2_TESTS=true runs the whole suite with it on.
os.environ["ACTION_PLAN_V2_ENABLED"] = os.environ.get("ACTION_PLAN_V2_TESTS", "false")
os.environ.pop("ACTION_PLAN_AI_CACHE_DIR", None)
# The app's default models and settings, whatever .env says (load_dotenv never replaces a value that is set).
for _name in ("OPENAI_ACTION_PLAN_MODEL", "OPENAI_CHATBOT_MODEL"):
    os.environ[_name] = "gpt-6-luna"
for _name in ("OPENAI_ACTION_PLAN_REASONING_EFFORT", "OPENAI_CHATBOT_REASONING_EFFORT"):
    os.environ[_name] = ""
# Most patient tests describe the score card, which stays as a rollback. The Tehran tests (test_*tehran*) switch to the model in use.
os.environ["PATIENT_RISK_MODEL"] = "fasterrisk_score_card"
# Never the database in .env, under any of the names the app reads. Tests that use a disposable Postgres set DATABASE_URL themselves.
for _name in ("DATABASE_URL", "DB_USER", "DB_PASSWORD", "DB_HOST", "DB_PORT", "DB_NAME", "user", "password", "host", "port", "dbname"):
    os.environ[_name] = ""
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services import ai_events, ai_usage_limit, appointments, auth, storage  # noqa: E402

USER = "00000000-0000-0000-0000-00000000abcd"


def shap_factor(feature: str, label: str, importance: float) -> dict:
    return {
        "feature": feature,
        "user_friendly_label": label,
        "direction": "increased_risk",
        "importance": importance,
        "importance_percentage": round(importance * 100, 1),
    }


def make_assessment(risk_category: str = "moderate", top_factors: list[dict] | None = None, missing: list[str] | None = None) -> dict:
    return {
        "assessment_id": "a-1",
        "risk_score": 0.62,
        "risk_category": risk_category,
        "confidence_level": "high",
        "missing_inputs": missing or [],
        "explanation": {"xai": {"method": "SHAP", "top_factors": top_factors or []}} if top_factors is not None else None,
    }


# Fictional patient: smoker, BP 145/92, BMI ~31.8; SHAP ranks smoking > weight > BP.
DEFAULT_TOP_FACTORS = [
    shap_factor("smoke", "Smoking status", 0.4),
    shap_factor("age_years", "Age", 0.3),
    shap_factor("bmi", "Weight category / BMI", 0.2),
    shap_factor("ap_hi", "Blood Pressure", 0.1),
]
DEFAULT_INPUT = {"systolic_bp": 145, "diastolic_bp": 92, "smoking_status": "yes", "weight": 92, "height_cm": 170, "activity_level": "high"}


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "legacy_only: stubs the legacy whole-plan AI functions, so it runs for the legacy generator only"
    )


@pytest.fixture(params=["legacy", "slots"])
def plan_generator(request, monkeypatch):
    """Runs a test once per plan generator (ACTION_PLAN_GENERATOR). Tests marked legacy_only skip "slots": their
    slots equivalents are in test_action_plan_ai_slots.py."""
    if request.param == "slots" and request.node.get_closest_marker("legacy_only"):
        pytest.skip("stubs the legacy AI functions; slots equivalents are in test_action_plan_ai_slots.py")
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", request.param)
    return request.param


@pytest.fixture(autouse=True)
def in_memory_storage(monkeypatch, request):
    monkeypatch.setattr(storage, "database_enabled", lambda: False)
    monkeypatch.setattr(storage, "_supabase_enabled", lambda: False)
    if request.module.__name__ != "tests.test_appointments_api":
        # app.main loads .env, so the appointments service would otherwise see DATABASE_URL and use the real
        # database. Its own tests manage this themselves (and can run against a test Postgres).
        monkeypatch.setattr(appointments, "database_enabled", lambda: False)
        appointments.reset_memory()
    for rows in (storage._action_plans, storage._action_items, storage._plan_reviews, storage._item_feedback):
        rows.clear()
    storage._care_directives.clear()
    ai_usage_limit._uses.clear()
    ai_events.clear()
    yield


@pytest.fixture
def patient(monkeypatch):
    """Sets the assessment returned for assessment "a-1"; returns a setter to change it per test."""
    state = {"assessment": make_assessment(top_factors=DEFAULT_TOP_FACTORS), "input": dict(DEFAULT_INPUT)}
    monkeypatch.setattr(
        storage,
        "get_patient_assessment_with_input",
        lambda assessment_id, user_id: (state["assessment"], state["input"]) if assessment_id == "a-1" else None,
    )

    def set_patient(assessment: dict | None = None, assessment_input: dict | None = None):
        if assessment is not None:
            state["assessment"] = assessment
        if assessment_input is not None:
            state["input"] = assessment_input

    return set_patient


@pytest.fixture
def client(monkeypatch):
    """Signed in as the fictional patient USER (a fake token check; tests never call Supabase Auth)."""
    monkeypatch.setitem(app.dependency_overrides, auth.verified_actor, lambda: auth.Actor(USER, "GENERAL_USER"))
    return TestClient(app)


PREFS = {"time_per_day": "15-20", "main_barriers": ["busy"], "readiness": "somewhat_ready", "diets": []}


def template_goal(factor_key: str, pillar: str, inputs: dict | None = None, assessment: dict | None = None,
                  preferences: dict | None = None) -> dict:
    """The goal (target, sessions, days) of the rule template a stub AI item should match. Defaults to the default
    patient; the number check only allows the template's amounts and frequency."""
    from app.services.action_plan_constraints import build_constraints
    from app.services.action_plan_factors import ordered_factors
    from app.services.action_plan_fallback_service import fallback_item_for
    from app.services.action_plan_pillars import resolve_pillar

    inputs = inputs or DEFAULT_INPUT
    assessment = assessment or make_assessment()
    preferences = preferences or PREFS
    constraints = build_constraints(assessment, inputs, [factor.key for factor in ordered_factors(assessment, inputs)], preferences)
    template = fallback_item_for(factor_key, resolve_pillar(factor_key, pillar), assessment, inputs, preferences, constraints)
    return {key: template[key] for key in ("target", "sessions_per_week", "suggested_days")}


def generate(client, preferences: dict | None = None, regenerate: bool = True) -> dict:
    response = client.post(
        "/api/action-plans/generate",
        json={"assessment_id": "a-1", "user_id": USER, "regenerate": regenerate, "preferences": preferences or PREFS},
    )
    assert response.status_code == 200, response.text
    return response.json()["action_plan"]
