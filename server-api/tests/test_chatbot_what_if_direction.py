"""Whether a tried change is for the better or the worse (commit 3a.1). It is judged by what the patient told us, never by the
values the score puts in for a category or a missing answer; the coaching, the reasons and the AI's instructions all follow it."""

import asyncio
import json
from pathlib import Path

import pytest

from app.models import PatientAssessmentRequest, PatientSimulationRequest
from app.services import chatbot_what_if_view as view
from app.services import simulator
from app.services.chatbot_what_if import to_scenario
from tests.conftest import USER
from tests.test_chatbot_what_if_endpoint import ai, ask, fake_ml, history, history_item, signed_in  # noqa: F401 (fixtures)

DATA = json.loads((Path(__file__).parent / "worse_cases.json").read_text(encoding="utf-8"))
SAYS = {"helps": tuple(view.STILL_HELPS.values()), "not_harmless": (view.NOT_HARMLESS,), "neutral": ("It can still matter for your health.",)}
CATEGORY_BP = {"bp_input_type": "category", "bp_category": "well_above_normal", "systolic_bp": None, "diastolic_bp": None}
TARGET = "What if I reach my blood pressure target?"


def scored(case):
    baseline = PatientAssessmentRequest(user_id=USER, **{**DATA["patient"], **case["saved"]})
    scenario = to_scenario({case["lever"]: case["change"]}, baseline).scenario
    return baseline, scenario, asyncio.run(simulator.simulate(PatientSimulationRequest(baseline=baseline, scenario=scenario)))


def name(case):
    return f"{case['lever']} {case['saved']} -> {case['change']}"


@pytest.mark.parametrize("case", DATA["cases"], ids=name)
def test_a_change_is_judged_by_what_the_patient_entered(case, fake_ml):  # noqa: F811
    baseline, scenario, result = scored(case)
    assert (case["lever"] in view.worse_changes(baseline, scenario)) is case["worse"]
    reasons = " ".join(view.unchanged_reasons(result, baseline, scenario, False))
    said = [kind for kind, sentences in SAYS.items() if any(sentence in reasons for sentence in sentences)]
    assert said == ([case["says"]] if case["says"] else []), reasons


@pytest.mark.parametrize("saved,change,never", [
    (CATEGORY_BP, {"blood_pressure": {"target": True}}, "Your bottom number"),
    ({"diastolic_bp": None}, {"blood_pressure": {"systolic": 150.0, "diastolic": 95.0}}, "Your bottom number"),
    ({"cholesterol_input_type": "unknown", "total_cholesterol": None}, {"cholesterol": {"mgdl": 190.0}}, "Your cholesterol"),
    ({"glucose_category": "unknown"}, {"glucose": {"category": "normal"}}, "Your blood sugar"),
    ({"weight": None, "weight_category": "unsure"}, {"weight": {"kg": 60.0}}, "Your BMI"),
])
def test_the_reason_never_states_a_value_that_was_not_entered(saved, change, never, fake_ml):  # noqa: F811
    (lever, spec), = change.items()
    baseline, scenario, result = scored({"lever": lever, "saved": saved, "change": spec})
    reason, = view.unchanged_reasons(result, baseline, scenario, False)
    assert never not in reason and "This score only counts" in reason and "doesn't move the number" in reason


def test_a_target_from_a_category_is_a_goal_everywhere(signed_in, history, fake_ml, ai):  # noqa: F811
    history[0] = history_item(**CATEGORY_BP)
    first = ask(TARGET)
    second = ask("What if I also quit smoking?", what_if_levers=first["what_if"]["levers"])
    for body in (first, second):
        assert [change["worse"] for change in body["what_if"]["changes"]] == [False] * len(body["what_if"]["changes"])
        assert "harmless" not in body["reply"] and "already below 100" not in body["reply"]
    assert "NOT a goal" not in ai[-1]["what_if_block"] and "avoiding a rise" not in ai[-1]["message"]


def test_a_real_rise_is_still_no_goal_for_the_card_the_text_and_the_ai(signed_in, history, fake_ml, ai):  # noqa: F811
    history[0] = history_item(cholesterol_input_type="category", total_cholesterol=None, cholesterol_category="above_normal")
    body = ask("What if I quit smoking and my cholesterol is 250?")
    assert {change["lever"]: change["worse"] for change in body["what_if"]["changes"]} == {"smoking": False, "cholesterol": True}
    assert view.NOT_HARMLESS in body["reply"] and "NOT a goal" in ai[-1]["what_if_block"]
