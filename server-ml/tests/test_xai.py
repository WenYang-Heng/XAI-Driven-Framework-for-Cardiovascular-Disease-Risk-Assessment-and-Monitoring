from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.schemas import FeatureContribution, RiskPredictionRequest
from app.services import risk_model as risk
from app.services.batch_prediction import predict_batch


LOW = dict(age=35, sex=0, current_smoker=0, cigs_per_day=0, bp_meds=0, prevalent_stroke=0,
           prevalent_hyp=0, diabetes=0, sys_bp=110, dia_bp=70, bmi=22, glucose=85, tot_chol=165, heart_rate=65)
HIGH = dict(LOW, age=64, sex=1, current_smoker=1, cigs_per_day=20, prevalent_hyp=1, diabetes=1,
            sys_bp=160, dia_bp=96, glucose=160, tot_chol=270, bmi=32)


def contributions(**features):
    return [FeatureContribution(feature=name, value=value) for name, value in features.items()]


@pytest.mark.parametrize("up,down", [(True, True), (True, False), (False, True), (False, False)])
def test_summary_only_names_drivers_with_the_reported_direction(up, down):
    shap = contributions(age=0.1 if up else 0, bmi=-0.05 if down else 0, prevalent_stroke=0)
    summary = " ".join(risk._build_xai_summary("low", shap, []))
    assert ("Age increased the estimate" in summary) == up
    assert ("BMI decreased the estimate" in summary) == down
    assert ("increased" in summary) == up
    assert ("decreased" in summary) == down
    assert "Previous Stroke" not in summary
    assert ("differed from zero" in summary) == (not up and not down)


def test_summary_compares_top_magnitudes_and_reports_conflicts():
    shap = contributions(age=-0.2, sex=0.1, glucose=-0.06, sys_bp=0.01, bmi=0)
    lime = contributions(age=-0.15, sex=-0.18, sys_bp=0.08, bmi=0)
    summary = " ".join(risk._build_xai_summary("high", shap, lime))
    assert "agree on the direction of Age." in summary
    assert "opposite directions for Sex." in summary
    assert "BMI" not in summary


def test_summary_does_not_infer_agreement_from_negligible_weights():
    shap = contributions(age=0.03, glucose=-0.04)
    lime = contributions(age=0.0001, glucose=0.0003)
    summary = " ".join(risk._build_xai_summary("low", shap, lime))
    assert "agree on" not in summary
    assert "opposite directions" not in summary


@pytest.mark.parametrize("name", ["logistic_regression", "neural_network", "random_forest", "xgboost"])
def test_parallel_explanations_belong_to_each_patient(name):
    requests = [RiskPredictionRequest(model_name=name, **features) for features in (LOW, HIGH)]
    reference = [risk.predict_risk(request) for request in requests]
    assert reference[0].risk_score != reference[1].risk_score
    barrier = Barrier(2, timeout=30)

    def predict(index):
        barrier.wait()
        return risk.predict_risk(requests[index])

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(predict, [0, 1, 0, 1]))
    for i, result in enumerate(results):
        expected = reference[i % 2]
        assert result.risk_score == expected.risk_score
        assert result.xai.shap == expected.xai.shap
        assert result.xai.lime == expected.xai.lime
        for method in (result.xai.shap, result.xai.lime):
            assert [item.feature for item in method.contributions] == risk.FEATURE_COLUMNS
            assert all(np.isfinite(item.value) for item in method.contributions)
        shap = result.xai.shap
        assert shap.final_value == result.risk_score
        total = shap.base_value + sum(item.value for item in shap.contributions)
        assert total == pytest.approx(expected.risk_score, abs=0.00007)


@pytest.mark.parametrize("fail", [True, False])
def test_kernel_sampling_restores_numpy_state(fail):
    def sample(inputs, **kwargs):
        draws = np.random.permutation(inputs.shape[1])
        if fail:
            raise RuntimeError("Sampling failed")
        return draws

    explainer = SimpleNamespace(shap_values=sample)
    inputs = np.zeros((1, len(risk.FEATURE_COLUMNS)))
    previous = np.random.get_state()
    if fail:
        with pytest.raises(RuntimeError, match="Sampling failed"):
            risk._kernel_shap_values(explainer, inputs)
    else:
        first = risk._kernel_shap_values(explainer, inputs)
        np.testing.assert_array_equal(first, risk._kernel_shap_values(explainer, inputs))
    np.testing.assert_equal(previous, np.random.get_state())


def test_recomputed_kernel_chart_has_repeatable_ranking_and_weights(monkeypatch):
    sample = pd.DataFrame([LOW, HIGH], columns=risk.FEATURE_COLUMNS)
    monkeypatch.setattr(risk, "_global_shap_sample", lambda _: sample)
    first = risk.compute_global_shap("logistic_regression")
    second = risk.compute_global_shap("logistic_regression")
    assert first.generation_status == second.generation_status == "completed"
    assert first.samples_explained == 2
    assert len(first.feature_importance) == len(risk.FEATURE_COLUMNS)
    assert first.feature_importance == second.feature_importance


@pytest.mark.parametrize("failure", ["library", "wrong_total", "wrong_shape", "nonfinite"])
def test_invalid_shap_is_never_substituted_or_saved_as_success(monkeypatch, failure):
    def broken(*args, **kwargs):
        if failure == "library":
            raise RuntimeError("sensitive details")
        if failure == "wrong_shape":
            return np.zeros((1, 13))
        return np.full((1, 14), np.nan if failure == "nonfinite" else 0.0)

    monkeypatch.setattr(risk, "_kernel_shap_explainer", lambda model, background: SimpleNamespace(
        expected_value=0.5, shap_values=broken,
    ))
    response = TestClient(app).post("/predict", json=LOW)
    assert response.status_code == 503
    assert "SHAP" in response.json()["detail"]
    assert "sensitive details" not in response.text
    row = predict_batch(pd.DataFrame([LOW]), "logistic_regression").results[0]
    assert row.status == "failed" and row.xai is None


@pytest.mark.parametrize("last", [[], [(12, 0)], [(13, np.inf)]])
def test_invalid_lime_weights_are_rejected(monkeypatch, last):
    weights = [(i, 0) for i in range(13)] + last
    fake = SimpleNamespace(explain_instance=lambda **kwargs: SimpleNamespace(local_exp={1: weights}))
    monkeypatch.setattr(risk, "_lime_explainer", lambda background: fake)
    with pytest.raises(ValueError):
        risk._build_lime_explanation("logistic_regression", None, pd.DataFrame([LOW], columns=risk.FEATURE_COLUMNS))


def test_previous_outcome_model_cannot_be_explained_as_current(tmp_path, monkeypatch):
    monkeypatch.setattr(risk, "MODEL_ARTIFACT_DIR", tmp_path)
    name = "logistic_regression"
    risk._save_model_artifact(name, "current")
    assert risk._load_model_artifact(name) == "current"
    path = risk._model_artifact_path(name)
    artifact = risk.joblib.load(path)
    artifact["model_version"] = f"framingham-chd10-{name}"
    risk.joblib.dump(artifact, path)
    assert risk._load_model_artifact(name) is None


def test_network_saved_with_the_old_settings_is_retrained(tmp_path, monkeypatch):
    monkeypatch.setattr(risk, "MODEL_ARTIFACT_DIR", tmp_path)
    for name in ("neural_network", "logistic_regression"):
        risk._save_model_artifact(name, "current")
        assert risk._load_model_artifact(name) == "current"
        path = risk._model_artifact_path(name)
        artifact = risk.joblib.load(path)
        artifact["training_strategy"] = "framingham-cvd10-complete-rows-v4"
        risk.joblib.dump(artifact, path)
    assert risk._load_model_artifact("neural_network") is None
    # The other models did not change, so their saved files stay valid.
    assert risk._load_model_artifact("logistic_regression") == "current"
