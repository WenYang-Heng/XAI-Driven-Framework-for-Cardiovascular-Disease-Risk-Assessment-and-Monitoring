"""Points-based risk score card learned with FasterRisk (Liu et al., NeurIPS 2022).

The card is a handful of yes/no rules ("field >= threshold"), each worth a whole
number of points. A patient's risk is

    risk = 1 / (1 + exp(-(intercept + total_points) / multiplier))

FasterRisk only picks the rules and their points; it is needed to *train* the
card, not to use it. A trained card is plain numbers, so it pickles like the
other models and predicts without the fasterrisk package installed.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from app.services.dataset import FEATURE_COLUMNS


@dataclass(frozen=True)
class Rule:
    """A yes/no question about one input: is `feature` >= `threshold`?"""

    feature: str
    threshold: float
    label: str


# Clinically readable cut-offs FasterRisk can choose from, so every line on the
# final card makes sense to a clinician. Yes/no fields use a threshold of 1. Cholesterol and
# glucose thresholds are in mg/dL, the unit of the data; their labels are in mmol/L.
CANDIDATE_RULES = [
    Rule("sex", 1, "Male"),
    Rule("age", 40, "Age 40 or older"),
    Rule("age", 45, "Age 45 or older"),
    Rule("age", 50, "Age 50 or older"),
    Rule("age", 55, "Age 55 or older"),
    Rule("age", 60, "Age 60 or older"),
    Rule("age", 65, "Age 65 or older"),
    Rule("current_smoker", 1, "Current smoker"),
    Rule("cigs_per_day", 10, "Smokes 10+ cigarettes a day"),
    Rule("cigs_per_day", 20, "Smokes 20+ cigarettes a day"),
    Rule("bp_meds", 1, "Takes blood pressure medication"),
    Rule("prevalent_stroke", 1, "Has had a stroke"),
    Rule("prevalent_hyp", 1, "Diagnosed with hypertension"),
    Rule("diabetes", 1, "Has diabetes"),
    Rule("tot_chol", 200, "Total cholesterol 5.2 mmol/L or higher"),
    Rule("tot_chol", 240, "Total cholesterol 6.2 mmol/L or higher"),
    Rule("sys_bp", 120, "Systolic BP 120 mmHg or higher"),
    Rule("sys_bp", 130, "Systolic BP 130 mmHg or higher"),
    Rule("sys_bp", 140, "Systolic BP 140 mmHg or higher"),
    Rule("sys_bp", 160, "Systolic BP 160 mmHg or higher"),
    Rule("dia_bp", 80, "Diastolic BP 80 mmHg or higher"),
    Rule("dia_bp", 90, "Diastolic BP 90 mmHg or higher"),
    Rule("dia_bp", 100, "Diastolic BP 100 mmHg or higher"),
    Rule("bmi", 25, "BMI 25 or higher (overweight)"),
    Rule("bmi", 30, "BMI 30 or higher (obese)"),
    Rule("heart_rate", 90, "Resting heart rate 90 bpm or higher"),
    Rule("glucose", 100, "Glucose 5.6 mmol/L or higher"),
    Rule("glucose", 126, "Glucose 7.0 mmol/L or higher"),
]

_LABELS = {(rule.feature, rule.threshold): rule.label for rule in CANDIDATE_RULES}


def current_label(rule: Rule) -> str:
    """A trained card keeps the labels of the day it was trained. Show today's wording, so rewording a rule needs no
    retraining."""
    return _LABELS.get((rule.feature, rule.threshold), rule.label)


# Number of rules on the card. 5-fold CV on the training split (10-year CVD outcome): AUC 0.731
# with 4 rules, 0.749 with 5, 0.748 with 6, 0.755 with 7 (adds smoking), 0.757 with 8 (adds BMI).
# The differences from 5 upwards are inside the fold-to-fold spread (about 0.02-0.03), so the
# size is a clinical choice: 7 or 8 rules bring in smoking and BMI at no cost in accuracy.
CARD_SIZE = 6
MIN_POINTS, MAX_POINTS = -5, 5


class ScoreCardModel:
    """Scikit-learn style wrapper (fit / predict_proba) around a FasterRisk score card."""

    def __init__(self, card_size: int = CARD_SIZE) -> None:
        self.card_size = card_size
        self.intercept = 0.0
        self.multiplier = 1.0
        self.rules: list[tuple[Rule, int]] = []  # only the rules that got non-zero points

    def fit(self, X: pd.DataFrame, y: pd.Series) -> "ScoreCardModel":
        from fasterrisk.fasterrisk import RiskScoreOptimizer

        optimizer = RiskScoreOptimizer(
            X=self._binarize(X, CANDIDATE_RULES).astype(float),
            y=np.where(np.asarray(y) == 1, 1, -1),  # FasterRisk expects labels of +1 / -1
            k=self.card_size,
            lb=MIN_POINTS,
            ub=MAX_POINTS,
        )
        optimizer.optimize()
        multiplier, intercept, coefficients = optimizer.get_models(model_index=0)  # lowest training loss

        self.multiplier = float(multiplier)
        self.intercept = float(intercept)
        self.rules = [(rule, int(points)) for rule, points in zip(CANDIDATE_RULES, coefficients) if points != 0]
        return self

    def total_points(self, X: pd.DataFrame) -> np.ndarray:
        rules = [rule for rule, _ in self.rules]
        points = np.array([points for _, points in self.rules], dtype=float)
        return self._binarize(X, rules) @ points

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        risk = self.points_to_risk(self.total_points(X))
        return np.column_stack([1 - risk, risk])

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return (self.predict_proba(X)[:, 1] >= 0.5).astype(int)

    def points_to_risk(self, total_points: np.ndarray | float) -> np.ndarray:
        return 1 / (1 + np.exp(-(self.intercept + np.asarray(total_points, dtype=float)) / self.multiplier))

    def breakdown(self, patient: pd.DataFrame) -> list[dict]:
        """Each card line for one patient, and whether the patient gets its points."""
        values = patient[FEATURE_COLUMNS].iloc[0]
        return [
            {
                "feature": rule.feature,
                "threshold": rule.threshold,
                "label": current_label(rule),
                "points": points,
                "applies": bool(values[rule.feature] >= rule.threshold),
            }
            for rule, points in self.rules
        ]

    def score_range(self) -> range:
        points = [points for _, points in self.rules]
        return range(sum(p for p in points if p < 0), sum(p for p in points if p > 0) + 1)

    def _binarize(self, X: pd.DataFrame, rules: list[Rule]) -> np.ndarray:
        """One 0/1 column per rule."""
        values = X[FEATURE_COLUMNS]
        return np.column_stack([(values[rule.feature] >= rule.threshold).to_numpy(dtype=int) for rule in rules])


# =========================
# SCORE BANDS + SCORE TABLE
# =========================
# Points that make up each risk band: low under 10%, moderate 10-20%, high above 20%, the cut-offs
# Dr. Nor Ashikin confirmed (6 Nov 2026). On this card 6 points = 7.8%, 7 = 10.8%, 9 = 19.6% and
# 10 = 25.8%. These ranges belong to this card: re-derive them whenever the card is retrained
# (tests/test_api.py checks that they still agree with the card's points-to-risk table).
SCORE_BANDS: list[tuple[str, int, int | None]] = [("low", 0, 6), ("moderate", 7, 9), ("high", 10, None)]

# Rows of the score table: how many patients with these points had a CVD event within 10 years.
# Only 27 check-group patients score 12 or more, too few for a stable rate, so 10+ is one row.
SCORE_GROUPS: list[tuple[int, int | None]] = [(0, 4), (5, 6), (7, 9), (10, None)]


def score_band(points: int) -> str:
    for level, low, high in SCORE_BANDS:
        if points >= low and (high is None or points <= high):
            return level
    return SCORE_BANDS[0][0]  # negative totals are only possible with negative points


def group_for(points: int) -> tuple[int, int | None]:
    for low, high in SCORE_GROUPS:
        if points >= low and (high is None or points <= high):
            return low, high
    return SCORE_GROUPS[0]


def group_label(low: int, high: int | None) -> str:
    return f"{low}+" if high is None else f"{low}–{high}"


def wilson_interval(events: int, patients: int, z: float = 1.96) -> tuple[float, float]:
    """95% confidence interval for an observed rate (Wilson score interval)."""
    if not patients:
        return 0.0, 0.0
    rate = events / patients
    centre = (rate + z * z / (2 * patients)) / (1 + z * z / patients)
    margin = z * np.sqrt(rate * (1 - rate) / patients + z * z / (4 * patients**2)) / (1 + z * z / patients)
    return max(0.0, centre - margin), min(1.0, centre + margin)


def observed_rates(card: "ScoreCardModel", X: pd.DataFrame, y: pd.Series) -> dict[tuple[int, int | None], dict]:
    """Per score group: patients, CVD events, observed rate and its 95% interval."""
    points = card.total_points(X).astype(int)
    outcomes = np.asarray(y)
    table = {}
    for low, high in SCORE_GROUPS:
        in_group = (points >= low) & (points <= (high if high is not None else points.max()))
        patients, events = int(in_group.sum()), int(outcomes[in_group].sum())
        ci_low, ci_high = wilson_interval(events, patients)
        table[(low, high)] = {
            "patients": patients,
            "events": events,
            "rate": round(events / patients, 4) if patients else 0.0,
            "ci_low": round(ci_low, 4),
            "ci_high": round(ci_high, 4),
        }
    return table
