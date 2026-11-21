import pytest

from app.services.action_plan_constraints import build_constraints, rules
from tests.conftest import make_assessment

PREFS = {"time_per_day": "15-20", "main_barriers": ["busy"], "readiness": "somewhat_ready", "diets": []}
NORMAL_BP = {"systolic_bp": 128, "diastolic_bp": 82}


def build(assessment=None, inputs=None, flagged=None, **prefs):
    return build_constraints(assessment or make_assessment(), inputs or NORMAL_BP, flagged or [], {**PREFS, **prefs})


def test_rules_file_has_a_source_for_every_rule_group():
    config = rules()
    exercise = config["exercise"]
    for key in ("weekly_target_source", "max_sessions_source", "max_minutes_source", "intensity_source"):
        assert exercise[key]
    assert exercise["restricted"]["source"] and exercise["no_exercise"]["source"] and exercise["screening"]["source"]
    assert config["diet"]["focus_source"] and config["habits"]["required_source"]


@pytest.mark.parametrize(("readiness", "sessions", "intensity"), [
    ("start_small", 3, "light_to_moderate"),
    ("somewhat_ready", 5, "moderate"),
    ("very_ready", 6, "moderate"),
])
def test_session_cap_and_intensity_follow_readiness(readiness, sessions, intensity):
    exercise = build(readiness=readiness).exercise
    assert exercise.max_sessions_per_week == sessions
    assert exercise.intensity == intensity
    assert "bpm" not in exercise.intensity_description.lower()


@pytest.mark.parametrize(("time_per_day", "minutes"), [("5-10", 10), ("15-20", 20), ("30+", 45)])
def test_minute_cap_follows_time_per_day(time_per_day, minutes):
    assert build(time_per_day=time_per_day).exercise.max_minutes_per_session == minutes


@pytest.mark.parametrize(("assessment", "inputs", "restricted", "reason"), [
    (make_assessment(risk_category="high"), NORMAL_BP, True, "high_estimated_risk"),
    (make_assessment(), {"systolic_bp": 180, "diastolic_bp": 100}, True, "very_high_blood_pressure"),
    (make_assessment(), {"systolic_bp": 150, "diastolic_bp": 110}, True, "very_high_blood_pressure"),
    (make_assessment(), {"systolic_bp": 179, "diastolic_bp": 109}, False, None),
    (make_assessment(), {}, False, None),
])
def test_restricted_exercise_triggers(assessment, inputs, restricted, reason):
    exercise = build(assessment, inputs).exercise
    assert exercise.restricted is restricted and exercise.restricted_reason == reason
    if restricted:
        assert exercise.intensity == "light"


def test_restricted_adds_doctor_requirement_and_reason_line():
    constraints = build(make_assessment(risk_category="high"), flagged=["high_risk"])
    assert constraints.habits.required == ["follow_up_visit", "discuss_activity_with_doctor"]
    assert constraints.habits.required_factor_keys == ["high_risk", "activity_safety"]
    assert constraints.why[0] == rules()["exercise"]["restricted_description"]


def test_very_high_bp_requires_an_urgent_doctor_habit_not_an_activity_question():
    constraints = build(make_assessment(risk_category="high"), {"systolic_bp": 185, "diastolic_bp": 100}, flagged=["high_risk"])
    assert constraints.exercise.allowed is False
    assert constraints.habits.required_factor_keys == ["bp_urgent", "high_risk"]
    assert constraints.why == [rules()["exercise"]["no_exercise_description"]]


def test_required_habits_follow_flagged_factors():
    constraints = build(flagged=["smoking", "blood_pressure", "cholesterol"])
    assert constraints.habits.required == ["quit_smoking_support", "home_bp_check"]


@pytest.mark.parametrize(("diets", "must_include", "must_exclude"), [
    (["halal"], {"pork", "babi", "arak", "lard"}, {"chicken", "ayam"}),
    (["vegetarian"], {"chicken", "ayam", "ikan bilis", "belacan", "udang"}, {"arak"}),
    (["halal", "vegetarian"], {"pork", "arak", "chicken", "ikan"}, set()),
    ([], set(), {"pork", "chicken"}),
])
def test_forbidden_terms_follow_diets(diets, must_include, must_exclude):
    terms = set(build(diets=diets).diet.forbidden_terms)
    assert must_include <= terms
    assert not (must_exclude & terms)


def test_diet_focus_follows_flagged_factors():
    assert build(flagged=["blood_pressure", "glucose", "smoking"]).diet.focus == ["sodium", "added sugar"]


def test_start_small_is_one_item_per_pillar():
    assert build(readiness="start_small").items_per_pillar == 1
    assert build().max_items == 6
