"""Train the patient FasterRisk score card on the Framingham dataset and save it as JSON.

The card predicts the rebuilt 10-year CVD outcome (`ten_year_cvd`) and uses the same 80/20 split
as the clinician models (`risk_model.get_evaluation_split`), so its test numbers are comparable.
8 rules adds smoking and BMI to the clinician's 6 (docs/fasterrisk-card-size-comparison.md).

Run from the server-ml folder:

    python scripts/train_framingham_score.py            # train the default 8-item card
    python scripts/train_framingham_score.py --k 6      # use 6 items instead
    python scripts/train_framingham_score.py --sweep    # compare card sizes 3..10 first

FasterRisk is only needed here, at training time. The API reads the saved JSON
card, so the running service does not depend on the fasterrisk package.
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np
import pandas as pd
from fasterrisk.fasterrisk import RiskScoreClassifier, RiskScoreOptimizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.services.dataset import SOURCE_COLUMN_MAP, TARGET_COLUMN
from app.services.framingham_dataset import CANDIDATE_RULES, binarize
from app.services.framingham_score import SCORE_CARD_PATH, card_risks, print_score_card, risk_level, points_to_risk
from app.services.risk_model import get_evaluation_split
from app.services.score_card import wilson_interval


DEFAULT_CARD_SIZE = 8
MIN_POINTS, MAX_POINTS = -5, 5

# Rows of the observed-rate table for the 8-rule card. Chosen from the point distribution so that
# no group crosses a band boundary (low 0-10, moderate 11-13, high 14+), each has 80+ test
# patients, and the observed rate rises from group to group in both splits. The low band is split
# in two because it holds two thirds of patients. Re-check these whenever the card is retrained.
SCORE_GROUPS: list[tuple[int, int | None]] = [(0, 5), (6, 10), (11, 13), (14, None)]

# API (snake_case) column -> the card's field names (the original Framingham CSV columns).
TO_CARD_FIELDS = {api: source for source, api in SOURCE_COLUMN_MAP.items() if api != TARGET_COLUMN}


def card_split() -> tuple[pd.DataFrame, pd.DataFrame, pd.Series, pd.Series]:
    """The clinician models' split, with columns renamed to the card's field names."""
    X_train, X_test, y_train, y_test = get_evaluation_split()
    return X_train.rename(columns=TO_CARD_FIELDS), X_test.rename(columns=TO_CARD_FIELDS), y_train, y_test


def train_risk_score(X_binary: pd.DataFrame, y: pd.Series, k: int) -> RiskScoreClassifier:
    """Run FasterRisk and return the best card it found (lowest training loss)."""
    optimizer = RiskScoreOptimizer(
        X=X_binary.to_numpy(dtype=float),
        y=np.where(y == 1, 1, -1),  # FasterRisk expects labels of +1 / -1
        k=k,
        lb=MIN_POINTS,
        ub=MAX_POINTS,
    )
    optimizer.optimize()
    multiplier, intercept, coefficients = optimizer.get_models(model_index=0)
    return RiskScoreClassifier(multiplier, intercept, coefficients)


def auc(model: RiskScoreClassifier, X_binary: pd.DataFrame, y: pd.Series) -> float:
    return round(float(roc_auc_score(y, model.predict_prob(X_binary.to_numpy(dtype=float)))), 4)


def logistic_regression_baseline_auc(X_train, y_train, X_test, y_test) -> float:
    """A normal logistic regression on all raw inputs, to compare the card against."""
    baseline = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))
    baseline.fit(X_train, y_train)
    return round(float(roc_auc_score(y_test, baseline.predict_proba(X_test)[:, 1])), 4)


def build_score_card(model: RiskScoreClassifier, metrics: dict, rows: int) -> dict:
    """Keep only the rules that got non-zero points and package them as plain JSON."""
    items = [
        {"field": rule.field, "threshold": rule.threshold, "label": rule.label, "points": int(points)}
        for rule, points in zip(CANDIDATE_RULES, model.coefficients)
        if points != 0
    ]
    return {
        "name": "framingham-fasterrisk-patient",
        "description": "Points-based 10-year cardiovascular disease risk score learned with FasterRisk (patient card).",
        "dataset": "Framingham Heart Study",
        "outcome": "10-year cardiovascular disease (first MI, fatal CHD or stroke)",
        "trained_on": str(date.today()),
        "rows_used": rows,
        "intercept": float(model.intercept),
        "multiplier": float(model.multiplier),
        "items": items,
        "metrics": metrics,
    }


def total_points(card: dict, X: pd.DataFrame) -> np.ndarray:
    return sum(item["points"] * (X[item["field"]] >= item["threshold"]).to_numpy(dtype=int) for item in card["items"])


def group_stats(points: np.ndarray, y: pd.Series, low: int, high: int | None) -> dict:
    outcomes = np.asarray(y)
    in_group = (points >= low) & ((points <= high) if high is not None else True)
    patients, events = int(in_group.sum()), int(outcomes[in_group].sum())
    ci_low, ci_high = wilson_interval(events, patients)
    return {
        "patients": patients,
        "events": events,
        "rate": round(events / patients, 4) if patients else 0.0,
        "ci_low": round(ci_low, 4),
        "ci_high": round(ci_high, 4),
    }


def score_groups(card: dict, X_train, y_train, X_test, y_test) -> list[dict]:
    """Observed event rate per group of totals, built on training patients and checked on test patients."""
    train_points, test_points = total_points(card, X_train), total_points(card, X_test)
    groups = []
    for low, high in SCORE_GROUPS:
        band = risk_level(points_to_risk(low, card))
        if high is not None and risk_level(points_to_risk(high, card)) != band:
            raise ValueError(f"Score group {low}-{high} crosses a band boundary; update SCORE_GROUPS.")
        groups.append({
            "label": f"{low}+" if high is None else f"{low}–{high}",
            "min_points": low,
            "max_points": high,
            "band": band,
            "training": group_stats(train_points, y_train, low, high),
            "test": group_stats(test_points, y_test, low, high),
        })
    return groups


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--k", type=int, default=DEFAULT_CARD_SIZE, help="number of items on the card")
    parser.add_argument("--sweep", action="store_true", help="print test AUC for card sizes 3..10 first")
    args = parser.parse_args()

    X_train, X_test, y_train, y_test = card_split()
    B_train, B_test = binarize(X_train), binarize(X_test)

    baseline_auc = logistic_regression_baseline_auc(X_train, y_train, X_test, y_test)
    print(f"Logistic regression baseline (all {X_train.shape[1]} raw inputs): test AUC = {baseline_auc}\n")

    if args.sweep:
        print("items  train AUC  test AUC")
        for k in range(3, 11):
            model = train_risk_score(B_train, y_train, k)
            print(f"{k:>5}  {auc(model, B_train, y_train):>9}  {auc(model, B_test, y_test):>8}")
        print()

    model = train_risk_score(B_train, y_train, args.k)
    metrics = {
        "train_auc": auc(model, B_train, y_train),
        "test_auc": auc(model, B_test, y_test),
        "baseline_logistic_regression_test_auc": baseline_auc,
        "test_size": len(y_test),
    }
    card = build_score_card(model, metrics, rows=len(X_train) + len(X_test))
    test_risk = card_risks(X_test, card)
    card["metrics"]["test_brier"] = round(float(brier_score_loss(y_test, test_risk)), 4)
    card["metrics"]["test_expected_over_observed"] = round(float(test_risk.sum() / y_test.sum()), 4)
    card["score_groups"] = score_groups(card, X_train, y_train, X_test, y_test)

    SCORE_CARD_PATH.parent.mkdir(parents=True, exist_ok=True)
    SCORE_CARD_PATH.write_text(json.dumps(card, indent=2) + "\n")

    print_score_card(card)
    print(f"\nTrain AUC {metrics['train_auc']} | Test AUC {metrics['test_auc']} | Test Brier {metrics['test_brier']}")
    for group in card["score_groups"]:
        print(f"  {group['label']:>6} ({group['band']}): test {group['test']['events']}/{group['test']['patients']} = {group['test']['rate']:.1%}")
    print(f"Saved to {SCORE_CARD_PATH}")


if __name__ == "__main__":
    main()
