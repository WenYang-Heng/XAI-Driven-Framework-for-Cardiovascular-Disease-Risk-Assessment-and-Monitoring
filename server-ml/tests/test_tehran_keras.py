"""The code that trains the app's Tehran model. It needs TensorFlow, so it is skipped in the service's own environment:

    .venv-keras/bin/python -m pytest tests/test_tehran_keras.py
"""
import json

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("tensorflow")

from app.services import tehran_model as tehran
from scripts import save_tehran_model as saving, tehran_keras


@pytest.fixture(scope="module")
def people():
    """Made-up adults in whom a higher blood pressure goes with FEWER events, and a higher HDL with more."""
    rng = np.random.default_rng(0)
    table = pd.DataFrame({
        "sex": rng.integers(0, 2, 900), "age": rng.uniform(40, 75, 900), "current_smoker": rng.integers(0, 2, 900),
        "bp_meds": rng.integers(0, 2, 900), "diabetes": rng.integers(0, 2, 900), "tot_chol": rng.normal(210, 35, 900),
        "hdl": rng.normal(45, 10, 900), "sys_bp": rng.normal(130, 18, 900), "glucose": rng.normal(110, 25, 900),
        "earlier_disease": rng.integers(0, 2, 900),
    })
    score = (table["age"] - 58) / 8 - (table["sys_bp"] - 130) / 25 + (table["hdl"] - 45) / 20 + (table["glucose"] - 110) / 40 - 1.2
    return table.assign(cvd=(score + rng.logistic(size=900) > 0).astype(int))


@pytest.fixture(scope="module")
def model(people):
    return tehran_keras.TehranKeras().fit(people)


def test_one_network_has_59_weights():
    assert tehran_keras.build_network(people=900).count_params() == 59


@pytest.mark.parametrize("name", tehran_keras.INPUTS)
def test_an_input_can_only_act_in_its_known_direction(people, model, name):
    lower, higher = people.assign(**{name: people[name].min()}), people.assign(**{name: people[name].max()})
    change = model.risk(higher) - model.risk(lower)

    assert ((change if name != "hdl" else -change) >= -1e-6).all()


def test_the_model_learns_and_its_average_risk_matches_the_event_rate(people, model):
    risks = model.risk(people)

    assert risks[people["cvd"] == 1].mean() > risks[people["cvd"] == 0].mean() + 0.1
    assert risks.mean() == pytest.approx(people["cvd"].mean(), abs=0.03)


def test_the_app_reads_the_saved_weights_without_tensorflow_and_they_hold_no_patients(people, model):
    saved = json.loads(json.dumps(model.to_app_format()))

    assert tehran.TehranNetwork(saved).predict_proba(people)[:, 1] == pytest.approx(model.risk(people), abs=1e-5)
    assert set(saved) == {"inputs", "hidden", "center", "spread", "members"}


def test_training_again_gives_the_model_in_the_app():
    people = tehran.training_people()

    # 0.001 is a tenth of a percentage point.
    assert tehran_keras.TehranKeras().fit(people).risk(people) == pytest.approx(
        tehran.load_model().predict_proba(people)[:, 1], abs=0.001)


def test_the_unseen_estimates_come_from_networks_that_never_saw_that_part(monkeypatch):
    trained_on = []

    class Recorder:
        def fit(self, people):
            trained_on.append(people)
            return self

        def risk(self, people):
            return np.full(len(people), len(trained_on) / 10)

    monkeypatch.setattr(saving, "TehranKeras", Recorder)
    table = pd.DataFrame({"fold": [0, 1, 2, 0, 1, 2], "at_risk": [1, 1, 1, 0, 1, 1]})

    assert saving.unseen_risks(table).tolist() == [0.1, 0.2, 0.3, 0.1, 0.2, 0.3]
    assert [sorted(people["fold"].unique()) for people in trained_on] == [[1, 2], [0, 2], [0, 1]]
    assert all((people["at_risk"] == 1).all() for people in trained_on)
