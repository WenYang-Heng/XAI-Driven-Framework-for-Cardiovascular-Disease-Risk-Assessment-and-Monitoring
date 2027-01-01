"""The plan does not ask again about heart disease or stroke: the check-in already has the answer (GP feedback, January 2027)."""

import pytest

from app.services.action_plan_constraints import build_constraints, with_check_in_history
from tests.conftest import PREFS

NO_TO_ALL = {"chest_pain": False, "fainting": False, "breathlessness": False, "palpitations": False, "heart_disease_or_stroke": False, "advised_no_exercise": False}


@pytest.mark.parametrize("heart,stroke,sent,expected", [
    ("yes", "no", False, True), ("no", "yes", False, True), ("no", "no", True, False), ("no", "no", False, False),
    (None, None, True, True), (None, None, False, False),  # an older check-in: what the form sent stays
    ("yes", None, False, True), ("no", None, True, True),
])
def test_the_check_in_decides(heart, stroke, sent, expected):
    answers = {**PREFS, "screening": {**NO_TO_ALL, "heart_disease_or_stroke": sent}}
    found = with_check_in_history(answers, {"earlier_heart_disease": heart, "earlier_stroke": stroke})
    assert found["screening"] == {**NO_TO_ALL, "heart_disease_or_stroke": expected}
    assert answers["screening"]["heart_disease_or_stroke"] is sent  # the caller's answers are not changed


def test_an_earlier_stroke_keeps_activity_light_even_if_the_form_said_no():
    inputs = {"systolic_bp": 124, "diastolic_bp": 78, "earlier_heart_disease": "no", "earlier_stroke": "yes"}
    limits = build_constraints({"risk_category": "low"}, inputs, [], with_check_in_history({**PREFS, "screening": NO_TO_ALL}, inputs))
    assert limits.exercise.restricted and limits.exercise.screening_flags == ["heart_disease_or_stroke"]


def test_plans_without_safety_answers():
    clear, earlier = {"earlier_heart_disease": "no", "earlier_stroke": "no"}, {"earlier_heart_disease": "yes", "earlier_stroke": "no"}
    assert with_check_in_history(None, clear) is None and with_check_in_history(None, {}) is None
    assert with_check_in_history(None, earlier) == {"screening": {"heart_disease_or_stroke": True}}
