"""Chest pain, fainting, unexplained breathlessness, or a doctor's advice to avoid exercise: no exercise in the plan until a doctor has
seen the patient (owner's decision, January 2027; cautious because no clinician has confirmed that light activity is safe)."""

import re

import pytest

from app.services.action_plan_constraints import build_constraints, rules
from app.services.chatbot_lookups import safety_text
from app.services.chatbot_records import Limits
from tests.conftest import DEFAULT_INPUT, PREFS, USER, make_assessment
from types import SimpleNamespace

KEYS = ("chest_pain", "fainting", "breathlessness", "palpitations", "heart_disease_or_stroke", "advised_no_exercise")
STOPS = ("chest_pain", "fainting", "breathlessness", "advised_no_exercise")
EXERCISE = re.compile(r"\b(?:walk\w*|jog\w*|run(?:ning)?|stairs|stretch\w*|workouts?|strength|active minutes|push-ups?)\b", re.IGNORECASE)


def answers(*yes, **more):
    return {**PREFS, **more, "screening": {key: key in yes for key in KEYS}}


def limits(*yes, risk="low", inputs=None, directive=None):
    return build_constraints(make_assessment(risk), inputs or {"systolic_bp": 124, "diastolic_bp": 78}, [], answers(*yes), directive)


def make(client, preferences):
    response = client.post("/api/action-plans/generate", json={"assessment_id": "a-1", "user_id": USER, "regenerate": True, "preferences": preferences})
    assert response.status_code == 200, response.text
    return response.json()["action_plan"]


def test_the_rules_file_lists_the_four():
    assert set(rules()["exercise"]["screening"]["stop_exercise"]) == set(STOPS)


@pytest.mark.parametrize("key", STOPS)
@pytest.mark.parametrize("risk", ["low", "high"])
def test_a_warning_sign_stops_exercise(key, risk):
    found = limits(key, risk=risk)
    assert not found.exercise.allowed and found.exercise.restricted_reason == "warning_sign" and "activity_safety" in found.habits.required_factor_keys
    assert any("see a doctor" in line.lower() for line in found.why) and not any("light" in line.lower() for line in found.why)


@pytest.mark.parametrize("key", ["palpitations", "heart_disease_or_stroke"])
def test_the_other_answers_still_keep_activity_light(key):
    found = limits(key)
    assert found.exercise.allowed and found.exercise.restricted and found.exercise.restricted_reason == "screening_answer"


def test_a_warning_sign_wins_over_a_lighter_answer_and_a_very_high_reading_over_both():
    assert limits("palpitations", "chest_pain").exercise.restricted_reason == "warning_sign"
    assert limits("chest_pain", inputs={"systolic_bp": 190, "diastolic_bp": 100}).exercise.restricted_reason == "very_high_blood_pressure"


@pytest.mark.parametrize("readiness", ["start_small", "somewhat_ready", "very_ready"])
@pytest.mark.parametrize("key", STOPS)
def test_the_plan_has_no_exercise_and_says_to_see_a_doctor_first(key, readiness, client, patient):
    plan = make(client, answers(key, readiness=readiness))
    assert not [item for item in plan["items"] if item["pillar"] == "exercise"]
    first = plan["items"][0]
    assert first["factor_key"] == "activity_safety" and first["title"] == "See a doctor before you exercise"
    shown = " ".join(f"{i['title']} {i['reason']} {i['next_step']} {' '.join(i['specific_examples'])} {i['goal']['target']}" for i in plan["items"][1:])
    assert not EXERCISE.search(shown), EXERCISE.search(shown)


def test_an_answer_the_doctor_has_seen_no_longer_stops_exercise():
    from app.services.action_plan_directives import CareDirective
    directive = CareDirective(acknowledged_safety_flags=["chest_pain"], exercise_clearance="light")
    found = limits("chest_pain", directive=directive)
    assert found.exercise.allowed and found.exercise.restricted_reason == "doctor_instruction"


def test_the_chat_says_the_same():
    text = safety_text(Limits(exercise="off", reason="warning_sign"))
    assert "see a doctor" in text.lower() and "couldn't check" not in text
