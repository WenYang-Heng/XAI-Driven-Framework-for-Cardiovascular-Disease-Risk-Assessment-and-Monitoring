"""What actually leaves for OpenAI when a plan is made, made again, reviewed or swapped: the whole request, captured at the client.

The planner may use the health history; the writer gets only what to work on. No network: the client records and answers.
"""

import asyncio
import json
import re
from types import SimpleNamespace

import pytest

from app.models import PatientCheckInRequest
from app.services import action_plan_ai_service as ai
from app.services import action_plan_service, patient_risk, score_card, storage
from app.services.action_plan_factors import flagged_factors
from tests.conftest import PREFS, USER
from tests.test_action_plan_ai_slots import SlotAI, no_search
from tests.test_chatbot_what_if_endpoint import INTAKE, history_item
from tests.test_patient_tehran import ANSWERS as FORM
from tests.test_simulator import card

HISTORY = re.compile(r"stroke|heart (?:disease|condition|attack)|diabet|diagnos|medic|tablet|_heart_|chest_pain|hdl|confidence", re.IGNORECASE)
READINGS = ("129.7", "7.2 mmol", "42.5", "1.1 mmol")
PEOPLE = {
    "stroke": {"earlier_stroke": "yes"}, "heart_disease": {"earlier_heart_disease": "yes"}, "diabetes": {"diabetes_history": "yes"},
    "medicine": {"bp_medication": "yes", "systolic_bp": 122, "diastolic_bp": 76}, "medicine_and_high": {"bp_medication": "yes"},
    "everything": {"earlier_stroke": "yes", "earlier_heart_disease": "yes", "diabetes_history": "yes", "bp_medication": "yes"}, "young_diabetes": {"age": 25, "diabetes_history": "yes"},
}


def tehran(**changes):
    form = PatientCheckInRequest(**{**FORM, "fasting_glucose": 129.7, **changes})
    effects = [{"factor": name, "value": value} for name, value in (("smoking", 0.09), ("glucose", 0.05), ("blood_pressure", 0.04), ("cholesterol", 0.02), ("hdl", 0.01))]
    values = patient_risk.features(form)
    applies = form.age >= 30 and "yes" not in (form.earlier_stroke, form.earlier_heart_disease)
    result = {"risk_score": 0.3, "risk_level": "high", "model_version": "v", "peers": {"typical_risk": 0.2, "effects": effects}} if applies else None
    prediction = patient_risk._prediction(values, result).model_dump()
    return ({"assessment_id": "a-1", "user_id": USER, "risk_score": prediction["risk_score"], "risk_category": prediction["risk_level"],
             **{key: prediction[key] for key in ("confidence_level", "prediction_method", "missing_inputs", "explanation")}}, patient_risk.to_save(form))


def old_card():
    from app.models import PatientAssessmentRequest
    request = PatientAssessmentRequest(user_id=USER, **{**INTAKE, "diabetes_history": "yes", "glucose_category": "well_above_normal", "diagnosed_hypertension": "yes"})
    inputs, missing = score_card.card_inputs(request)
    prediction = score_card.build_prediction(request, card(inputs), missing).model_dump()
    return ({**history_item(), "assessment_id": "a-1", "explanation": prediction["explanation"], "risk_score": prediction["risk_score"], "risk_category": prediction["risk_level"]}, request.model_dump())


CASES = {**{name: (lambda changes=changes: tehran(**changes)) for name, changes in PEOPLE.items()}, "older_card": old_card}


class Recorder(SlotAI):
    """Keeps every request. The older generator's calls are kept too, then fail, so its templates are used."""

    def create(self, **request):
        if "slots" in json.loads(request["input"][1]["content"]) and request["text"]["format"]["name"] == "action_slots":
            return super().create(**request)
        self.requests.append(request)
        raise TimeoutError("recorded")


@pytest.fixture
def sent(monkeypatch):
    recorder = Recorder()
    monkeypatch.setattr(ai, "_client", lambda **_options: recorder)
    monkeypatch.setattr(ai, "_search_guidelines", no_search)
    return recorder


def patient_part(request) -> str:
    """Everything about the patient in one request. Guideline text and the fixed instructions are the same for everyone."""
    def without_guidelines(value):
        if isinstance(value, dict):
            return {key: without_guidelines(item) for key, item in value.items() if key != "guideline_excerpts"}
        if isinstance(value, str) and value.startswith("medication: mentions"):
            return ""  # quotes the AI's own refused text ("take your statin"), not the patient
        return [without_guidelines(item) for item in value] if isinstance(value, list) else value

    return json.dumps(without_guidelines(json.loads(request["input"][1]["content"])), ensure_ascii=False)


def assert_private(recorder):
    assert recorder.requests
    for request in recorder.requests:
        text = patient_part(request)
        found = [text[max(0, match.start() - 60):match.end() + 30] for match in HISTORY.finditer(text)]
        assert not found, found[:4]
        assert not [reading for reading in READINGS if reading in text]


def make(preferences=None, regenerate=True):
    return asyncio.run(action_plan_service.generate_action_plan("a-1", USER, regenerate=regenerate, preferences={**PREFS, **(preferences or {})}))


@pytest.mark.parametrize("v2", ["false", "true"])
@pytest.mark.parametrize("generator", ["legacy", "slots"])
@pytest.mark.parametrize("person", CASES)
def test_no_request_carries_the_health_history(sent, monkeypatch, person, generator, v2):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", generator)
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", v2)
    row = CASES[person]()
    monkeypatch.setattr(storage, "get_patient_assessment_with_input", lambda *_args: row)
    sent.unsafe = {"slot_1", "slot_2"}  # refused text is sent back to be rewritten
    plan = make()
    make()  # "New plan": the saved goals and steps go along
    for item in plan["items"]:
        if not item.get("locked"):
            try:
                asyncio.run(action_plan_service.swap_action_item(plan["action_plan_id"], item["action_item_id"], USER))
            except Exception as error:
                assert "AI service" in str(error) or "alternative" in str(error) or "fixed" in str(error) or "new plan" in str(error), repr(error)
    assert_private(sent)


@pytest.mark.parametrize("generator", ["legacy", "slots"])
def test_a_yes_to_a_safety_question_stays_in_the_app(sent, monkeypatch, generator):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", generator)
    monkeypatch.setattr(storage, "get_patient_assessment_with_input", lambda *_args: tehran())
    make({"safety_screening": {"heart_disease_or_stroke": True, "chest_pain": True}, "takes_prescribed_medicine": True})
    assert_private(sent)


def test_what_to_work_on_is_still_sent(sent, monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "legacy")
    monkeypatch.setattr(storage, "get_patient_assessment_with_input", lambda *_args: tehran(**PEOPLE["everything"]))
    make()
    text = patient_part(sent.requests[0])
    assert "blood pressure" in text.lower() and "blood sugar" in text.lower() and "148/92" in text and "smoke" in text.lower() and "follow-up" in text


def test_the_patient_and_the_doctor_still_read_the_full_reason():
    details = " ".join(factor.detail for factor in flagged_factors(*tehran(**PEOPLE["everything"])))
    assert "stroke" in details and "diabetes" in details
