"""Cholesterol and glucose are scored in mg/dL and worded in mmol/L, the unit Malaysian labs report."""

import pandas as pd
import pytest

from app.schemas import RiskPredictionRequest
from app.services import framingham_dataset, framingham_score, score_card
from app.services.dataset import FEATURE_COLUMNS
from app.services.risk_model import _build_explanation

PATIENT = {
    "sex": 1, "age": 55, "current_smoker": 0, "cigs_per_day": 0, "bp_meds": 0, "prevalent_stroke": 0, "prevalent_hyp": 0,
    "diabetes": 0, "tot_chol": 180, "sys_bp": 120, "dia_bp": 75, "bmi": 23, "heart_rate": 70, "glucose": 85,
}
RULE_LISTS = (score_card.CANDIDATE_RULES, framingham_dataset.CANDIDATE_RULES)


def comments(tot_chol: float) -> list[str]:
    return [line for line in _build_explanation(RiskPredictionRequest(**{**PATIENT, "tot_chol": tot_chol})) if "cholesterol" in line]


def test_the_cholesterol_comment_is_in_mmol():
    assert comments(247.5) == ["Total cholesterol of 6.4 mmol/L is high (6.2 mmol/L or higher)."]
    assert comments(239.8) == ["Total cholesterol of 6.2 mmol/L is high (6.2 mmol/L or higher)."]  # 6.2 typed in mmol/L
    assert comments(235.9) == []  # 6.1


@pytest.mark.parametrize("rules", RULE_LISTS)
def test_every_rule_label_is_in_mmol_and_agrees_with_its_threshold(rules):
    labels = {(getattr(rule, "feature", getattr(rule, "field", "")).lower().replace("_", ""), rule.threshold): rule.label for rule in rules}
    assert labels[("totchol", 200)] == "Total cholesterol 5.2 mmol/L or higher"
    assert labels[("totchol", 240)] == "Total cholesterol 6.2 mmol/L or higher"
    assert labels[("glucose", 100)] == "Glucose 5.6 mmol/L or higher"
    assert labels[("glucose", 126)] == "Glucose 7.0 mmol/L or higher"
    assert not any("mg/dL" in label for label in labels.values())


def test_the_patient_score_card_file_is_in_mmol():
    lines = {(item["field"], item["threshold"]): item["label"] for item in framingham_score.load_score_card()["items"]}
    assert lines[("totChol", 200)] == "Total cholesterol 5.2 mmol/L or higher"
    assert lines[("glucose", 126)] == "Glucose 7.0 mmol/L or higher"


def test_a_card_trained_before_the_change_shows_the_new_label():
    """The trained file keeps the wording of the day it was trained; the points must not need retraining."""
    card = score_card.ScoreCardModel()
    card.rules = [(score_card.Rule("tot_chol", 200, "Total cholesterol 200 mg/dL or higher"), 2), (score_card.Rule("age", 51, "Age 51 or older"), 3)]
    (cholesterol, age) = card.breakdown(pd.DataFrame([{**PATIENT, "tot_chol": 250}])[FEATURE_COLUMNS])
    assert cholesterol["label"] == "Total cholesterol 5.2 mmol/L or higher"
    assert (cholesterol["points"], cholesterol["applies"], cholesterol["threshold"]) == (2, True, 200)
    assert age["label"] == "Age 51 or older"  # a rule that is no longer offered keeps its own wording
