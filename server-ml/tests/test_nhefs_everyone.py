"""Everyone aged 45 and over in NHEFS beside the published calculator, on made-up people."""

import numpy as np
import pandas as pd
import pytest

from scripts import nhefs_everyone as whole
from scripts import nhefs_experiment as nhefs


@pytest.fixture(scope="module")
def people():
    rng, n = np.random.default_rng(1), 400
    made_up = pd.DataFrame({name: rng.integers(0, 2, n).astype(float) for name in {*nhefs.INPUTS, *nhefs.HABITS, *nhefs.SYMPTOMS, "urine_glucose"}})
    made_up["age"] = rng.integers(45, 78, n)
    for name, low, high in (("sys_bp", 100, 190), ("dia_bp", 60, 110), ("bmi", 18, 40), ("tot_chol", 150, 300), ("heart_rate", 50, 100)):
        made_up[name] = rng.uniform(low, high, n)
    return made_up.assign(cvd=(rng.uniform(size=n) < (made_up["age"] - 40) / 80).astype(int))


def test_a_difference_is_the_model_minus_the_calculator():
    outcomes = np.array([0, 0, 1, 1] * 10)
    better, worse = np.array([0.1, 0.1, 0.9, 0.9] * 10), np.array([0.1, 0.9, 0.9, 0.1] * 10)
    gaps = whole.differences(outcomes, better, worse)
    assert gaps.loc["sensitivity", "difference"] == pytest.approx(0.5)
    assert gaps.loc["specificity", "difference"] == pytest.approx(0.5)
    assert (gaps["low"] <= gaps["difference"]).all() and (gaps["difference"] <= gaps["high"]).all()
    assert (whole.differences(outcomes, worse, worse)["difference"] == 0).all()


def test_the_report_covers_every_model_and_only_compares_ages_the_calculator_was_made_for(people, monkeypatch, capsys):
    monkeypatch.setattr(whole, "MODELS", ["logistic_regression"])
    monkeypatch.setattr(whole, "REPEATS", 2)
    monkeypatch.setattr(whole, "DRAWS", 20)

    whole.report(people)

    printed = capsys.readouterr().out
    for line in (*whole.INPUT_SETS, "overestimate removed", "Framingham calculator", f"{(people['age'] <= 74).sum():,} people aged 45 to 74"):
        assert line in printed
