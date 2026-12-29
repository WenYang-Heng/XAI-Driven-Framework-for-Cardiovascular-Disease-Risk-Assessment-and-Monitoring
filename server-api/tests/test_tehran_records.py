"""The rest of the chat and the action plan on a Tehran check-in: the saved readings, the reasons, no made-up numbers."""

import asyncio
import re

import pytest

from app.models import PatientCheckInRequest
from app.services import action_plan_ai_service, action_plan_service, chatbot_ai_service, chatbot_records, ml_client, patient_risk, storage
from app.services.action_plan_factors import flagged_factors, ordered_factors, shap_drivers
from tests import tehran_ml
from tests.conftest import USER
from tests.test_chatbot_what_if_endpoint import ai, history, history_item, signed_in  # noqa: F401
from tests.test_patient_tehran import ANSWERS as FORM
from tests.test_tehran_what_if import ask, ml, tehran  # noqa: F401

EFFECTS = [{"factor": "blood_pressure", "value": 0.04}, {"factor": "smoking", "value": 0.09}, {"factor": "cholesterol", "value": 0.03},
           {"factor": "hdl", "value": 0.012}, {"factor": "glucose", "value": -0.03}]


@pytest.fixture
def saved(monkeypatch):
    """A check-in exactly as patient_risk.py makes and the history returns it."""

    async def context(payload):
        inputs = {key: value for key, value in payload.items() if key != "model_name"}
        return {**tehran_ml.answer(inputs), "available": True, "peers": {"count": 300, "typical_risk": 0.23, "effects": EFFECTS}}

    monkeypatch.setattr(ml_client, "predict_context", context)

    def make(number=1, **changes):
        form = PatientCheckInRequest(**{**FORM, "fasting_glucose": 129.7, **changes})
        prediction = asyncio.run(patient_risk.predict(form)).model_dump()
        answers = patient_risk.to_save(form)
        return {
            "assessment_id": f"assess-{number}", "user_id": USER, "created_at": f"2026-12-{10 + number}T10:00:00", "risk_score": prediction["risk_score"], "risk_category": prediction["risk_level"],
            **{key: prediction[key] for key in ("confidence_level", "prediction_method", "missing_inputs", "explanation")}, **answers, "sex": 1 if answers["sex"] == "male" else 0,
        }
    return make


def no_percentage(text):
    return not re.search(r"\d+ ?%|\bin 100\b|None|null", text.replace("20% or more", "").replace("under 10%", "").replace("10% to under 20%", ""))


# ---------------------------------------------------------------- the result


def test_the_latest_result(ask, saved):
    ask.history[:] = [saved()]
    reply = ask("What is my latest risk?")["reply"]
    assert f"{round(ask.history[0]['risk_score'] * 100)}%" in reply and "coronary heart disease" in reply and "heart attack or stroke" not in reply


def test_the_ai_explains_from_the_same_reasons(ask, saved):
    ask.history[:] = [saved()]
    ask("What is raising my risk?")
    facts = ask.ai[-1]["page_context"]["patient"]
    assert [item["factor"] for item in facts["raising_it_biggest_first"]] == ["Smoking", "Blood pressure", "Total cholesterol", 'HDL ("good") cholesterol']
    assert "typical person" in facts["compared_with"] and "coronary heart disease" in facts["estimated_risk"] and "weight" in facts["not_part_of_the_estimate"]
    assert not any("HDL" in item for item in facts["not_raising_it"]) and "if_changed" not in str(facts) and "cut-off" not in str(facts)


def test_the_reasons_are_the_ones_on_the_page(ask, saved, monkeypatch):
    def down(**_kwargs):
        raise TimeoutError("down")

    monkeypatch.setattr(chatbot_ai_service, "generate_ai_reply", down)
    monkeypatch.setattr(chatbot_ai_service, "stream_ai_reply", down)
    ask.history[:] = [saved()]
    reply = ask("What is raising my risk?")["reply"]
    assert reply.index("Smoking") < reply.index("Blood pressure") < reply.index("Total cholesterol") < reply.index("HDL") and "typical person" in reply
    assert "Blood sugar" not in reply and "adds points" not in reply


@pytest.mark.parametrize("message", ["What is my latest risk?", "Why is my risk high?", "What does my risk score mean?", "Has my risk changed since last time?", "What is raising my risk?"])
@pytest.mark.parametrize("changes, word", [({"earlier_stroke": "yes"}, "stroke"), ({"age": 25}, "30")])
def test_without_a_percentage_the_chat_says_why_and_gives_no_number(ask, saved, message, changes, word):
    ask.history[:] = [saved(2, **changes), saved(1)]
    body = ask(message)
    assert word in body["reply"] and no_percentage(body["reply"]), body["reply"]


def test_diabetes_explains_high_beside_a_low_number(ask, saved):
    ask.history[:] = [saved(diabetes_history="yes", age=40, smoking_status="no", systolic_bp=115, total_cholesterol=160, fasting_glucose=110)]
    assert ask.history[0]["risk_score"] < 0.2
    reply = ask("What is my latest risk?")["reply"]
    assert "High" in reply and "diabetes" in reply and "20% or more" not in reply


def test_only_results_of_the_same_model_are_compared(ask, saved):
    ask.history[:] = [saved(2, smoking_status="no"), saved(1)]
    reply = ask("Has my risk changed since last time?")["reply"]
    assert "down" in reply and "No longer raising it: Smoking" not in reply  # the stand-in reasons are the same for both
    ask.history[:] = [saved(2), history_item()]
    reply = ask("Has my risk changed since last time?")["reply"]
    assert "nothing to compare" in reply and "19%" not in reply
    old_version = saved(1)
    old_version["explanation"]["risk_model"]["model_version"] = "earlier"
    ask.history[:] = [saved(2), old_version]
    assert "nothing to compare" in ask("Has my risk changed since last time?")["reply"]


def test_a_check_in_without_a_percentage_is_skipped_in_a_comparison(ask, saved):
    ask.history[:] = [saved(3, smoking_status="no"), saved(2, earlier_stroke="yes"), saved(1)]
    assert "down" in ask("Has my risk changed since last time?")["reply"]


# ---------------------------------------------------------------- the readings


@pytest.mark.parametrize("message, value", [
    ("What was my fasting blood glucose?", "7.2 mmol/L"), ("What is my blood sugar?", "7.2 mmol/L"), ("What is my cholesterol?", "6.0 mmol/L"), ("What is my blood pressure?", "148/92"),
])
def test_a_saved_reading_is_given_exactly(ask, saved, message, value):
    ask.history[:] = [saved()]
    reply = ask(message)["reply"]
    assert value in reply and "check-in" in reply and "you have diabetes" not in reply.lower()


def test_an_older_check_in_has_only_the_range(ask):
    ask.history[:] = [history_item(glucose_category="above_normal")]
    assert "above normal" in ask("What is my blood sugar?")["reply"]


def test_hdl_is_known_and_ldl_is_not(ask, saved):
    ask.history[:] = [saved()]
    hdl, ldl = ask("What is my HDL?")["reply"], ask("What is my LDL?")["reply"]
    assert "1.1 mmol/L" in hdl and not re.search(r"\b(?:good|bad|low|high|normal)\b", hdl.replace('"good"', ""))
    assert "don't have that number" in ldl and "1.1" not in ldl.split("don't have")[0]


def test_after_a_what_if_the_saved_reading_is_still_the_saved_one(ask, saved):
    ask.history[:] = [saved()]
    card = ask("What if my fasting glucose was 6.9 mmol/L?")
    recent = [{"role": "user", "content": "What if my fasting glucose was 6.9 mmol/L?"}, {"role": "assistant", "content": card["reply"], "what_if_card": True}]
    assert "7.2 mmol/L" in ask("What was my actual saved glucose?", what_if_levers=card["what_if"]["levers"], conversation_history=recent)["reply"]


def test_the_ai_gets_no_confidence_and_no_reading_nobody_asked_about(ask, saved):
    ask.history[:] = [saved()]
    for message in ("Can you explain my result in simple words?", "Is my risk high enough to worry?"):
        ask(message)
    sent = str(ask.ai)
    assert "'confidence'" not in sent and "None%" not in sent and "104.5" not in sent and "129.7" not in sent


def test_weight_is_not_offered_as_a_what_if(ask, saved):
    ask.history[:] = [saved()]
    for message in ("How does extra weight affect my heart?", "How can I lose weight?", "Hello"):
        assert not any("lose 5 kg" in question or "Is my weight raising" in question for question in ask(message)["suggested_questions"])


def test_someone_new_is_told_what_the_form_needs(ask):
    ask.history[:] = []
    reply = ask("What is my latest risk?")["reply"]
    assert "blood test" in reply and "Not sure" not in reply


# ---------------------------------------------------------------- the action plan


def test_the_plan_starts_with_what_the_model_found(saved):
    row = saved()
    assert [(key, driver.rank) for key, driver in shap_drivers(row).items()] == [("smoking", 1), ("blood_pressure", 2), ("cholesterol", 3)]
    assert [factor.key for factor in ordered_factors(row, row)][:4] == ["high_risk", "smoking", "blood_pressure", "cholesterol"]


def test_high_by_rule_is_not_called_a_model_estimate(saved):
    for changes, words in (({"earlier_stroke": "yes"}, "earlier heart condition or stroke"), ({"diabetes_history": "yes", "age": 40, "smoking_status": "no", "systolic_bp": 115}, "diabetes")):
        row = saved(**changes)
        detail = next(factor.detail for factor in flagged_factors(row, row) if factor.key == "high_risk")
        assert words in detail and "model estimated" not in detail


def test_blood_pressure_medicine_counts_as_a_blood_pressure_factor(saved):
    row = saved(systolic_bp=120, diastolic_bp=75, bp_medication="yes")
    assert "medicine" in next(factor.detail for factor in flagged_factors(row, row) if factor.key == "blood_pressure")


def test_the_plan_ai_gets_neither_history_nor_exact_new_readings(saved):
    row = saved()
    answers = patient_risk.to_save(PatientCheckInRequest(**{**FORM, "fasting_glucose": 129.7}))  # what assessments_input holds
    sent = str(action_plan_ai_service._input_context(answers)) + str(action_plan_ai_service._assessment_context(row))
    for private in ("hdl_cholesterol", "fasting_glucose", "earlier_stroke", "earlier_heart_disease", "129.7", "42.5", "confidence_level"):
        assert private not in sent, private
    assert "Smoking" in sent


@pytest.mark.parametrize("changes, title", [({}, "High Risk Action Plan"), ({"age": 25}, "Heart Health Action Plan"), ({"earlier_stroke": "yes"}, "High Risk Action Plan")])
def test_a_plan_can_be_made_for_every_result(saved, monkeypatch, changes, title):
    row = saved(**changes)
    monkeypatch.setattr(storage, "get_patient_assessment_with_input", lambda *_args: (row, row))
    plan = asyncio.run(action_plan_service.generate_action_plan(row["assessment_id"], USER, regenerate=True, preferences={}))
    text = str(plan)
    assert plan["title"] == title and "None%" not in text and len(plan["items"]) >= 3
    assert "estimate is high" not in text  # it can be a rule that says High
    if changes.get("age"):
        assert "Moderate" not in plan["title"]


def test_the_records_know_which_method_is_current(saved, monkeypatch):
    assert chatbot_records.is_current_score(saved()) and not chatbot_records.is_current_score(history_item())
    monkeypatch.setenv("PATIENT_RISK_MODEL", "fasterrisk_score_card")
    assert chatbot_records.is_current_score(history_item()) and not chatbot_records.is_current_score(saved())
