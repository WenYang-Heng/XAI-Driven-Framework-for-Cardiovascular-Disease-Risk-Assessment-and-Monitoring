"""What-ifs on the Tehran model: only what the model reads moves the estimate, and every number is the model's own."""

import asyncio
import re

import pytest
from fastapi.testclient import TestClient

from app.features import TEHRAN_MODEL
from app.main import app
from app.models import PatientAssessmentRequest, PatientSimulationRequest
from app.services import ml_client, patient_risk, simulator
from tests import tehran_ml
from tests.conftest import USER
from tests.test_chatbot_what_if_endpoint import ai, history, signed_in  # noqa: F401

ANSWERS = {
    "risk_model": TEHRAN_MODEL, "age": 58, "sex": "male", "height_cm": 170, "weight": 82, "bp_input_type": "exact", "systolic_bp": 148, "diastolic_bp": 92,
    "cholesterol_input_type": "exact", "total_cholesterol": 232.0, "hdl_cholesterol": 42.5, "fasting_glucose": 129.7, "glucose_category": "well_above_normal",
    "bp_medication": "no", "diabetes_history": "no", "earlier_heart_disease": "no", "earlier_stroke": "no", "smoking_status": "yes",
    "activity_level": "low", "alcohol_intake": "no",
}


def check_in(**changes):
    values = {**ANSWERS, **changes}
    applies = values["age"] >= 30 and "yes" not in (values["earlier_stroke"], values["earlier_heart_disease"])
    score = tehran_ml.risk(patient_risk.features(request(**changes))) if applies else None
    # The category and the alerts are the ones a real check-in is saved with.
    result = {**tehran_ml.answer(patient_risk.features(request(**changes))), "peers": None} if applies else None
    saved = patient_risk._prediction(patient_risk.features(request(**changes)), result)
    alerts = saved.explanation["risk_model"]["alerts"]
    return {
        "assessment_id": "assess-1", "user_id": USER, "created_at": "2026-12-30T10:00:00", "risk_score": score,
        "risk_category": saved.risk_level, "confidence_level": None, "missing_inputs": [],
        "prediction_method": TEHRAN_MODEL,
        "explanation": {"risk_model": {"model_version": tehran_ml.VERSION if applies else None, "score_applies": applies, "typical_risk": 0.2, "factors": [], "alerts": alerts}},
        **{key: value for key, value in values.items() if key != "risk_model"}, "sex": 1 if values["sex"] == "male" else 0,
    }


def request(**changes):
    return PatientAssessmentRequest(user_id=USER, **{**ANSWERS, **changes})


@pytest.fixture(autouse=True)
def tehran(monkeypatch):
    monkeypatch.setenv("PATIENT_RISK_MODEL", TEHRAN_MODEL)


@pytest.fixture
def ml(monkeypatch):
    calls = []

    async def score(scenarios):
        calls.append(scenarios)
        return {name: tehran_ml.answer(inputs) for name, inputs in scenarios.items()}

    monkeypatch.setattr(ml_client, "tehran_scenarios", score)
    return calls


@pytest.fixture(params=["message", "stream"])
def ask(request, signed_in, history, ml, ai):  # noqa: F811
    history[:] = [check_in()]
    client = TestClient(app)

    def send(message, **extra):
        response = client.post("/api/chatbot/message", json={"message": message, **extra})
        assert response.status_code == 200, response.text
        return response.json()

    send.history, send.ml, send.ai = history, ml, ai
    return send


def simulate(scenario, **baseline):
    return asyncio.run(simulator.simulate(PatientSimulationRequest(baseline=request(**baseline), scenario=request(**{**baseline, **scenario}))))


def score(**changes):
    return tehran_ml.risk(patient_risk.features(request(**changes)))


# ---------------------------------------------------------------- the simulator


def test_every_figure_is_the_models_own(ml):
    result = simulate({"smoking_status": "no", "systolic_bp": 130.0})
    assert (result.baseline.risk_score, result.scenario.risk_score) == (score(), score(smoking_status="no", systolic_bp=130.0))
    assert {change.lever: change.risk_score_alone for change in result.changes} == {"smoking": score(smoking_status="no"), "blood_pressure": score(systolic_bp=130.0)}
    assert [change.rank for change in result.changes] == [1, 2] and result.changes[0].risk_score_alone <= result.changes[1].risk_score_alone
    assert result.prediction_source == TEHRAN_MODEL and result.card_version == tehran_ml.VERSION
    assert result.best_achievable is None and result.card_lines == [] and result.baseline.total_points is None and result.confidence_level is None


def test_the_model_reads_what_the_clinicians_does(ml):
    from app.features import required_inputs
    simulate({"smoking_status": "no"})
    for inputs in ml[0].values():
        assert set(inputs) == set(required_inputs(TEHRAN_MODEL))


@pytest.mark.parametrize("changes, unscored", [({"weight": 60}, ["weight"]), ({"activity_level": "high"}, ["activity"]), ({"alcohol_intake": "yes"}, ["alcohol"])])
def test_what_the_model_does_not_read_never_moves_the_estimate(ml, changes, unscored):
    result = simulate(changes)
    assert result.scenario.risk_score == result.baseline.risk_score and result.changes == [] and result.unscored_changes == unscored


def test_a_small_change_is_gradual_not_a_step(ml):
    risks = [simulate({"systolic_bp": float(top)}).scenario.risk_score for top in range(148, 118, -5)]
    assert risks == sorted(risks, reverse=True) and len(set(risks)) == len(risks)


def test_the_bottom_number_does_not_move_it(ml):
    change, = simulate({"diastolic_bp": 80.0}).changes
    assert change.effect == 0 and change.risk_change_alone == 0


def test_diabetes_stays_high_and_a_very_high_reading_leaves_its_rule(ml):
    result = simulate({"smoking_status": "no", "systolic_bp": 115.0, "total_cholesterol": 150.0}, diabetes_history="yes", age=40)
    assert result.scenario.risk_percentage < 20 and result.scenario.risk_category == "high"
    result = simulate({"systolic_bp": 120.0}, systolic_bp=185.0, age=35, smoking_status="no", total_cholesterol=160.0, fasting_glucose=85.0)
    assert result.baseline.risk_category == "high" and result.scenario.risk_category == "low"


@pytest.mark.parametrize("baseline", [{"age": 25}, {"earlier_stroke": "yes"}, {"earlier_heart_disease": "yes"}])
def test_without_a_percentage_there_is_nothing_to_try(ml, baseline):
    with pytest.raises(simulator.NoPercentage):
        simulate({"smoking_status": "no"}, **baseline)
    body = {"baseline": request(**baseline).model_dump(), "scenario": request(**baseline, smoking_status="no").model_dump()}
    response = TestClient(app).post("/api/patient-assessments/simulate", json=body)
    assert response.status_code == 422 and response.json()["detail"]["code"] == "NO_PERCENTAGE" and ml == []


@pytest.mark.parametrize("field, value", [("hdl_cholesterol", 60), ("bp_medication", "yes"), ("earlier_stroke", "yes"), ("diabetes_history", "yes"), ("age", 50), ("risk_model", None)])
def test_what_cannot_be_changed_is_refused(field, value):
    with pytest.raises(ValueError):
        PatientSimulationRequest(baseline=request(), scenario=request(**{field: value}))


@pytest.mark.parametrize("field", ["systolic_bp", "diastolic_bp", "total_cholesterol", "hdl_cholesterol", "fasting_glucose", "bp_medication", "earlier_stroke", "earlier_heart_disease"])
def test_a_missing_answer_is_refused_not_guessed(field):
    with pytest.raises(ValueError):
        request(**{field: None})


def test_an_older_check_in_is_not_tried_on_the_new_model(ml, monkeypatch):
    from tests.test_chatbot_what_if_endpoint import INTAKE
    old, new = {"user_id": USER, **INTAKE}, request().model_dump()
    post = lambda body: TestClient(app).post("/api/patient-assessments/simulate", json={"baseline": body, "scenario": body}).status_code  # noqa: E731
    assert (post(old), post(new)) == (409, 200)
    monkeypatch.setenv("PATIENT_RISK_MODEL", "fasterrisk_score_card")
    assert post(new) == 409


# ---------------------------------------------------------------- the chat


def test_quitting_in_the_chat(ask):
    body = ask("What if I quit smoking?")
    card, expected = body["what_if"], score(smoking_status="no")
    assert card["scenario_percentage"] == round(expected * 100) and card["baseline_percentage"] == round(score() * 100)
    assert card["method"] == TEHRAN_MODEL and card["best_percentage"] is None and card["high_band_caveat"] is False
    text = body["reply"] + str(body["what_if_turn"])
    assert "points-based" not in text and "cut-off" not in text and "heart disease or a stroke" in body["reply"]
    assert not any("best" in chip["message"].lower() for chip in body["what_if_turn"]["chips"])


@pytest.mark.parametrize("message", ["What if I lose 5 kg?", "What if I get to a healthy weight?", "What if I reach BMI 22?", "What if I lose weight?"])
def test_weight_gets_advice_and_no_number(ask, message):
    body = ask(message)
    assert body["what_if"] is None and body["what_if_turn"]["status"] == "unscored" and "weight" in body["what_if_turn"]["unscored"]
    assert ask.ml == [] and not re.search(r"\d+ ?%", body["reply"])


def test_weight_with_something_else_is_left_out_and_said(ask):
    body = ask("What if I quit smoking and lose 5 kg?")
    assert [change["lever"] for change in body["what_if"]["changes"]] == ["smoking"] and body["what_if_turn"]["unscored"] == ["weight"]
    assert body["what_if"]["scenario_percentage"] == round(score(smoking_status="no") * 100)


@pytest.mark.parametrize("message, field, value", [
    ("What if my fasting glucose was 6.9 mmol/L?", "fasting_glucose", 124.3), ("What if my blood sugar is 5.2?", "fasting_glucose", 93.7),
    ("What if my blood sugar is normal?", "fasting_glucose", 99.0), ("What if my cholesterol is 5.1?", "total_cholesterol", 197.0),
    ("What if my cholesterol is normal?", "total_cholesterol", 197.0), ("What if my blood pressure is 130/80?", "systolic_bp", 130.0),
])
def test_a_reading_is_tried_exactly(ask, message, field, value):
    body = ask(message)
    assert ask.ml[0]["scenario"] == patient_risk.features(request(**{field: value, **({"diastolic_bp": 80.0} if field == "systolic_bp" else {})}))
    assert body["what_if"]["scenario_percentage"] == round(score(**{field: value}) * 100)


def test_a_reading_that_is_already_normal_is_not_raised(ask):
    ask.history[:] = [check_in(fasting_glucose=90.0, glucose_category="normal", total_cholesterol=180.0)]
    for message in ("What if my blood sugar is normal?", "What if my cholesterol is normal?"):
        assert ask(message)["what_if"]["change_direction"] == 0


def test_a_follow_up_keeps_the_exact_glucose(ask):
    first = ask("What if my fasting glucose was 6.9 mmol/L?")["what_if"]
    assert first["levers"] == {"glucose": {"mgdl": 124.3}}
    second = ask("What if my total cholesterol was also 5.1 mmol/L?", what_if_levers=first["levers"])["what_if"]
    assert second["levers"] == {"glucose": {"mgdl": 124.3}, "cholesterol": {"mgdl": 197.0}}
    assert second["scenario_percentage"] == round(score(fasting_glucose=124.3, total_cholesterol=197.0) * 100)


def test_a_range_without_a_number_asks_for_one(ask):
    body = ask("What if my blood sugar is above normal?")
    assert body["what_if"] is None and body["what_if_turn"]["status"] == "clarify" and ask.ml == []


def test_the_best_i_could_reach_is_not_made_up(ask):
    body = ask("What's the best I could reach?")
    assert body["what_if"] is None and "no agreed" in body["reply"] and ask.ml == [] and not re.search(r"\d+ ?%", body["reply"])


def test_hdl_is_used_but_not_something_to_try(ask):
    body = ask("What if my HDL goes up to 1.5?")
    assert body["what_if"] is None and "not HDL" not in body["reply"] and "HDL" in body["reply"]


def test_only_the_bottom_number_explains_itself(ask):
    body = ask("What if my bottom blood pressure number is 80?")
    assert body["what_if"]["change_direction"] == 0 and "only the top number" in body["reply"]


def test_diabetes_keeps_blood_sugar_with_the_doctor(ask):
    ask.history[:] = [check_in(diabetes_history="yes")]
    body = ask("What if my blood sugar is normal?")
    assert body["what_if"] is None and "glucose_with_doctor" in body["what_if_turn"]["notes"]


@pytest.mark.parametrize("changes, words", [({"age": 25}, "30"), ({"earlier_stroke": "yes"}, "stroke")])
def test_the_chat_says_why_there_is_nothing_to_try(ask, changes, words):
    ask.history[:] = [check_in(**changes)]
    body = ask("What if I quit smoking?")
    assert body["what_if"] is None and ask.ml == [] and words in body["reply"] and not re.search(r"\d+ ?%", body["reply"])
    assert body["what_if_turn"]["notes"] == ["no_percentage"] and "take the risk assessment" not in body["reply"].lower()


CHD_CLAIM = re.compile(r"previous heart condition|heart disease or (?:a )?stroke before|reported a (?:previous )?(?:heart|stroke)", re.IGNORECASE)
YOUNG = {
    "diabetes": {"age": 25, "diabetes_history": "yes"}, "very_high_bp": {"age": 25, "systolic_bp": 185.0}, "urgent_bp": {"age": 25, "systolic_bp": 190.0, "diastolic_bp": 125.0},
    "diabetes_and_bp": {"age": 25, "diabetes_history": "yes", "diastolic_bp": 112.0},
}
QUESTIONS = ["What is my cardiovascular risk?", "What is my latest risk?", "Why don't I have a percentage?", "What if I quit smoking?", "What if my cholesterol drops to 4.8 mmol/L?", "What can I do to improve my heart health?"]


@pytest.mark.parametrize("message", QUESTIONS)
@pytest.mark.parametrize("person", YOUNG)
def test_high_under_30_is_never_explained_by_a_history_nobody_reported(ask, person, message):
    ask.history[:] = [check_in(**YOUNG[person])]
    assert ask.history[0]["risk_category"] == "high" and ask.history[0]["risk_score"] is None
    body = ask(message)
    sent = str(ask.ai[-1]) if ask.ai else ""
    assert not CHD_CLAIM.search(body["reply"]) and not CHD_CLAIM.search(sent), body["reply"]
    assert body["what_if"] is None and ask.ml == [] and not re.search(r"\d+ ?%", body["reply"])
    if message.startswith("What if"):
        assert "aged 30 and above" in body["reply"]


@pytest.mark.parametrize("changes", [{"age": 25, "earlier_stroke": "yes"}, {"age": 25, "earlier_stroke": "yes", "diabetes_history": "yes"}, {"earlier_heart_disease": "yes", "systolic_bp": 185.0}])
def test_a_reported_history_is_the_reason_whatever_else_applies(ask, changes):
    ask.history[:] = [check_in(**changes)]
    reply = ask("What if I quit smoking?")["reply"]
    assert "previous heart condition or stroke" in reply and "aged 30" not in reply


@pytest.mark.parametrize("alerts", [[], [{"code": "something_new", "severity": "info", "title": "x", "message": "y"}], None])
def test_an_unknown_reason_is_not_guessed(ask, alerts):
    row = check_in(earlier_stroke="yes")
    row["explanation"]["risk_model"]["alerts"] = alerts
    ask.history[:] = [row]
    reply = ask("What if I quit smoking?")["reply"]
    assert "no percentage" in reply and "stroke" not in reply and "30" not in reply


def test_an_older_result_needs_a_new_check_in(ask):
    from tests.test_chatbot_what_if_endpoint import history_item
    ask.history[:] = [history_item()]
    body = ask("What if I quit smoking?")
    assert body["what_if"] is None and body["what_if_turn"]["notes"] == ["older_score"] and ask.ml == []


@pytest.mark.parametrize("message, expected", [("why?", "answers together"), ("Which change should I start with?", "start with")])
def test_questions_about_the_scenario(ask, message, expected):
    levers = {"smoking": {"action": "quit"}, "cholesterol": {"mgdl": 197.0}}
    recent = [{"role": "user", "content": "What if I quit smoking and my cholesterol is 5.1?"}, {"role": "assistant", "content": "x", "what_if_card": True}]
    reply = ask(message, what_if_levers=levers, conversation_history=recent)["reply"]
    assert expected in reply and "cut-off" not in reply and "adds points" not in reply


def test_a_stated_reading_is_offered_and_scored_exactly(ask):
    offered = ask("my blood sugar is 6.1 now")
    assert "6.1 mmol/L" in offered["reply"]
    recent = [{"role": "user", "content": "my blood sugar is 6.1 now"}, {"role": "assistant", "content": offered["reply"]}]
    assert ask("yes", conversation_history=recent)["what_if"]["levers"] == {"glucose": {"mgdl": 109.9}}


def test_the_ai_is_told_nothing_the_model_cannot_say(ask):
    ask("What if I lose 5 kg?")
    sent = str(ask.ai[-1])
    assert "8-rule" not in sent and "BMI below 25" not in sent
