import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.schemas import RiskPredictionRequest
from app.services import estimate_context as context
from app.services import risk_model as risk


MAN = dict(sex=1, age=58, current_smoker=1, cigs_per_day=15, bp_meds=0, prevalent_stroke=0, prevalent_hyp=1,
           diabetes=0, tot_chol=247, sys_bp=148, dia_bp=92, bmi=28.4, heart_rate=72, glucose=92)
CLINICAL_MODELS = ["logistic_regression", "random_forest", "xgboost", "neural_network"]


def explain(model_name="logistic_regression", **changes):
    return context.get_estimate_context(RiskPredictionRequest(model_name=model_name, **{**MAN, **changes}))


def effects(result):
    return {item.factor: item.value for item in result.peers.effects}


@pytest.mark.parametrize("model_name", CLINICAL_MODELS)
def test_effects_add_up_from_a_typical_person_to_the_estimate(model_name):
    result = explain(model_name)
    request = RiskPredictionRequest(model_name=model_name, **MAN)
    estimate = risk.get_model(model_name).predict_proba(risk.input_frame(request))[0][1]
    assert result.risk_score == round(float(estimate), 4)
    assert result.peers.typical_risk + sum(effects(result).values()) == pytest.approx(result.risk_score, abs=0.00006)


def test_every_input_except_age_sex_and_stroke_belongs_to_one_factor():
    grouped = [feature for features in context.FACTORS.values() for feature in features]
    assert sorted(grouped) == sorted(set(risk.FEATURE_COLUMNS) - {"age", "sex", "prevalent_stroke"})


def test_effects_match_a_linear_model_worked_out_by_hand():
    # For a purely additive model a factor's effect is its weight times the distance from the peers' average.
    weights = {"sys_bp": 0.001, "dia_bp": 0.002, "cigs_per_day": 0.003, "tot_chol": 0.0002}

    class Additive:
        def predict_proba(self, frame):
            score = 0.05 + sum(frame[name].to_numpy(dtype=float) * weight for name, weight in weights.items())
            return np.column_stack([1 - score, score])

    peers = pd.DataFrame([MAN, {**MAN, "sys_bp": 120, "dia_bp": 80, "cigs_per_day": 0, "tot_chol": 200}])[risk.FEATURE_COLUMNS]
    typical, values = context.factor_effects(Additive(), pd.DataFrame([MAN])[risk.FEATURE_COLUMNS], peers)
    assert typical == pytest.approx(0.05 + 134 * 0.001 + 86 * 0.002 + 7.5 * 0.003 + 223.5 * 0.0002)
    assert values["blood_pressure"] == pytest.approx(14 * 0.001 + 6 * 0.002)
    assert values["smoking"] == pytest.approx(7.5 * 0.003)
    assert values["cholesterol"] == pytest.approx(23.5 * 0.0002)
    assert values["bmi"] == values["heart_rate"] == values["glucose"] == pytest.approx(0)


def test_peers_are_training_patients_of_the_same_sex_and_similar_age():
    X_train, _, _, _ = risk.get_evaluation_split()
    peers = context.peers_for(sex=1, age=58)
    assert len(peers) == ((X_train["sex"] == 1) & X_train["age"].between(55, 61)).sum()
    assert set(peers["sex"]) == {1}
    # Everyone gets the patient's age, so age itself never shows up as a difference.
    assert set(peers["age"]) == {58}
    assert X_train["age"].nunique() > 1  # the shared training data was not changed


@pytest.mark.parametrize("sex", [0, 1])
@pytest.mark.parametrize("age", range(32, 71))
def test_there_are_enough_peers_at_every_age_in_the_study(sex, age):
    assert len(context.peers_for(sex, age)) >= context.MIN_PEERS


@pytest.mark.parametrize("age", [25, 31, 71, 85])
def test_no_comparison_outside_the_ages_studied(age):
    result = explain(age=age)
    assert result.available is False
    assert result.reason == "age_outside_study"
    assert result.peers is None and result.model_range is None and result.track_record is None


def test_model_range_surrounds_the_estimate_and_is_only_for_logistic_regression():
    result = explain()
    assert result.model_range.low < result.risk_score < result.model_range.high
    assert result.model_range.refits == context.REFITS
    assert explain("random_forest").model_range is None


def test_model_range_surrounds_the_estimate_for_real_patients():
    _, X_test, _, _ = risk.get_evaluation_split()
    model = risk.get_model("logistic_regression")
    outside = 0
    for _, row in X_test.sample(200, random_state=1).iterrows():
        frame = pd.DataFrame([row])[risk.FEATURE_COLUMNS]
        low, high = context.refit_range(frame)
        outside += not low <= model.predict_proba(frame)[0, 1] <= high
    assert outside == 0


def test_track_record_counts_held_out_estimates():
    record = explain().track_record
    _, _, y_train, _ = risk.get_evaluation_split()
    estimates = risk.held_out_estimates("logistic_regression")
    similar = (estimates >= record.low) & (estimates <= record.high)
    assert (record.low, record.high) == (0.25, 0.35)
    assert record.people == similar.sum() >= context.MIN_SIMILAR
    assert record.events == y_train.to_numpy()[similar].sum()
    assert 0 < record.events < record.people


@pytest.mark.parametrize("score,window", [(0.004, (0, 1)), (0.03, (2, 4)), (0.102, (8, 12)), (0.297, (25, 35)), (0.96, (80, 100))])
def test_similar_estimates_are_judged_in_proportion_to_the_estimate(score, window):
    assert context.similar_window(score) == window


def test_no_track_record_when_too_few_people_had_a_similar_estimate():
    result = explain(age=69, sys_bp=210, dia_bp=120, cigs_per_day=40, glucose=300, diabetes=1)
    assert result.risk_score > 0.6
    assert result.track_record is None
    assert result.peers is not None


def test_cross_validation_metrics_did_not_change():
    # They now share their folds with the track record. The values are those published in the README.
    metrics = risk.get_cross_validation_metrics("logistic_regression")
    assert metrics.folds == 5
    assert metrics.auc_roc_mean == pytest.approx(0.783, abs=0.001)


def test_the_endpoint_returns_the_context():
    response = TestClient(app).post("/predict/context", json=MAN)
    assert response.status_code == 200
    body = response.json()
    assert body["available"] is True and body["model_name"] == "logistic_regression"
    assert body["peers"]["count"] > 100
    assert {item["factor"] for item in body["peers"]["effects"]} == set(context.FACTORS)
