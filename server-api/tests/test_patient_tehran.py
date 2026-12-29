"""Patient check-ins scored by the clinicians' Tehran model: same inputs, same percentage, same safety rules."""

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from app.features import TEHRAN_MODEL, required_inputs
from app.main import app
from app.models import ClinicalFeatures, PatientCheckInRequest
from app.services import auth, clinical_safety, ml_client, patient_risk, storage
from tests.conftest import USER

ANSWERS = dict(
    risk_model="tehran_network", user_id=USER, age=58, sex="male", height_cm=170, weight=82, systolic_bp=148, diastolic_bp=92,
    bp_medication="no", total_cholesterol=232.0, hdl_cholesterol=42.5, fasting_glucose=104.5, diabetes_history="no",
    earlier_heart_disease="no", earlier_stroke="no", smoking_status="yes", activity_level="low", alcohol_intake="no",
)
CONTEXT = {
    "model_version": "tehran-cvd10-tehran_network", "available": True, "reason": None, "model_name": "tehran_network", "risk_score": 0.2741, "risk_level": "high",
    "peers": {"count": 400, "typical_risk": 0.15, "effects": [
        {"factor": "blood_pressure", "value": 0.03}, {"factor": "smoking", "value": 0.08}, {"factor": "cholesterol", "value": 0.0181},
        {"factor": "hdl", "value": 0.002}, {"factor": "glucose", "value": -0.006}]},
}
client = TestClient(app)


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("PATIENT_RISK_MODEL", "tehran_network")
    monkeypatch.setitem(app.dependency_overrides, auth.verified_actor, lambda: auth.Actor(USER, "GENERAL_USER"))
    storage._assessments.clear(), storage._assessment_inputs.clear()
    yield
    storage._assessments.clear(), storage._assessment_inputs.clear()


@pytest.fixture
def ml(monkeypatch):
    sent = []

    async def context(payload):
        sent.append(payload)
        return {**CONTEXT, **ml_answer}

    ml_answer = {}
    sent_and_answer = type("Ml", (), {"sent": sent, "answer": ml_answer})
    monkeypatch.setattr(ml_client, "predict_context", context)
    return sent_and_answer


def save(**changes):
    return client.post("/api/patient-assessments", json={**ANSWERS, **changes})


def history():
    return client.get(f"/api/patient-assessments/history/{USER}").json()["items"]


# ---------------------------------------------------------------- the same question as the clinician's


def test_the_model_gets_exactly_the_clinicians_inputs(ml):
    assert save().status_code == 200
    sent = dict(ml.sent[0])
    assert sent.pop("model_name") == TEHRAN_MODEL
    assert set(sent) == set(required_inputs(TEHRAN_MODEL))
    assert sent == dict(sex=1, age=58, current_smoker=1, bp_meds=0, prevalent_stroke=0, prevalent_chd=0, diabetes=0,
                        tot_chol=232.0, hdl=42.5, sys_bp=148, dia_bp=92, glucose=104.5)


def test_patients_and_clinicians_have_the_same_limits():
    names = {"age": "age", "total_cholesterol": "tot_chol", "hdl_cholesterol": "hdl", "fasting_glucose": "glucose", "systolic_bp": "sys_bp", "diastolic_bp": "dia_bp"}
    limits = lambda model, name: {(type(rule).__name__, getattr(rule, "ge", getattr(rule, "le", None))) for rule in model.model_fields[name].metadata}  # noqa: E731
    for patient, clinician in names.items():
        assert limits(PatientCheckInRequest, patient) == limits(ClinicalFeatures, clinician), patient


def test_the_saved_result_is_the_models_own_and_readings_come_back(ml):
    body = save().json()
    assert body["prediction"]["risk_score"] == 0.2741 and body["prediction"]["risk_level"] == "high"
    item, = history()
    assert item["risk_score"] == 0.2741 and item["prediction_method"] == TEHRAN_MODEL and item["score_card_version"] is None
    for name in ("total_cholesterol", "hdl_cholesterol", "fasting_glucose", "systolic_bp", "diastolic_bp", "height_cm", "weight",
                 "bp_medication", "earlier_heart_disease", "earlier_stroke", "diabetes_history", "smoking_status", "activity_level", "alcohol_intake"):
        assert item[name] == ANSWERS[name], name


@pytest.mark.parametrize("glucose, category", [(99.1, "normal"), (100.9, "above_normal"), (124.3, "above_normal"), (126.1, "well_above_normal")])
def test_the_plan_still_finds_a_glucose_range(ml, glucose, category):
    save(fasting_glucose=glucose)
    assert history()[0]["glucose_category"] == category


# ---------------------------------------------------------------- every reading is needed


@pytest.mark.parametrize("name", [name for name in ANSWERS if name not in ("risk_model", "user_id")])
def test_nothing_is_guessed(ml, name):
    assert save(**{name: None}).status_code == 422
    assert ml.sent == [] and history() == []


@pytest.mark.parametrize("changes", [
    {"total_cholesterol": 5.8}, {"hdl_cholesterol": 1.1}, {"fasting_glucose": 5.8},  # mmol/L sent as mg/dL
    {"systolic_bp": 90, "diastolic_bp": 95}, {"hdl_cholesterol": 150, "total_cholesterol": 140}, {"diabetes_history": "unsure"}, {"age": 17},
])
def test_impossible_answers_are_refused(ml, changes):
    assert save(**changes).status_code == 422 and ml.sent == []


# ---------------------------------------------------------------- the clinicians' safety rules


@pytest.mark.parametrize("changes, code", [
    ({"earlier_heart_disease": "yes"}, "established_cvd"), ({"earlier_stroke": "yes"}, "established_cvd"), ({"age": 29}, "not_enough_data"),
])
def test_no_percentage_where_clinicians_get_none(ml, changes, code):
    prediction = save(**changes).json()["prediction"]
    assert prediction["risk_score"] is None and ml.sent == []  # nothing to ask, so it also works while server-ml is down
    model = prediction["explanation"]["risk_model"]
    assert model["score_applies"] is False and code in [alert["code"] for alert in model["alerts"]] and model["factors"] == []
    assert prediction["risk_level"] == (None if code == "not_enough_data" else "high")
    assert history()[0]["risk_score"] is None


@pytest.mark.parametrize("changes", [{}, {"diabetes_history": "yes"}, {"systolic_bp": 185}, {"diastolic_bp": 112}, {"earlier_stroke": "yes", "age": 25}, {"age": 25, "diabetes_history": "yes"}, {"age": 85}])
@pytest.mark.parametrize("level", ["low", "moderate", "high"])
def test_the_category_is_the_clinicians(ml, changes, level):
    ml.answer.update(risk_level=level)
    prediction = save(**changes).json()["prediction"]
    features = patient_risk.features(PatientCheckInRequest(**{**ANSWERS, **changes}))
    safety = clinical_safety.assess(features, level)
    assert prediction["risk_level"] == safety["risk_category"]
    assert prediction["explanation"]["risk_model"]["score_applies"] == safety["score_applies"]
    shown = [alert["code"] for alert in prediction["explanation"]["risk_model"]["alerts"]]
    expected = [alert["code"] for alert in safety["alerts"]]
    if "established_cvd" in expected:  # it already explains the High category, so diabetes does not say it again
        expected = [code for code in expected if code != "diabetes"]
    assert shown[:len(expected)] == expected


def test_diabetes_is_high_risk_and_keeps_the_estimate(ml):
    ml.answer.update(risk_score=0.12, risk_level="moderate")
    prediction = save(diabetes_history="yes").json()["prediction"]
    assert (prediction["risk_score"], prediction["risk_level"]) == (0.12, "high")


def test_warnings_speak_to_the_patient(ml):
    for changes in ({"earlier_stroke": "yes"}, {"diabetes_history": "yes"}, {"systolic_bp": 190}, {"age": 25}, {"age": 85}):
        for alert in save(**changes).json()["prediction"]["explanation"]["risk_model"]["alerts"]:
            text = f"{alert['title']} {alert['message']}".lower()
            assert "you" in text and "the patient" not in text and "this patient" not in text and "mg/dl" not in text


def test_over_79_the_estimate_is_kept_but_called_less_certain(ml):
    ml.answer.update(available=False, reason="age_outside_study", peers=None)
    prediction = save(age=85).json()["prediction"]
    model = prediction["explanation"]["risk_model"]
    assert prediction["risk_score"] == 0.2741
    assert [alert["code"] for alert in model["alerts"]] == ["age_above_study"] and model["factors"] == [] and model["typical_risk"] is None


# ---------------------------------------------------------------- the reasons


def factors(**changes):
    model = save(**changes).json()["prediction"]["explanation"]["risk_model"]
    return {factor["key"]: factor for factor in model["factors"]}, model


def test_reasons_are_what_adds_most_to_a_typical_person(ml):
    found, model = factors()
    assert model["typical_risk"] == 0.15
    assert [factor["key"] for factor in model["factors"] if factor["applies"]] == ["smoking", "blood_pressure", "cholesterol"]
    assert found["cholesterol"]["reading"] == "6.0 mmol/L" and found["blood_pressure"]["reading"] == "148/92 mmHg"
    assert found["hdl"]["reading"] == "1.1 mmol/L" and found["glucose"]["reading"] == "5.8 mmol/L"


def test_a_raised_reading_is_never_shown_as_good_news(ml):
    """Compared with people of the same age, a raised reading can take points off (docs/XAI_for_Neural_Network.md)."""
    found, _ = factors()
    assert found["glucose"]["applies"] is False and "5.6 mmol/L" in found["glucose"]["note"]
    found, _ = factors(fasting_glucose=90)
    assert found["glucose"]["note"] is None


def test_diabetes_explains_a_low_percentage_beside_a_high_category(ml):
    ml.answer.update(risk_score=0.09, risk_level="low")
    alert, = save(diabetes_history="yes").json()["prediction"]["explanation"]["risk_model"]["alerts"]
    assert "may therefore differ" in alert["message"] and "malaysian" not in alert["message"].lower()
    alerts = save(diabetes_history="yes", age=25).json()["prediction"]["explanation"]["risk_model"]["alerts"]
    assert {item["code"] for item in alerts} == {"diabetes", "not_enough_data"}
    assert "percentage and risk category" not in " ".join(item["message"] for item in alerts)  # there is no percentage to differ from


def test_the_reasons_for_high_are_not_repeated(ml):
    alerts = save(diabetes_history="yes", earlier_stroke="yes", earlier_heart_disease="yes").json()["prediction"]["explanation"]["risk_model"]["alerts"]
    assert [item["title"] for item in alerts] == ["Why there is no percentage"]


def test_no_confidence_is_claimed_for_one_person(ml):
    for changes in ({}, {"age": 85}, {"age": 25}, {"earlier_stroke": "yes"}):
        assert save(**changes).json()["prediction"]["confidence_level"] is None
    assert {item["confidence_level"] for item in history()} == {None}


def test_the_result_keeps_the_version_of_the_model(ml):
    assert save().json()["prediction"]["explanation"]["risk_model"]["model_version"] == "tehran-cvd10-tehran_network"


def test_a_failed_save_is_not_reported_as_success(ml, monkeypatch):
    async def broken(*_args):
        raise RuntimeError("database down")

    monkeypatch.setattr(storage, "save_patient_assessment", broken)
    assert save().status_code == 503 and history() == []


def test_older_readers_of_the_explanation_still_work(ml):
    explanation = save().json()["prediction"]["explanation"]
    assert [item["feature"] for item in explanation["xai"]["top_factors"]] == ["smoking", "blood_pressure", "cholesterol"]
    assert "score_card" not in explanation and "not a medical diagnosis" in explanation["disclaimer"]


# ---------------------------------------------------------------- failures, access and the switch


def test_no_number_and_no_record_when_scoring_is_down(monkeypatch):
    async def down(_payload):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(ml_client, "predict_context", down)
    assert save().status_code == 503 and history() == []


def test_another_patients_id_is_refused(ml):
    assert save(user_id="00000000-0000-0000-0000-00000000ffff").status_code == 403 and ml.sent == []


OLD = dict(user_id=USER, age=58, sex="male", bp_input_type="unknown", cholesterol_input_type="unknown")


def test_each_form_is_only_taken_while_it_is_in_use(ml, monkeypatch):
    assert client.get("/api/patient-assessments/form").json() == {"risk_model": "tehran_network"}
    refused = client.post("/api/patient-assessments", json=OLD)
    assert refused.status_code == 409 and "refresh" in refused.json()["detail"]["message"].lower()
    monkeypatch.setenv("PATIENT_RISK_MODEL", "fasterrisk_score_card")
    assert client.get("/api/patient-assessments/form").json() == {"risk_model": "fasterrisk_score_card"}
    assert save().status_code == 409 and history() == []


def test_the_tehran_model_is_the_default(monkeypatch):
    monkeypatch.delenv("PATIENT_RISK_MODEL")
    assert client.get("/api/patient-assessments/form").json() == {"risk_model": "tehran_network"}


OLD_ANSWERS = {**OLD, "bp_input_type": "exact", "systolic_bp": 130, "diastolic_bp": 80, "height_cm": 170, "weight": 82, "smoking_status": "no"}
NEW_COLUMNS = {"hdl_cholesterol", "fasting_glucose", "bp_medication", "earlier_heart_disease", "earlier_stroke"}


@pytest.fixture
def old_card(monkeypatch):
    """The rollback: the score card's own route, with its answer from server-ml replaced."""
    from app.services import score_card
    from tests.test_simulator import card

    async def predict(request):
        inputs, missing = score_card.card_inputs(request)
        return score_card.build_prediction(request, card(inputs), missing)

    monkeypatch.setenv("PATIENT_RISK_MODEL", "fasterrisk_score_card")
    monkeypatch.setattr(ml_client, "predict_score_card_patient_risk", predict)


@pytest.fixture
def written(monkeypatch):
    """What each table is sent, through the real request and storage code."""
    rows = {}

    async def insert(table, payload):
        rows.setdefault(table, []).append(payload)
        return payload

    monkeypatch.setattr(storage, "_insert", insert)
    return rows


def test_the_rollback_saves_through_the_real_route_without_the_new_columns(old_card, written):
    assert client.post("/api/patient-assessments", json=OLD_ANSWERS).status_code == 200
    row, = written["assessments_input"]
    assert not NEW_COLUMNS & set(row) and "risk_model" not in row


def test_the_tehran_form_writes_all_of_them(ml, written):
    assert save().status_code == 200
    assert NEW_COLUMNS <= set(written["assessments_input"][0])


@pytest.mark.parametrize("table", ["assessments", "assessments_input"])
def test_a_save_that_fails_halfway_leaves_nothing_and_can_be_repeated(ml, monkeypatch, table):
    save(age=50)
    before, real = history(), storage._insert

    async def broken(name, payload):
        if name == table:
            raise RuntimeError("column does not exist")
        return await real(name, payload)

    monkeypatch.setattr(storage, "_insert", broken)
    response = save()
    assert response.status_code == 503 and response.json()["detail"]["code"] == "NOT_SAVED" and "prediction" not in response.json()
    assert history() == before
    monkeypatch.setattr(storage, "_insert", real)
    assert save().status_code == 200 and len(history()) == 2


def test_a_saved_check_in_is_not_called_failed_because_of_the_log(ml, monkeypatch):
    async def broken(*_args, **_kwargs):
        raise RuntimeError("log table down")

    monkeypatch.setattr(storage, "log_activity", broken)
    assert save().status_code == 200 and len(history()) == 1


def test_the_old_form_never_writes_the_new_columns(monkeypatch):
    """They are not in the live database until the migration is applied there."""
    written = {}

    async def insert(table, payload):
        written[table] = payload
        return payload

    monkeypatch.setattr(storage, "_insert", insert)
    answers = {**OLD, "bp_input_type": "exact", "systolic_bp": 130}
    asyncio.run(storage.save_patient_assessment(answers, dict(risk_score=0.1, risk_level="low", confidence_level="low", prediction_method="fasterrisk_score_card", estimated_inputs={}, missing_inputs=[], explanation={})))
    assert not {"hdl_cholesterol", "fasting_glucose", "bp_medication", "earlier_heart_disease", "earlier_stroke"} & set(written["assessments_input"])
