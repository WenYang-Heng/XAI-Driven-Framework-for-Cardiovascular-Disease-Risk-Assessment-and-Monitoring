"""Puts one estimate in context for the clinician result page (docs/clinician-result-page.md).

Compared with a typical person of the same age and sex, which clinical factors move the estimate? How far would the
estimate move if the model had been trained on other patients? How did similar estimates turn out?
Everything uses the training patients only.
"""

from functools import lru_cache
from itertools import product
from math import factorial
from typing import Any

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from app.schemas import (
    EstimateContext,
    FactorEffect,
    ModelRange,
    PeerComparison,
    RiskPredictionRequest,
    TrackRecord,
)
from app.services import risk_model
from app.services.dataset import FEATURE_COLUMNS


# Inputs a clinician reads as one factor. Age and sex are shared with the peers, and nobody in the study data had had a stroke.
FACTORS = {
    "blood_pressure": ["sys_bp", "dia_bp", "prevalent_hyp", "bp_meds"],
    "smoking": ["current_smoker", "cigs_per_day"],
    "cholesterol": ["tot_chol"],
    "glucose": ["glucose", "diabetes"],
    "bmi": ["bmi"],
    "heart_rate": ["heart_rate"],
}

PEER_AGE_WINDOWS = (3, 5)
MIN_PEERS = 30
MIN_SIMILAR = 50
REFITS = 300


def get_estimate_context(request: RiskPredictionRequest) -> EstimateContext:
    model = risk_model.get_model(request.model_name)
    patient = pd.DataFrame([risk_model._feature_payload(request)], columns=FEATURE_COLUMNS).astype(float)
    risk_score = round(float(model.predict_proba(patient)[0][1]), 4)

    min_age, max_age = risk_model.TRAINING_AGE_RANGE
    if not min_age <= request.age <= max_age:
        return EstimateContext(
            available=False, reason="age_outside_study", model_name=request.model_name, risk_score=risk_score,
        )

    peers = peers_for(request.sex, request.age)
    typical_risk, effects = factor_effects(model, patient, peers)
    if not np.isclose(typical_risk + sum(effects.values()), risk_score, atol=6e-5, rtol=0):
        raise ValueError("Factor effects do not add up to this estimate.")

    model_range = None
    if request.model_name == "logistic_regression":
        low, high = refit_range(patient)
        model_range = ModelRange(low=round(low, 4), high=round(high, 4), refits=REFITS)

    return EstimateContext(
        available=True,
        model_name=request.model_name,
        risk_score=risk_score,
        peers=PeerComparison(
            count=len(peers),
            typical_risk=round(typical_risk, 6),
            effects=[FactorEffect(factor=factor, value=round(value, 6)) for factor, value in effects.items()],
        ),
        model_range=model_range,
        track_record=_track_record(request.model_name, risk_score),
    )


def peers_for(sex: int, age: int) -> pd.DataFrame:
    """Training patients of the same sex and similar age, each given exactly this age."""
    X_train, _, _, _ = risk_model.get_evaluation_split()
    for window in PEER_AGE_WINDOWS:
        peers = X_train[(X_train["sex"] == sex) & X_train["age"].between(age - window, age + window)]
        if len(peers) >= MIN_PEERS:
            break
    return peers.assign(age=float(age))


def factor_effects(model: Any, patient: pd.DataFrame, peers: pd.DataFrame) -> tuple[float, dict[str, float]]:
    """The peers' average estimate and each factor's exact Shapley value, in probability units.

    With 6 factors there are only 64 combinations, so none has to be sampled.
    """
    names = list(FACTORS)
    columns = [[FEATURE_COLUMNS.index(feature) for feature in FACTORS[name]] for name in names]
    combinations = list(product([False, True], repeat=len(names)))
    values = patient.to_numpy(dtype=float)[0]
    rows = np.repeat(peers.to_numpy(dtype=float)[None], len(combinations), axis=0)
    for index, combination in enumerate(combinations):
        for own_value, factor_columns in zip(combination, columns, strict=True):
            if own_value:
                rows[index][:, factor_columns] = values[factor_columns]

    frame = pd.DataFrame(rows.reshape(-1, len(FEATURE_COLUMNS)), columns=FEATURE_COLUMNS)
    averages = model.predict_proba(frame)[:, 1].reshape(len(combinations), -1).mean(axis=1)
    average = dict(zip(combinations, averages.astype(float), strict=True))

    effects = {}
    for position, name in enumerate(names):
        total = 0.0
        for combination in combinations:
            if combination[position]:
                continue
            size = sum(combination)
            weight = factorial(size) * factorial(len(names) - size - 1) / factorial(len(names))
            with_factor = combination[:position] + (True,) + combination[position + 1:]
            total += weight * (average[with_factor] - average[combination])
        effects[name] = float(total)
    return average[(False,) * len(names)], effects


@lru_cache(maxsize=1)
def _refitted_weights() -> np.ndarray:
    """Logistic regression fitted on 300 resamples of the training patients: one row of weights each, intercept last."""
    X_train, _, y_train, _ = risk_model.get_evaluation_split()
    X, y = X_train.to_numpy(dtype=float), y_train.to_numpy()
    generator = np.random.default_rng(42)
    weights = []
    # One small fit is slower when it is split across threads.
    with threadpool_limits(1):
        for _ in range(REFITS):
            sample = generator.integers(0, len(X), len(X))
            model = risk_model._build_model("logistic_regression").fit(X[sample], y[sample])
            scaler, classifier = model.named_steps["scaler"], model.named_steps["classifier"]
            slopes = classifier.coef_[0] / scaler.scale_
            weights.append(np.append(slopes, classifier.intercept_[0] - slopes @ scaler.mean_))
    return np.array(weights)


def refit_range(patient: pd.DataFrame) -> tuple[float, float]:
    """The middle 95% of this patient's estimates across the refitted models."""
    weights = _refitted_weights()
    log_odds = weights[:, :-1] @ patient.to_numpy(dtype=float)[0] + weights[:, -1]
    low, high = np.percentile(1 / (1 + np.exp(-log_odds)), [2.5, 97.5])
    return float(low), float(high)


def similar_window(risk_score: float) -> tuple[int, int]:
    """Whole percentages within about a sixth of the estimate: 25 to 35 for 30%, 2 to 4 for 3%."""
    centre = round(risk_score * 100)
    margin = max(1, round(centre / 6))
    return max(0, centre - margin), min(100, centre + margin)


def _track_record(model_name: str, risk_score: float) -> TrackRecord | None:
    low, high = (percentage / 100 for percentage in similar_window(risk_score))
    estimates = risk_model.held_out_estimates(model_name)
    similar = (estimates >= low) & (estimates <= high)
    people = int(similar.sum())
    if people < MIN_SIMILAR:
        return None
    _, _, y_train, _ = risk_model.get_evaluation_split()
    return TrackRecord(low=low, high=high, people=people, events=int(y_train.to_numpy()[similar].sum()))
