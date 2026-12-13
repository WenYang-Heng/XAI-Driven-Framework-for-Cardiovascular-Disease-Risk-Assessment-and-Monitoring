"""Patient assessments scored by the FasterRisk score card: input mapping, patient-facing factors, routing."""

import json

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import PatientAssessmentRequest
from app.services import ml_client, score_card, storage
from app.services.action_plan_factors import flagged_factors, ordered_factors, shap_drivers
from tests.conftest import USER

# The trained 8-rule card's lines (server-ml/app/score_cards/framingham.json).
CARD_LINES = [
    ("male", 1, "Male", 3),
    ("age", 50, "Age 50 or older", 4),
    ("cigsPerDay", 10, "Smokes 10+ cigarettes a day", 2),
    ("prevalentHyp", 1, "Diagnosed with hypertension", 3),
    ("totChol", 200, "Total cholesterol 200 mg/dL or higher", 2),
    ("diaBP", 100, "Diastolic BP 100 mmHg or higher", 3),
    ("BMI", 25, "BMI 25 or higher (overweight)", 2),
    ("glucose", 126, "Glucose 126 mg/dL or higher", 5),
]


def card_result(payload: dict, risk: float = 0.16, risk_level: str = "moderate") -> dict:
    """What server-ml's /framingham/predict returns for this payload (what-if risks are placeholders)."""
    breakdown = []
    for field, threshold, label, points in CARD_LINES:
        applies = payload[field] >= threshold
        breakdown.append({
            "field": field, "threshold": threshold, "label": label, "points": points,
            "applies": applies, "risk_if_not_applied": 0.1 if applies else None,
        })
    total = sum(line["points"] for line in breakdown if line["applies"])
    return {"total_points": total, "risk": risk, "risk_level": risk_level, "breakdown": breakdown}


def request(**overrides) -> PatientAssessmentRequest:
    base = {
        "user_id": USER, "age": 48, "sex": "male", "height_cm": 170, "weight": 65,
        "bp_input_type": "exact", "systolic_bp": 128, "diastolic_bp": 82,
        "cholesterol_input_type": "category", "cholesterol_category": "normal",
        "glucose_category": "normal", "diabetes_history": "no", "smoking_status": "yes",
        "cigarettes_per_day": "10_or_more", "diagnosed_hypertension": "no",
    }
    return PatientAssessmentRequest(**{**base, **overrides})


def predict(req: PatientAssessmentRequest):
    payload, missing = score_card.card_inputs(req)
    return score_card.build_prediction(req, card_result(payload), missing)


def factor(prediction, key: str) -> dict:
    return next(f for f in prediction.explanation["score_card"]["factors"] if f["key"] == key)


# --- intake answers -> card inputs ---


def test_heavy_smoker_maps_to_ten_a_day_and_light_smoker_below():
    assert score_card.card_inputs(request())[0]["cigsPerDay"] >= 10
    assert score_card.card_inputs(request(cigarettes_per_day="under_10"))[0]["cigsPerDay"] < 10
    assert score_card.card_inputs(request(smoking_status="no"))[0]["cigsPerDay"] == 0


def test_cigarettes_per_day_is_cleared_for_non_smokers():
    assert request(smoking_status="no", cigarettes_per_day="10_or_more").cigarettes_per_day is None


@pytest.mark.parametrize(
    ("diabetes", "glucose", "in_range"),
    [("yes", "normal", True), ("no", "well_above_normal", True), ("prediabetes", "above_normal", False), ("no", "unknown", False)],
)
def test_glucose_counts_as_diabetes_range_from_diabetes_or_well_above_normal(diabetes, glucose, in_range):
    payload, _ = score_card.card_inputs(request(diabetes_history=diabetes, glucose_category=glucose))
    assert (payload["glucose"] >= 126) is in_range


def test_unknown_answers_are_treated_as_no_and_reported_missing():
    unknown = dict(
        cigarettes_per_day=None, diagnosed_hypertension="unsure", glucose_category="unknown", diabetes_history="unsure",
        cholesterol_input_type="unknown", cholesterol_category=None, bp_input_type="unknown", systolic_bp=None,
        diastolic_bp=None, height_cm=None, weight=None,
    )
    payload, missing = score_card.card_inputs(request(**unknown))
    assert payload["cigsPerDay"] < 10 and payload["prevalentHyp"] == 0 and payload["glucose"] < 126
    assert payload["totChol"] < 200 and payload["diaBP"] < 100 and payload["BMI"] < 25
    assert missing == ["cigarettes_per_day", "hypertension_diagnosis", "glucose", "cholesterol", "diastolic_bp", "bmi"]
    assert predict(request(**unknown)).confidence_level == "low"


def test_complete_intake_has_nothing_missing():
    payload, missing = score_card.card_inputs(request())
    assert missing == []
    assert payload["diaBP"] == 82 and payload["BMI"] == 22.5 and payload["totChol"] < 200


@pytest.mark.parametrize(
    ("category", "counted"), [("normal", False), ("above_normal", True), ("well_above_normal", True)]
)
def test_cholesterol_category_maps_to_the_200_cut_off(category, counted):
    payload, missing = score_card.card_inputs(request(cholesterol_category=category))
    assert (payload["totChol"] >= 200) is counted and "cholesterol" not in missing


def test_exact_cholesterol_is_sent_as_is():
    payload, _ = score_card.card_inputs(request(cholesterol_input_type="exact", total_cholesterol=205))
    assert payload["totChol"] == 205


def test_bp_category_is_not_counted_and_not_reported_missing():
    # The intake form defines no diastolic range for BP categories, so none of them counts as 100+.
    for category in ("normal", "above_normal", "well_above_normal"):
        payload, missing = score_card.card_inputs(
            request(bp_input_type="category", bp_category=category, systolic_bp=None, diastolic_bp=None)
        )
        assert payload["diaBP"] < 100 and "diastolic_bp" not in missing


def test_unknown_bp_reports_diastolic_missing():
    payload, missing = score_card.card_inputs(request(bp_input_type="unknown", systolic_bp=None, diastolic_bp=None))
    assert payload["diaBP"] < 100 and "diastolic_bp" in missing


def test_exact_diastolic_counts_from_100():
    assert score_card.card_inputs(request(systolic_bp=150, diastolic_bp=100))[0]["diaBP"] >= 100
    assert score_card.card_inputs(request(systolic_bp=150, diastolic_bp=99))[0]["diaBP"] < 100


def test_bmi_from_height_and_weight_else_weight_category():
    assert score_card.card_inputs(request(height_cm=160, weight=70))[0]["BMI"] == 27.3
    payload, missing = score_card.card_inputs(request(height_cm=None, weight=None, weight_category="obese"))
    assert payload["BMI"] >= 25 and "bmi" not in missing


def test_new_card_lines_become_changeable_factors():
    prediction = predict(request(cholesterol_category="above_normal", systolic_bp=160, diastolic_bp=104, height_cm=160, weight=70))
    for key in ("cholesterol", "blood_pressure", "weight"):
        assert factor(prediction, key)["applies"] and factor(prediction, key)["changeable"]
        assert factor(prediction, key)["risk_if_changed"] == 0.1
    assert "with your doctor" in factor(prediction, "blood_pressure")["change_hint"]
    assert "diastolic_bp" not in {f["key"] for f in prediction.explanation["score_card"]["factors"]}


def test_diastolic_and_diagnosis_merge_into_one_blood_pressure_factor():
    bp = factor(predict(request(diagnosed_hypertension="yes", systolic_bp=160, diastolic_bp=104)), "blood_pressure")
    assert bp["weight"] == 6 and bp["effect"] == "biggest"
    assert bp["changeable"] and bp["risk_if_changed"] == 0.1  # only the reading's line can come off
    assert "still protects your heart" in bp["note"]


def test_high_diastolic_without_diagnosis_drives_the_action_plan():
    prediction = predict(request(smoking_status="no", systolic_bp=150, diastolic_bp=104))
    assessment = {"risk_category": "moderate", "missing_inputs": [], "explanation": json.loads(json.dumps(prediction.explanation))}
    assert "blood_pressure" in shap_drivers(assessment)


# --- card result -> patient-facing factors ---


def test_age_factor_uses_the_card_cut_off():
    prediction = predict(request(age=60))
    age = factor(prediction, "age")
    assert age["label"] == "Your age (50 or older)"
    assert age["effect"] == "medium"
    assert not age["changeable"]


def test_effect_words_follow_card_weights():
    prediction = predict(request(diabetes_history="no", glucose_category="well_above_normal", diagnosed_hypertension="yes"))
    assert factor(prediction, "sex")["effect"] == "medium"
    assert factor(prediction, "smoking")["effect"] == "smaller"
    assert factor(prediction, "blood_pressure")["effect"] == "medium"
    assert factor(prediction, "glucose")["effect"] == "biggest"


def test_changeable_factors_get_a_what_if_and_conditions_get_a_note():
    smoking = factor(predict(request()), "smoking")
    assert smoking["changeable"] and smoking["risk_if_changed"] == 0.1
    assert smoking["change_hint"] == "If you stopped smoking"

    prediction = predict(request(diabetes_history="yes", diagnosed_hypertension="yes"))
    for key in ("glucose", "blood_pressure"):
        assert not factor(prediction, key)["changeable"]
        assert factor(prediction, key)["risk_if_changed"] is None
        assert "still protects your heart" in factor(prediction, key)["note"]


def test_light_smoking_is_not_counted_but_the_patient_is_told_it_still_harms():
    smoking = factor(predict(request(cigarettes_per_day="under_10")), "smoking")
    assert not smoking["applies"]
    assert "any smoking harms your heart" in smoking["note"]


def test_patient_facing_text_never_mentions_points():
    prediction = predict(request(age=60, diabetes_history="yes", diagnosed_hypertension="unsure", cigarettes_per_day="under_10"))
    explanation = prediction.explanation
    patient_text = explanation["summary"] + [
        str(f.get(field) or "") for f in explanation["score_card"]["factors"] for field in ("label", "note", "change_hint")
    ] + [f["plain_language"] for f in explanation["xai"]["top_factors"]]
    assert not any("point" in text.lower() for text in patient_text)


def test_prediction_is_tagged_with_the_score_card_method_and_card_version():
    prediction = predict(request())
    assert prediction.prediction_method == "fasterrisk_score_card"
    assert prediction.explanation["xai"]["method"] == "SCORE_CARD"
    assert prediction.explanation["score_card"]["card_version"] == score_card.CARD_VERSION
    assert prediction.explanation["score_card"]["rules"] == 8
    assert prediction.risk_level == "moderate"


def test_history_keeps_old_card_results_apart(monkeypatch):
    new = {"prediction_method": "fasterrisk_score_card", "explanation": predict(request()).model_dump()["explanation"]}
    old = {"prediction_method": "fasterrisk_score_card", "explanation": {"score_card": {"outcome": "10-year chance of coronary heart disease"}}}
    backup = {"prediction_method": "framingham_ascvd_inspired_screening_v1", "explanation": {}}
    monkeypatch.setattr(storage, "patient_assessment_history", lambda user_id: [new, old, backup])

    items = TestClient(app).get(f"/api/patient-assessments/history/{USER}").json()["items"]

    assert [item["score_card_version"] for item in items] == [score_card.CARD_VERSION, "chd10-6rule", None]
    # Stored methods are reported as they are: the version alone keeps the cards apart.
    assert [item["prediction_method"] for item in items] == [
        "fasterrisk_score_card", "fasterrisk_score_card", "framingham_ascvd_inspired_screening_v1"
    ]


def test_card_version_is_read_from_a_json_string_explanation():
    stored = {"prediction_method": "fasterrisk_score_card", "explanation": json.dumps({"score_card": {"card_version": "v-test"}})}
    assert score_card.card_version_of(stored) == "v-test"


# --- routing ---


BODY = {
    "user_id": USER, "age": 48, "sex": "male", "bp_input_type": "unknown", "cholesterol_input_type": "unknown",
    "smoking_status": "yes", "cigarettes_per_day": "10_or_more", "diagnosed_hypertension": "no",
}


def test_assessment_is_scored_by_the_card(monkeypatch):
    async def fake_card(req):
        return predict(req)

    monkeypatch.setattr(ml_client, "predict_score_card_patient_risk", fake_card)
    body = TestClient(app).post("/api/patient-assessments", json=BODY).json()
    assert body["prediction"]["prediction_method"] == "fasterrisk_score_card"
    assert "fallback_reason" not in body


def test_assessment_is_not_saved_when_server_ml_is_down(monkeypatch):
    async def unavailable(req):
        raise ConnectionError("server-ml unreachable")

    saved = []

    async def save(*args):
        saved.append(args)

    monkeypatch.setattr(ml_client, "predict_score_card_patient_risk", unavailable)
    monkeypatch.setattr(storage, "save_patient_assessment", save)
    response = TestClient(app).post("/api/patient-assessments", json=BODY)
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "SCORING_UNAVAILABLE"
    assert "unreachable" not in response.text  # internal errors are not shown
    assert saved == []


# --- action plans ---


def test_action_plan_drivers_come_from_the_card_heaviest_first():
    prediction = predict(request(diabetes_history="no", glucose_category="well_above_normal", diagnosed_hypertension="yes"))
    assessment = {"risk_category": "moderate", "missing_inputs": [], "explanation": json.loads(json.dumps(prediction.explanation))}
    drivers = shap_drivers(assessment)
    assert [key for key, _ in sorted(drivers.items(), key=lambda item: item[1].rank)] == ["glucose", "blood_pressure", "smoking"]
    assert drivers["smoking"].label == "Smoking 10 or more cigarettes a day"

    assessment_input = {"smoking_status": "yes", "glucose_category": "well_above_normal", "diagnosed_hypertension": "yes"}
    assert [f.key for f in ordered_factors(assessment, assessment_input)][:3] == ["glucose", "blood_pressure", "smoking"]


def test_diagnosed_hypertension_flags_blood_pressure_even_with_a_normal_reading():
    keys = {f.key for f in flagged_factors({}, {"systolic_bp": 118, "diastolic_bp": 76, "diagnosed_hypertension": "yes"})}
    assert "blood_pressure" in keys
    assert "blood_pressure" not in {f.key for f in flagged_factors({}, {"systolic_bp": 118, "diastolic_bp": 76})}
