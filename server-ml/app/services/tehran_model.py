"""The Tehran model: the main model on the clinician side since 27 December 2026.

It is the average of five small networks whose inputs can only push the estimate in their known direction. It learned
from adults aged 30 or over in the Tehran Lipid and Glucose Study who had high blood pressure (140/90 or medicine),
raised blood sugar (fasting 100 mg/dL or more, or diabetes), or earlier heart disease or stroke. The outcome is a heart
attack, unstable angina, coronary disease seen on an angiogram, stroke or cardiovascular death within 10 years.

Data: Sardarinia et al. 2016, PLoS ONE 11(12):e0167623 (doi 10.1371/journal.pone.0167623), CC BY 4.0.
scripts/save_tehran_model.py trains the model in Keras and writes both files read here. The service does not need Keras.
Tests and limits are in docs/CVD_Dataset_Options.md.
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd

RESOURCES = Path(__file__).resolve().parents[1] / "resources"
NETWORK_PATH = RESOURCES / "tehran_network.json"
PEOPLE_PATH = RESOURCES / "tehran_people.csv"

MODEL_NAME = "tehran_network"
MODEL_VERSION = "tehran-cvd10-tehran_network-keras"  # without "-keras": the SciPy weights used until 2 January 2027
DATASET_NAME = "Tehran Lipid and Glucose Study"
EARLIER_DISEASE = "earlier_disease"
# Nobody in the study was younger than 30. Above 79 there are too few people of the same age to compare with.
AGE_RANGE = (30, 79)


class TehranNetwork:
    """Works out the risk from the saved weights. The training code is in scripts/tehran_keras.py."""

    def __init__(self, saved: Mapping[str, Any]):
        self.inputs: list[str] = list(saved["inputs"])
        self._hidden = int(saved["hidden"])
        self._center, self._spread = np.array(saved["center"]), np.array(saved["spread"])
        self._members = [np.array(weights) for weights in saved["members"]]

    def predict_proba(self, people: pd.DataFrame) -> np.ndarray:
        scaled = (people[self.inputs].to_numpy(dtype=float) - self._center) / self._spread
        risk = np.mean([1 / (1 + np.exp(-self._log_odds(scaled, weights))) for weights in self._members], axis=0)
        return np.column_stack([1 - risk, risk])

    def _log_odds(self, scaled: np.ndarray, weights: np.ndarray) -> np.ndarray:
        """A weighted sum of the inputs plus a small hidden layer."""
        inputs, hidden = len(self.inputs), self._hidden
        layer = np.tanh(scaled @ weights[inputs + 1:-2 * hidden].reshape(inputs, hidden) + weights[-2 * hidden:-hidden])
        return scaled @ weights[:inputs] + weights[inputs] + layer @ weights[-hidden:]


@lru_cache(maxsize=1)
def load_model() -> TehranNetwork:
    return TehranNetwork(json.loads(NETWORK_PATH.read_text(encoding="utf-8")))


def with_study_inputs(values: Any) -> Any:
    """Adds the study's one question, "earlier heart disease or stroke", to a dict or table that holds the app's two."""
    stroke, heart_disease = values["prevalent_stroke"], values["prevalent_chd"]
    # For 0 and 1 this is the larger of the two, and it works for a single value and for a column.
    return {**values, EARLIER_DISEASE: stroke + heart_disease - stroke * heart_disease}


@lru_cache(maxsize=1)
def study_people() -> pd.DataFrame:
    """Everyone aged 30 or over, with one row each:

    the model's inputs, the outcome (`cvd`), whether they are in the group the model learned from (`at_risk`), whether
    their family was kept out of training (`held_out`), and an estimate from a model that never saw their family
    (`unseen_risk`, made in five parts: `fold`).
    """
    return pd.read_csv(PEOPLE_PATH).astype({"cvd": int, "at_risk": bool, "held_out": bool, "fold": int})


def training_people() -> pd.DataFrame:
    people = study_people()
    return people[people["at_risk"] & ~people["held_out"]].reset_index(drop=True)


def test_people() -> pd.DataFrame:
    people = study_people()
    return people[people["at_risk"] & people["held_out"]].reset_index(drop=True)


def at_risk_people() -> pd.DataFrame:
    people = study_people()
    return people[people["at_risk"]].reset_index(drop=True)


def without_earlier_disease() -> pd.DataFrame:
    """Who a patient is compared with. The app never uses the percentage of someone who already has the disease."""
    people = study_people()
    return people[people[EARLIER_DISEASE] == 0].reset_index(drop=True)
