"""Admin monitoring: fairness between patient groups and drift in the inputs clinicians enter.

Fairness uses out-of-fold predictions, so each person in the study is scored by a model that never saw them.
Drift compares incoming inputs with the training patients using the Population Stability Index (PSI).
"""

from functools import lru_cache
from math import sqrt

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedKFold

from app.schemas import (
    DriftBin,
    DriftFeature,
    DriftRequest,
    DriftResponse,
    DriftWeek,
    FairnessAttribute,
    FairnessGroup,
    FairnessResponse,
    ModelName,
    own_inputs,
)
from app.services import tehran_model
from app.services.dataset import load_heart_disease_data
from app.services.risk_model import (
    CHOLESTEROL_MG_PER_MMOL,
    CV_FOLDS,
    FEATURE_LABELS,
    HIGH_RISK_THRESHOLD,
    _build_model,
    model_inputs,
    training_inputs,
)


# Fewer events than this says too little about a group to judge it.
MIN_GROUP_EVENTS = 30
# Smaller differences in the share of events found are not worth a review.
SENSITIVITY_GAP = 0.10
Z_95 = 1.96

# PSI is noisy on small samples: with 5 bins, chance alone gives about 0.04 at 100 records and 0.13 at 30.
MIN_DRIFT_RECORDS = 100
PSI_MODERATE = 0.10
PSI_SIGNIFICANT = 0.25
PSI_FLOOR = 1e-4

# The chart names its ranges in mmol/L, like every other lab value people read. The other numbers in the answer stay in mg/dL.
MG_PER_MMOL = {"tot_chol": CHOLESTEROL_MG_PER_MMOL, "hdl": CHOLESTEROL_MG_PER_MMOL, "glucose": 18.016}

BINARY_LABELS = {
    "sex": ("Female", "Male"),
    **{name: ("No", "Yes") for name in ("current_smoker", "bp_meds", "prevalent_stroke", "prevalent_hyp", "diabetes", "earlier_disease")},
}


# --- Fairness ---


def compute_fairness(model_name: ModelName) -> FairnessResponse:
    scored = _out_of_fold_predictions(model_name)
    sex, age = scored["sex"], scored["age"]
    return FairnessResponse(
        model_name=model_name,
        sample_size=len(scored),
        folds=CV_FOLDS,
        decision_threshold=HIGH_RISK_THRESHOLD,
        min_group_events=MIN_GROUP_EVENTS,
        sensitivity_gap_limit=SENSITIVITY_GAP,
        attributes=[
            FairnessAttribute(
                attribute="sex", label="Sex",
                groups=compare_groups([("Women", scored[sex == 0]), ("Men", scored[sex == 1])]),
            ),
            FairnessAttribute(
                attribute="age_group", label="Age group",
                groups=compare_groups([
                    ("Under 50", scored[age < 50]),
                    ("50 to 59", scored[(age >= 50) & (age < 60)]),
                    ("60 and over", scored[age >= 60]),
                ]),
            ),
        ],
    )


@lru_cache(maxsize=5)
def _out_of_fold_predictions(model_name: ModelName) -> pd.DataFrame:
    if model_name == tehran_model.MODEL_NAME:
        people = tehran_model.at_risk_people()
        probability = people["unseen_risk"]
        return people.assign(actual=people["cvd"], probability=probability, flagged=(probability >= HIGH_RISK_THRESHOLD).astype(int))
    X, y = load_heart_disease_data()
    probability = np.zeros(len(y))
    for train, held_out in StratifiedKFold(CV_FOLDS, shuffle=True, random_state=42).split(X, y):
        model = _build_model(model_name)
        model.fit(X.iloc[train], y.iloc[train])
        probability[held_out] = model.predict_proba(X.iloc[held_out])[:, 1]
    return X.assign(actual=y, probability=probability, flagged=(probability >= HIGH_RISK_THRESHOLD).astype(int))


def group_result(name: str, rows: pd.DataFrame) -> FairnessGroup:
    """Observed against predicted risk, and how many events the high-risk flag found. Needs at least one person."""
    had_event = rows["actual"] == 1
    events, others = int(had_event.sum()), int((~had_event).sum())
    expected = float(rows["probability"].sum())
    # Exact enough here: an event count varies by about its square root.
    margin = Z_95 * sqrt(events)
    if events < MIN_GROUP_EVENTS:
        calibration = "not_enough_data"
    elif expected < events - margin:
        calibration = "underestimates"
    elif expected > events + margin:
        calibration = "overestimates"
    else:
        calibration = "in_line"

    return FairnessGroup(
        group=name,
        sample_size=len(rows),
        events=events,
        observed_rate=round(events / len(rows), 4),
        predicted_rate=round(expected / len(rows), 4),
        calibration_status=calibration,
        sensitivity=round(float(rows.loc[had_event, "flagged"].mean()), 4) if events else None,
        false_positive_rate=round(float(rows.loc[~had_event, "flagged"].mean()), 4) if others else None,
        sensitivity_gap=None,
        sensitivity_status="not_enough_data",
    )


def compare_groups(groups: list[tuple[str, pd.DataFrame]]) -> list[FairnessGroup]:
    """Flag groups whose events are found less often than in the best-served group."""
    results = [group_result(name, rows) for name, rows in groups]
    judged = [group for group in results if group.events >= MIN_GROUP_EVENTS]
    if not judged:
        return results

    best = max(judged, key=lambda group: group.sensitivity)
    for group in judged:
        gap = group.sensitivity - best.sensitivity
        error = sqrt(sum(item.sensitivity * (1 - item.sensitivity) / item.events for item in (group, best)))
        group.sensitivity_gap = round(gap, 4)
        misses_more = -gap >= SENSITIVITY_GAP and -gap > Z_95 * error
        group.sensitivity_status = "misses_more" if misses_more else "in_line"
    return results


# --- Drift ---


def compute_drift(request: DriftRequest) -> DriftResponse:
    inputs, training = model_inputs(request.model_name), training_inputs(request.model_name)
    # An assessment made with another model may lack what this one reads.
    needed = own_inputs(request.model_name)
    records = [record.model_dump() for record in request.records]
    records = [record for record in records if all(record[name] is not None for name in needed)]
    if request.model_name == tehran_model.MODEL_NAME:
        records = [tehran_model.with_study_inputs(record) for record in records]
    current = pd.DataFrame(records, columns=["day", *inputs]).astype({name: float for name in inputs})
    low, high = training.min(), training.max()
    outside = (current[inputs] < low) | (current[inputs] > high)
    ready = len(current) >= MIN_DRIFT_RECORDS

    features = [
        _feature_drift(name, training[name], current[name], int(outside[name].sum()), ready)
        for name in inputs
    ]
    features.sort(key=lambda item: item.psi or 0, reverse=True)  # stable: keeps the usual order until PSI is ready
    return DriftResponse(
        model_name=request.model_name,
        training_size=len(training),
        current_size=len(current),
        left_out=len(request.records) - len(current),
        min_records=MIN_DRIFT_RECORDS,
        ready=ready,
        psi_moderate=PSI_MODERATE,
        psi_significant=PSI_SIGNIFICANT,
        records_outside_training=int(outside.any(axis=1).sum()),
        features=features,
        trend=_weekly_means(current, inputs),
    )


def _feature_drift(name: str, training: pd.Series, current: pd.Series, outside: int, ready: bool) -> DriftFeature:
    labels, expected, actual = _distributions(name, training, current)
    psi = _psi(expected, actual) if ready else None
    if psi is None:
        status = "not_enough_data"
    elif psi >= PSI_SIGNIFICANT:
        status = "significant"
    else:
        status = "moderate" if psi >= PSI_MODERATE else "stable"

    return DriftFeature(
        feature=name,
        label=FEATURE_LABELS[name],
        kind="binary" if name in BINARY_LABELS else "numeric",
        training_mean=round(float(training.mean()), 4),
        training_min=float(training.min()),
        training_max=float(training.max()),
        current_mean=round(float(current.mean()), 4) if len(current) else None,
        outside_training=outside,
        psi=psi,
        status=status,
        distribution=[
            DriftBin(label=label, training=round(before, 4), current=round(now, 4))
            for label, before, now in zip(labels, expected, actual)
        ],
    )


def _distributions(name: str, training: pd.Series, current: pd.Series) -> tuple[list[str], list[float], list[float]]:
    if name in BINARY_LABELS:
        edges = [-np.inf, 0.5, np.inf]
        labels = list(BINARY_LABELS[name])
    else:
        # Fifths of the training patients, open-ended so new extremes still land in a bin.
        cuts = np.unique(np.quantile(training, np.linspace(0, 1, 6)))[1:-1]
        edges = [-np.inf, *cuts, np.inf]
        named = [f"{cut / MG_PER_MMOL[name]:.1f}" if name in MG_PER_MMOL else f"{cut:.4g}" for cut in cuts]
        labels = [f"Under {named[0]}", *(f"{a} to {b}" for a, b in zip(named, named[1:])), f"{named[-1]} and over"]

    def shares(values: pd.Series) -> list[float]:
        counts = np.histogram(values, bins=edges)[0]
        return [float(count) / len(values) if len(values) else 0.0 for count in counts]

    return labels, shares(training), shares(current)


def _psi(expected: list[float], actual: list[float]) -> float:
    before = np.clip(expected, PSI_FLOOR, None)
    now = np.clip(actual, PSI_FLOOR, None)
    return round(float(np.sum((now - before) * np.log(now / before))), 4)


def _weekly_means(current: pd.DataFrame, inputs: list[str]) -> list[DriftWeek]:
    if current.empty:
        return []
    days = pd.to_datetime(current["day"])
    mondays = (days - pd.to_timedelta(days.dt.weekday, unit="D")).dt.date
    return [
        DriftWeek(week=week, records=len(rows), means=rows[inputs].mean().round(4).to_dict())
        for week, rows in current.groupby(mondays)
    ]
