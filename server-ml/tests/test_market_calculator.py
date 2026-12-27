"""The published Framingham calculator beside the project's models, on made-up people."""

import numpy as np
import pandas as pd
import pytest

from scripts import market_calculator as market
from scripts import tlgs_everyone as everyone
from tests.test_tlgs_everyone import study  # noqa: F401


def test_the_calculator_gives_the_published_worked_examples():
    """The two examples in D'Agostino et al. 2008: a woman of 61 (10.48%) and a man of 53 (15.62%)."""
    people = pd.DataFrame([
        dict(sex=0, age=61, tot_chol=180, hdl=47, sys_bp=124, bp_meds=0, current_smoker=1, diabetes=0),
        dict(sex=1, age=53, tot_chol=161, hdl=55, sys_bp=125, bp_meds=1, current_smoker=0, diabetes=1),
    ])
    assert market.calculator_risk(people) == pytest.approx([0.1048, 0.1562], abs=0.0002)


def test_only_people_the_calculator_was_made_for_are_compared():
    people = pd.DataFrame({"age": [29, 30, 74, 75, 60], "earlier_disease": [0, 0, 0, 0, 1]})
    assert market.made_for(people).tolist() == [False, True, True, False, False]


def test_sensitivity_at_the_calculators_specificity():
    outcomes = np.array([0, 0, 0, 0, 1, 1])
    assert market.sensitivity_at(outcomes, np.array([0.1, 0.2, 0.3, 0.6, 0.5, 0.7]), 0.75) == 1.0
    assert market.sensitivity_at(outcomes, np.array([0.1, 0.2, 0.3, 0.6, 0.5, 0.7]), 1.0) == 0.5


def test_reports_both_beside_each_other(study, tmp_path, monkeypatch, capsys):  # noqa: F811
    paths = [tmp_path / "free.dta", tmp_path / "full.dta"]
    for table, path in zip(study, paths):
        table.to_stata(path, write_index=False)
    monkeypatch.setattr(market, "MODELS", ["logistic_regression"])
    monkeypatch.setattr(market, "REPEATS", 2)
    monkeypatch.setattr(market, "DRAWS", 20)

    market.main(["--study", str(paths[0]), "--with-earlier-disease", str(paths[1])])

    printed = capsys.readouterr().out
    for line in ("Framingham calculator (cholesterol)", "Framingham calculator (BMI)", "logistic_regression", "held-out families", "minus the calculator"):
        assert line in printed
