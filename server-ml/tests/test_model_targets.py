"""NFR-02: every model clinicians can see separates people well enough and its average risk matches what happened."""
import pytest

from app.services.risk_model import get_evaluation_split, get_model_metrics


@pytest.mark.parametrize("name", ["logistic_regression", "random_forest", "xgboost", "neural_network"])
def test_clinical_models_meet_nfr_02(name):
    metrics = get_model_metrics(name)

    assert metrics.auc_roc >= 0.70
    assert abs(metrics.calibration_metrics.mean_predicted_risk - metrics.calibration_metrics.observed_rate) <= 0.02


def test_metrics_report_both_risk_cut_offs():
    metrics = get_model_metrics("logistic_regression")
    _, _, _, events = get_evaluation_split()

    assert metrics.calibration_metrics.observed_rate == round(float(events.mean()), 4)
    assert metrics.moderate_cutoff.decision_threshold == 0.10
    # Flagging people earlier finds more events and raises more false alarms.
    assert metrics.moderate_cutoff.sensitivity_recall > metrics.sensitivity_recall
    assert metrics.moderate_cutoff.specificity < metrics.specificity
