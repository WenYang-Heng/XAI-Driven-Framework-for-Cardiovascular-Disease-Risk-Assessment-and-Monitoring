"""Phase 1: pre-exercise screening, the very-high-BP "no exercise" rule, and its exception to "every area"."""

import pytest

from app.services.action_plan_constraints import build_constraints, rules
from app.services.action_plan_pillars import compose_plan
from app.services.action_plan_quality import review_item
from tests.conftest import DEFAULT_INPUT, DEFAULT_TOP_FACTORS, PREFS, USER, generate, make_assessment

QUESTIONS = rules()["exercise"]["screening"]["questions"]
NO = {key: False for key in QUESTIONS}
CALM_INPUT = {"systolic_bp": 128, "diastolic_bp": 80, "smoking_status": "no", "activity_level": "low", "weight": 70, "height_cm": 170}


def screened(**answers):
    return {**PREFS, "screening": {**NO, **answers}}


# ---------- Screening answers ----------


@pytest.mark.parametrize("question", [key for key in QUESTIONS if key not in rules()["exercise"]["screening"]["stop_exercise"]])  # the others: test_warning_signs
def test_each_yes_answer_restricts_exercise_and_flags_the_plan(client, patient, question):
    patient(make_assessment(top_factors=[]), CALM_INPUT)
    plan = generate(client, screened(**{question: True}))
    exercise = plan["constraints"]["exercise"]
    assert exercise["restricted"] is True and exercise["allowed"] is True
    assert exercise["restricted_reason"] == "screening_answer" and exercise["screening_flags"] == [question]
    assert plan["constraints"]["why"][0] == rules()["exercise"]["screening_description"]
    assert any(item["factor_key"] == "activity_safety" for item in plan["items"])
    assert all("easy" in item["goal"]["target"] for item in plan["items"] if item["pillar"] == "exercise")
    assert plan["preferences"]["screening"][question] is True  # saved with the plan's answers


def test_all_no_answers_leave_exercise_open(client, patient):
    patient(make_assessment(top_factors=[]), CALM_INPUT)
    exercise = generate(client, screened())["constraints"]["exercise"]
    assert exercise["restricted"] is False and exercise["screening_flags"] == []


def test_plans_saved_without_screening_still_load(client, patient):
    plan = generate(client, PREFS)  # no screening key, like older plans
    loaded = client.get(f"/api/action-plans/assessment/a-1?user_id={USER}").json()["action_plan"]
    assert loaded["preferences"]["screening"] is None and loaded["items"] == plan["items"]


# ---------- Very high blood pressure ----------


@pytest.mark.parametrize(("systolic", "diastolic", "allowed"), [
    (179, 109, True),
    (180, 109, False),
    (179, 110, False),
    (180, 110, False),
])
def test_no_exercise_threshold_edges(systolic, diastolic, allowed):
    constraints = build_constraints(make_assessment(), {"systolic_bp": systolic, "diastolic_bp": diastolic}, [], PREFS)
    assert constraints.exercise.allowed is allowed
    assert ("bp_urgent" in constraints.habits.required_factor_keys) is (not allowed)


@pytest.mark.parametrize(("systolic", "diastolic"), [(180, 110), (185, 95)])
def test_very_high_bp_plan_has_no_exercise_and_an_urgent_doctor_action(client, patient, systolic, diastolic):
    inputs = {**DEFAULT_INPUT, "systolic_bp": systolic, "diastolic_bp": diastolic, "activity_level": "low"}
    patient(make_assessment(top_factors=DEFAULT_TOP_FACTORS), inputs)
    plan = generate(client)
    pillars = [item["pillar"] for item in plan["items"]]
    assert "exercise" not in pillars and {"diet", "habits"} <= set(pillars)
    first = plan["items"][0]
    assert first["factor_key"] == "bp_urgent" and first["priority"] == "high" and first["pillar"] == "habits"
    assert "doctor" in first["title"].lower()
    assert plan["constraints"]["exercise"]["allowed"] is False


def test_179_109_still_gets_an_exercise_action(client, patient):
    patient(make_assessment(top_factors=DEFAULT_TOP_FACTORS), {**DEFAULT_INPUT, "systolic_bp": 179, "diastolic_bp": 109})
    plan = generate(client)
    assert any(item["pillar"] == "exercise" for item in plan["items"])
    assert all(item["factor_key"] != "bp_urgent" for item in plan["items"])


def test_ai_exercise_items_are_dropped_when_exercise_is_off(client, patient, monkeypatch):
    from app.models import ActionPlanPayload
    from app.services import action_plan_ai_service
    from tests.test_api_action_plans import ai_item

    patient(make_assessment(top_factors=[]), {**CALM_INPUT, "systolic_bp": 190, "diastolic_bp": 100})
    monkeypatch.setattr(action_plan_ai_service, "openai_available", lambda: True)
    items = [ai_item("activity", "exercise", "Brisk walks"), ai_item("blood_pressure", "diet", "Less salt", target="1 lower-salt meal")]
    monkeypatch.setattr(action_plan_ai_service, "generate_ai_action_plan",
                        lambda a, i, p, c=None: (ActionPlanPayload(title="t", summary="s", disclaimer="d", items=items), {"190", "100"}))
    plan = generate(client)
    assert plan["quality"]["removed"] == [{"title": "Brisk walks", "reason": "exercise_not_allowed"}]
    assert all(item["pillar"] != "exercise" for item in plan["items"])


def test_quality_rejects_activity_instructions_when_exercise_is_off():
    constraints = build_constraints(make_assessment(), {"systolic_bp": 182, "diastolic_bp": 90}, [], PREFS)
    habit = {"title": "Move more", "pillar": "habits", "reason": "ok", "next_step": "Walk after dinner", "target": "10-minute walk"}
    assert "exercise_not_allowed" in {issue.code for issue in review_item(habit, set(), constraints)}
    ok = {**habit, "next_step": "Book a blood pressure check", "target": "See a doctor"}
    assert review_item(ok, set(), constraints) == []


# ---------- "Every area" rule and its exception ----------


def _item(pillar, key="general", title=None):
    return {"title": title or f"{pillar} item", "pillar": pillar, "factor_key": key}


def test_every_open_area_is_topped_up_but_a_closed_one_stays_empty():
    def top_up(pillar):
        return _item(pillar, title=f"{pillar} template")

    items = [_item("diet", "blood_pressure"), _item("exercise", "activity")]
    normal = compose_plan(items, {}, start_small=False, top_up=top_up)
    assert {item["pillar"] for item in normal} == {"exercise", "diet", "habits"}

    closed = compose_plan(items, {}, start_small=False, top_up=top_up, closed_pillars={"exercise"})
    assert {item["pillar"] for item in closed} == {"diet", "habits"}


def test_removing_the_only_diet_action_is_still_blocked_when_exercise_is_empty(client, patient):
    patient(make_assessment(top_factors=[]), {**CALM_INPUT, "systolic_bp": 190, "diastolic_bp": 100})
    plan = generate(client, {**PREFS, "readiness": "start_small"})
    diet = next(item for item in plan["items"] if item["pillar"] == "diet")
    response = client.delete(f"/api/action-plans/{plan['action_plan_id']}/items/{diet['action_item_id']}?user_id={USER}")
    assert response.status_code == 409
