"""Plan composition with constraints: required habits, restricted exercise, caps, and a grid of patients."""

import itertools

import pytest

from app.models import ActionPlanPayload
from app.services import action_plan_ai_service
from app.services.action_plan_constraints import build_constraints
from app.services.action_plan_factors import ordered_factors
from app.services.action_plan_pillars import PILLARS
from app.services.action_plan_grounding import v2_enabled
from app.services.action_plan_quality import review_item
from tests.conftest import DEFAULT_INPUT, DEFAULT_TOP_FACTORS, PREFS, generate, make_assessment, template_goal
from tests.test_api_action_plans import ai_item

VERY_HIGH_BP = {"systolic_bp": 185, "diastolic_bp": 112, "smoking_status": "no", "activity_level": "low", "weight": 70, "height_cm": 170}
# Restricted (light activity) because the estimate is high; blood pressure below the no-exercise threshold.
HIGH_RISK_INPUT = {"systolic_bp": 150, "diastolic_bp": 95, "smoking_status": "no", "activity_level": "low", "weight": 70, "height_cm": 170}


def constraint_issues(plan, assessment, inputs, prefs):
    """Every item must pass the constraint checks (numbers are vetted template text, so not re-checked)."""
    flagged = [factor.key for factor in ordered_factors(assessment, inputs)]
    constraints = build_constraints(assessment, inputs, flagged, prefs)
    problems = []
    for item in plan["items"]:
        candidate = {**item, "target": item["goal"]["target"], "sessions_per_week": item["goal"]["sessions_per_week"]}
        issues = [issue for issue in review_item(candidate, set(), constraints) if issue.code != "unsupported_figure"]
        problems += [(item["title"], issue.code, issue.detail) for issue in issues]
    return problems


def test_restricted_plan_has_light_exercise_and_a_doctor_question(client, patient):
    assessment = make_assessment(risk_category="high", top_factors=[])
    patient(assessment, HIGH_RISK_INPUT)
    plan = generate(client)
    assert plan["constraints"]["exercise"]["restricted"] is True and plan["constraints"]["exercise"]["allowed"] is True
    keys = [item["factor_key"] for item in plan["items"]]
    assert "activity_safety" in keys
    exercise = [item for item in plan["items"] if item["pillar"] == "exercise"]
    assert exercise and all("easy" in item["goal"]["target"] for item in exercise)
    assert constraint_issues(plan, assessment, HIGH_RISK_INPUT, PREFS) == []


def test_restricted_start_small_puts_the_question_on_the_habits_item(client, patient):
    patient(make_assessment(risk_category="high", top_factors=[]), HIGH_RISK_INPUT)
    plan = generate(client, {**PREFS, "readiness": "start_small"})
    assert len(plan["items"]) == 3
    habits = next(item for item in plan["items"] if item["pillar"] == "habits")
    assert habits["factor_key"] == "high_risk"
    assert habits["specific_examples"][0] == "Ask your doctor which activities are safe for you"


def test_required_habits_are_always_present(client, patient):
    patient(make_assessment(risk_category="high", top_factors=[]),
            {"systolic_bp": 150, "diastolic_bp": 95, "smoking_status": "yes", "activity_level": "high"})
    plan = generate(client)
    habits = {item["factor_key"] for item in plan["items"] if item["pillar"] == "habits"}
    assert {"high_risk", "activity_safety", "blood_pressure", "smoking"} <= habits
    assert len(plan["items"]) <= 6


def test_ai_items_breaking_constraints_are_rewritten_or_replaced(client, patient, monkeypatch):
    monkeypatch.setattr(action_plan_ai_service, "openai_available", lambda: True)
    prefs = {**PREFS, "time_per_day": "15-20", "readiness": "start_small", "diets": ["vegetarian"]}
    items = [
        ai_item("smoking", "habits", "Quit smoking", **template_goal("smoking", "habits", preferences=prefs)),
        ai_item("weight", "exercise", "Long walks", target="45-minute walk", sessions_per_week=6,
                suggested_days=["monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]),
        ai_item("weight", "diet", "Chicken swaps", specific_examples=["Grilled chicken instead of fried"]),
    ]
    monkeypatch.setattr(action_plan_ai_service, "generate_ai_action_plan",
                        lambda a, i, p, c=None: (ActionPlanPayload(title="t", summary="s", disclaimer="d", items=items), {"145", "92"}))

    def rewrite(assessment, assessment_input, current, others, preferences, feedback=None, constraints=None):
        raise RuntimeError("AI down")

    monkeypatch.setattr(action_plan_ai_service, "generate_ai_alternative_item", rewrite)
    plan = generate(client, prefs)
    replaced = {entry["title"]: entry for entry in plan["quality"]["replaced"]}
    assert set(replaced) == {"Long walks", "Chicken swaps"}
    assert any("session_cap" in issue for issue in replaced["Long walks"]["issues"])
    assert any("forbidden_food" in issue for issue in replaced["Chicken swaps"]["issues"])
    assert constraint_issues(plan, make_assessment(top_factors=DEFAULT_TOP_FACTORS), DEFAULT_INPUT, prefs) == []


def test_ai_doctor_question_filed_under_activity_is_relabelled(client, patient, monkeypatch):
    patient(make_assessment(risk_category="high", top_factors=[]), HIGH_RISK_INPUT)
    monkeypatch.setattr(action_plan_ai_service, "openai_available", lambda: True)
    items = [
        ai_item("blood_pressure", "habits", "Check BP at home", target="2 home BP readings", sessions_per_week=2,
                suggested_days=["monday", "thursday"]),
        ai_item("activity", "exercise", "Easy walks", target="10-minute easy walk"),
        ai_item("blood_pressure", "diet", "Less salt", target="1 lower-salt meal"),
        ai_item("activity", "habits", "Discuss Activity Safety with Doctor", target="Doctor visit", sessions_per_week=1,
                suggested_days=[]),
    ]
    monkeypatch.setattr(action_plan_ai_service, "generate_ai_action_plan",
                        lambda a, i, p, c=None: (ActionPlanPayload(title="t", summary="s", disclaimer="d", items=items), {"150", "95"}))
    plan = generate(client)
    question = [item for item in plan["items"] if item["factor_key"] == "activity_safety"]
    assert len(question) == 1  # relabelled, not duplicated by the required-habit template
    assert question[0]["title"] == "Discuss Activity Safety with Doctor" and question[0]["pillar"] == "habits"


def test_ai_schema_offers_activity_safety_only_when_restricted():
    from app.services.action_plan_ai_service import _factor_keys

    restricted = build_constraints(make_assessment(risk_category="high"), HIGH_RISK_INPUT, ["high_risk"], PREFS)
    normal = build_constraints(make_assessment(), DEFAULT_INPUT, [], PREFS)
    factors = ordered_factors(make_assessment(), DEFAULT_INPUT)
    assert "activity_safety" in _factor_keys(factors, restricted)
    assert "activity_safety" not in _factor_keys(factors, normal)


MODES = {
    "normal": (make_assessment(top_factors=DEFAULT_TOP_FACTORS), DEFAULT_INPUT),
    "restricted": (make_assessment(risk_category="high", top_factors=DEFAULT_TOP_FACTORS), DEFAULT_INPUT),
    "no_exercise": (make_assessment(top_factors=DEFAULT_TOP_FACTORS), VERY_HIGH_BP),
}
GRID = list(itertools.product(
    list(MODES),
    [[], ["halal"], ["vegetarian"], ["halal", "vegetarian"]],
    ["5-10", "15-20", "30+"],
    ["start_small", "somewhat_ready", "very_ready"],
))


@pytest.mark.parametrize(("mode", "diets", "time_per_day", "readiness"), GRID)
def test_fallback_plans_respect_constraints_for_every_combination(client, patient, mode, diets, time_per_day, readiness):
    assessment, inputs = MODES[mode]
    patient(assessment, inputs)
    prefs = {"time_per_day": time_per_day, "main_barriers": ["busy"], "readiness": readiness, "diets": diets}
    plan = generate(client, prefs)
    pillars = set(PILLARS) - ({"exercise"} if mode == "no_exercise" else set())
    assert {item["pillar"] for item in plan["items"]} == pillars
    assert constraint_issues(plan, assessment, inputs, prefs) == []
    if readiness == "start_small" and v2_enabled():
        # V2: up to 3 actions, every required habit kept as its own card or packed into another (allocation).
        assert len(plan["items"]) <= 3
        assert not plan["generation_metadata"]["allocation"]["missed_drivers"] or mode == "no_exercise"
    elif readiness == "start_small":
        assert len(plan["items"]) == len(pillars)
