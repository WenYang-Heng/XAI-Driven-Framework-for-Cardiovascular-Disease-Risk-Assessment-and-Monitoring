"""The Tehran model in the service: main model on the clinician side, beside the Framingham models."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.schemas import DriftRequest, RiskPredictionRequest
from app.services import estimate_context, monitoring, tehran_model as tehran
from app.services import risk_model as risk
from app.services.batch_prediction import predict_batch

client = TestClient(app)
FRAMINGHAM_ONLY = dict(sex=1, age=55, current_smoker=1, cigs_per_day=20, bp_meds=1, prevalent_stroke=0, prevalent_hyp=1, diabetes=0,
                       tot_chol=232, sys_bp=148, dia_bp=90, bmi=26, heart_rate=72, glucose=112)
MAN = {**FRAMINGHAM_ONLY, "hdl": 42, "prevalent_chd": 0}


def predict(**changes):
    return risk.predict_risk(RiskPredictionRequest(**{"model_name": "tehran_network", **MAN, **changes}))


# --- The saved files ---


def test_saved_weights_give_the_same_risks_as_the_training_code():
    from scripts.tlgs_risk_model import DirectionNetwork

    people = tehran.study_people().sample(200, random_state=1)
    trained = DirectionNetwork.from_dict(json.loads(tehran.NETWORK_PATH.read_text()))
    np.testing.assert_allclose(tehran.load_model().predict_proba(people)[:, 1], trained.risk(people), atol=1e-12)


def test_study_table_is_the_one_the_report_describes_and_identifies_nobody():
    people = tehran.study_people()
    assert (len(people), people["cvd"].sum(), people["age"].min()) == (6147, 743, 30)
    assert (len(tehran.training_people()), len(tehran.test_people()), len(tehran.at_risk_people())) == (2244, 549, 2793)
    assert set(people) == {*tehran.load_model().inputs, "cvd", "at_risk", "held_out", "fold", "unseen_risk"}


def test_model_meets_the_target_on_families_it_never_saw():
    metrics = risk.get_model_metrics("tehran_network")
    assert metrics.sensitivity_recall >= 0.70 and metrics.specificity >= 0.60
    assert metrics.auc_roc >= 0.70
    assert abs(metrics.calibration_metrics.mean_predicted_risk - metrics.calibration_metrics.observed_rate) <= 0.02
    assert sum(metrics.confusion_matrix.model_dump().values()) == 549
    assert "549" in metrics.evaluated_on and "Tehran" in metrics.evaluated_on


def test_framingham_metrics_say_who_they_are_about():
    assert "746" in risk.get_model_metrics("logistic_regression").evaluated_on


# --- One prediction ---


def test_prediction_is_explained_with_the_models_own_ten_inputs():
    result = predict()
    assert result.model_version == "tehran-cvd10-tehran_network"
    for method in (result.xai.shap, result.xai.lime):
        assert [item.feature for item in method.contributions] == tehran.load_model().inputs
    total = result.xai.shap.base_value + sum(item.value for item in result.xai.shap.contributions)
    assert total == pytest.approx(result.risk_score, abs=0.00007)


@pytest.mark.parametrize("change,direction", [
    ({"hdl": 60}, -1), ({"hdl": 28}, 1), ({"age": 65}, 1), ({"glucose": 160}, 1), ({"diabetes": 1}, 1), ({"sys_bp": 170}, 1),
    ({"tot_chol": 290}, 1), ({"current_smoker": 0, "cigs_per_day": 0}, -1), ({"prevalent_chd": 1}, 1), ({"prevalent_stroke": 1}, 1),
])
def test_each_input_moves_the_estimate_the_right_way(change, direction):
    assert (predict(**change).risk_score - predict().risk_score) * direction > 0


def test_inputs_the_study_did_not_record_change_nothing():
    assert predict(dia_bp=70, bmi=40, heart_rate=110, cigs_per_day=3, prevalent_hyp=0).risk_score == predict().risk_score


def test_earlier_stroke_and_heart_disease_are_one_question():
    assert predict(prevalent_chd=1).risk_score == predict(prevalent_stroke=1).risk_score == predict(prevalent_chd=1, prevalent_stroke=1).risk_score


@pytest.mark.parametrize("missing", ["hdl", "prevalent_chd"])
def test_the_two_new_inputs_are_needed_for_this_model_only(missing):
    values = {name: value for name, value in MAN.items() if name != missing}
    response = client.post("/predict", json={**values, "model_name": "tehran_network"})
    assert response.status_code == 422 and missing in response.text
    assert client.post("/predict", json={**values, "model_name": "logistic_regression"}).status_code == 200


FRAMINGHAM_ONLY_INPUTS = ("cigs_per_day", "prevalent_hyp", "bmi", "heart_rate")
SHORT = {name: value for name, value in MAN.items() if name not in FRAMINGHAM_ONLY_INPUTS}


def short(**changes):
    return RiskPredictionRequest(**{"model_name": "tehran_network", **SHORT, **changes})


def test_the_inputs_this_model_does_not_read_can_be_left_out():
    assert risk.predict_risk(short()).risk_score == predict().risk_score
    assert risk.predict_risk(short()).xai == predict().xai
    assert estimate_context.get_estimate_context(short()) == context()
    assert client.post("/predict", json={**SHORT, "model_name": "tehran_network"}).status_code == 200


@pytest.mark.parametrize("model_name", ["logistic_regression", "random_forest", "xgboost", "neural_network", "fasterrisk"])
def test_a_framingham_model_refuses_instead_of_guessing_what_is_missing(model_name):
    response = client.post("/predict", json={**SHORT, "model_name": model_name})
    assert response.status_code == 422
    assert all(name in response.text for name in FRAMINGHAM_ONLY_INPUTS)


def test_diastolic_pressure_is_always_needed():
    # The estimate does not use it, but the rule for very high blood pressure does.
    values = {name: value for name, value in SHORT.items() if name != "dia_bp"}
    assert client.post("/predict", json={**values, "model_name": "tehran_network"}).status_code == 422


def test_notes_do_not_mention_what_was_not_recorded():
    notes = risk.predict_risk(short()).explanation
    assert "Current smoking is a modifiable factor that raises cardiovascular risk." in notes
    assert not any("None" in note or "BMI" in note or "cigarettes" in note for note in notes)


def test_framingham_models_ignore_the_two_new_inputs():
    before = risk.predict_risk(RiskPredictionRequest(**FRAMINGHAM_ONLY))
    after = risk.predict_risk(RiskPredictionRequest(**{**MAN, "hdl": 25, "prevalent_chd": 1}))
    assert after.risk_score == before.risk_score and after.xai == before.xai


def test_notes_on_the_readings():
    assert not any("HDL" in note for note in predict().explanation)
    assert "HDL cholesterol of 0.9 mmol/L is low (below 1.0 mmol/L for men)." in predict(hdl=35).explanation
    assert "HDL cholesterol of 1.1 mmol/L is low (below 1.2 mmol/L for women)." in predict(hdl=42, sex=0).explanation
    assert any("Earlier heart disease" in note for note in predict(prevalent_chd=1).explanation)
    young = " ".join(predict(age=25).explanation)
    assert "isn't enough data to estimate 10-year risk under age 30" in young and "extrapolation" not in young


# --- Only the model that is asked for ---


@pytest.mark.parametrize("path", ["/predict/scores", "/api/v1/predict/scores"])
def test_there_is_no_way_to_run_every_model_at_once(path):
    assert client.post(path, json=MAN).status_code == 404


# --- Batch files ---


def test_batch_rows_need_the_two_new_columns_for_this_model_only():
    done = predict_batch(pd.DataFrame([MAN]), "tehran_network").results[0]
    assert done.status == "success" and done.risk_score == predict().risk_score
    assert predict_batch(pd.DataFrame([FRAMINGHAM_ONLY]), "logistic_regression").results[0].status == "success"
    failed = predict_batch(pd.DataFrame([FRAMINGHAM_ONLY]), "tehran_network").results[0]
    assert failed.status == "failed" and "hdl, prevalent_chd" in failed.error_message


def test_a_batch_file_needs_only_the_columns_its_model_reads():
    done = predict_batch(pd.DataFrame([SHORT]), "tehran_network").results[0]
    assert done.status == "success" and done.risk_score == predict().risk_score
    # Columns this model does not read are ignored, blank or not.
    spare = predict_batch(pd.DataFrame([{**MAN, "bmi": None, "heart_rate": 9999}]), "tehran_network").results[0]
    assert spare.status == "success" and spare.risk_score == done.risk_score
    failed = predict_batch(pd.DataFrame([{**SHORT, "hdl": 42}]), "logistic_regression").results[0]
    assert failed.status == "failed" and "cigs_per_day, prevalent_hyp, bmi, heart_rate" in failed.error_message


# --- Context ---


def context(**changes):
    return estimate_context.get_estimate_context(RiskPredictionRequest(**{"model_name": "tehran_network", **MAN, **changes}))


def test_context_adds_up_from_a_typical_person_in_the_tehran_study():
    result = context()
    factors = {item.factor: item.value for item in result.peers.effects}
    assert set(factors) == {"blood_pressure", "smoking", "cholesterol", "hdl", "glucose"}
    assert result.risk_score == predict().risk_score
    assert result.peers.typical_risk + sum(factors.values()) == pytest.approx(result.risk_score, abs=0.00007)
    people = tehran.without_earlier_disease()
    assert result.peers.count == ((people["sex"] == 1) & people["age"].between(52, 58)).sum()


def test_similar_estimates_come_from_people_without_earlier_disease():
    record, people = context().track_record, tehran.without_earlier_disease()
    similar = people[people["unseen_risk"].between(record.low, record.high)]
    assert (record.people, record.events) == (len(similar), similar["cvd"].sum())


@pytest.mark.parametrize("age,available", [(29, False), (30, True), (79, True), (80, False)])
def test_context_only_at_ages_with_enough_people_to_compare_with(age, available):
    assert context(age=age).available is available


@pytest.mark.parametrize("sex", [0, 1])
@pytest.mark.parametrize("age", range(30, 80))
def test_there_are_enough_peers_at_every_age(sex, age):
    assert len(estimate_context.peers_for(sex, age, "tehran_network")) >= estimate_context.MIN_PEERS


# --- Charts and monitoring ---


def test_global_chart_ranks_the_models_own_inputs(monkeypatch):
    monkeypatch.setattr(risk, "_global_shap_sample", lambda people: people.head(3))
    chart = risk.compute_global_shap("tehran_network")
    assert chart.generation_status == "completed" and chart.dataset_name == tehran.DATASET_NAME
    assert {item.feature for item in chart.feature_importance} == set(tehran.load_model().inputs)
    assert {item.feature: item.display_name for item in chart.feature_importance}["earlier_disease"] == "Earlier Heart Disease or Stroke"


def test_fairness_uses_estimates_from_models_that_never_saw_the_family():
    result = monitoring.compute_fairness("tehran_network")
    assert result.sample_size == 2793
    assert [group.sample_size for group in result.attributes[0].groups] == [
        (tehran.at_risk_people()["sex"] == sex).sum() for sex in (0, 1)
    ]


def test_drift_compares_with_the_people_the_chosen_model_learned_from():
    record = {**MAN, "day": "2026-12-27", "prevalent_stroke": 1}
    result = monitoring.compute_drift(DriftRequest(model_name="tehran_network", records=[record]))
    assert result.training_size == 2244
    features = {item.feature: item for item in result.features}
    assert set(features) == set(tehran.load_model().inputs)
    assert features["earlier_disease"].current_mean == 1 and features["earlier_disease"].kind == "binary"
    assert monitoring.compute_drift(DriftRequest(records=[record])).training_size == 2984


def test_drift_leaves_out_assessments_saved_before_the_new_inputs():
    records = [{**inputs, "day": "2026-12-27"} for inputs in (MAN, FRAMINGHAM_ONLY, FRAMINGHAM_ONLY)]
    result = monitoring.compute_drift(DriftRequest(model_name="tehran_network", records=records))
    assert (result.current_size, result.left_out) == (1, 2)
    everyone = monitoring.compute_drift(DriftRequest(records=records))
    assert (everyone.current_size, everyone.left_out) == (3, 0)


def test_drift_counts_a_record_only_when_it_has_every_input_the_model_reads():
    records = [{**inputs, "day": "2026-12-29"} for inputs in (MAN, SHORT, dict.fromkeys(FRAMINGHAM_ONLY_INPUTS) | SHORT)]
    tehran_result = monitoring.compute_drift(DriftRequest(model_name="tehran_network", records=records))
    assert (tehran_result.current_size, tehran_result.left_out) == (3, 0)
    framingham_result = monitoring.compute_drift(DriftRequest(records=records))
    assert (framingham_result.current_size, framingham_result.left_out) == (1, 2)


@pytest.mark.parametrize("group,row", [
    (tehran.study_people, "Everyone aged 30+"),
    (lambda: tehran.at_risk_people().query("earlier_disease == 0"), "Same group without earlier heart disease or stroke"),  # the people who are shown a percentage
])
def test_figures_quoted_in_the_readme(group, row):
    people = group()
    had_event, flagged = people["cvd"] == 1, people["unseen_risk"] >= 0.2
    found, left_out = flagged[had_event].mean(), (~flagged[~had_event]).mean()

    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
    assert f"| {row} ({len(people):,}, {had_event.sum()} events) | {found:.1%} | {left_out:.1%} |" in readme


# --- The patient side asks for the estimate and its reasons in one request ---


@pytest.mark.parametrize("changes", [{}, {"sys_bp": 112, "current_smoker": 0, "tot_chol": 170, "glucose": 85}, {"age": 71, "diabetes": 1}, {"age": 85}, {"sex": 0, "age": 33}])
def test_the_comparison_has_the_same_estimate_and_band_as_the_prediction(changes):
    body = {"model_name": "tehran_network", **MAN, **changes}
    context, predicted = client.post("/predict/context", json=body).json(), client.post("/predict", json=body).json()
    for name in ("risk_score", "risk_level", "model_version"):
        assert context[name] == predicted[name]


def test_several_what_ifs_are_scored_at_once_exactly_like_single_predictions():
    people = {"baseline": {}, "quit": {"current_smoker": 0}, "both": {"current_smoker": 0, "sys_bp": 125}}
    body = {"scenarios": [{"name": name, "inputs": {"model_name": "tehran_network", **MAN, **changes}} for name, changes in people.items()]}
    results = {item["name"]: item for item in client.post("/predict/scenarios", json=body).json()["results"]}
    for name, changes in people.items():
        predicted = predict(**changes)
        assert (results[name]["risk_score"], results[name]["risk_level"], results[name]["model_version"]) == (predicted.risk_score, predicted.risk_level, predicted.model_version)
    assert client.post("/predict/scenarios", json={"scenarios": []}).status_code == 422
