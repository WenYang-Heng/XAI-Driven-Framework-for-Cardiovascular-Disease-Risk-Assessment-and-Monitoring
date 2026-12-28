"""The Tehran models beside the MySihatPal website's Framingham calculator, with the same inputs. All people are made up."""

import numpy as np
import pandas as pd
import pytest

from scripts import market_calculator as market
from scripts import same_inputs as same
from tests.test_tlgs_everyone import study  # noqa: F401


def person(**changes):
    return dict(sex=1, age=53, tot_chol=161, hdl=55, sys_bp=125, bp_meds=1, current_smoker=0, diabetes=1) | changes


def test_the_models_get_exactly_the_calculators_inputs():
    assert sorted(same.INPUTS) == sorted(person())
    assert same.INPUT_SETS["the same 8 inputs + blood glucose"] == [*same.INPUTS, "glucose"]


@pytest.mark.parametrize("who, points, risk", [
    (person(), 12, 0.132),
    (person(sex=0, age=61, tot_chol=180, hdl=47, sys_bp=124, bp_meds=0, current_smoker=1, diabetes=0), 13, 0.100),
    (person(sex=1, age=74, tot_chol=300, hdl=30, sys_bp=170, bp_meds=1, current_smoker=1, diabetes=1), 32, 0.300),
    (person(sex=0, age=30, tot_chol=150, hdl=70, sys_bp=110, bp_meds=0, current_smoker=0, diabetes=0), -5, 0.0),
    (person(sys_bp=129.5), 13, 0.156),
])
def test_the_websites_points_and_risk(who, points, risk):
    people = pd.DataFrame([who])
    assert same.website_points(people).tolist() == [points]
    assert same.website_risk(people) == pytest.approx([risk])


def test_the_website_calls_everyone_with_diabetes_high_risk():
    people = pd.DataFrame([person(age=35, diabetes=1), person(age=35, diabetes=0), person(age=74, sys_bp=170, diabetes=0)])
    assert (same.website_risk(people) > 0.20).tolist() == [False, False, True]
    assert (same.website_category(people) >= 0.20).tolist() == [True, False, True]


def test_the_same_diabetes_rule_can_be_given_to_a_model():
    people = pd.DataFrame([person(diabetes=1), person(diabetes=1), person(diabetes=0)])
    assert same.or_diabetes(people, np.array([0.05, 0.40, 0.05])).tolist() == [0.201, 0.40, 0.05]


def test_reports_both_with_the_same_inputs(study, tmp_path, monkeypatch, capsys):  # noqa: F811
    path = tmp_path / "full.dta"
    study[1].to_stata(path, write_index=False)
    free = tmp_path / "free.dta"
    study[0].to_stata(free, write_index=False)
    monkeypatch.setattr(same, "MODELS", ["logistic_regression"])
    monkeypatch.setattr(same, "REPEATS", 2)
    monkeypatch.setattr(market, "DRAWS", 20)

    same.main(["--study", str(free), "--with-earlier-disease", str(path)])

    printed = capsys.readouterr().out
    for line in ("MySihatPal, over 20%", "MySihatPal, over 20% or diabetes", "logistic_regression, the same 8 inputs",
                 "logistic_regression, the same 8 inputs + blood glucose", "logistic_regression, the same 8 inputs, or diabetes",
                 "meets 70% / 60%", "held-out families", "minus MySihatPal"):
        assert line in printed
