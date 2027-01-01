import numpy as np
import pandas as pd
import pytest

from app.services import tehran_model
from scripts import check_tehran_model as check


@pytest.fixture(scope="module")
def man():
    return pd.DataFrame([check.EXAMPLE])[tehran_model.load_model().inputs].astype(float)


def test_range_of_a_share():
    # Wilson's own range for 10 of 100.
    assert check.interval(10, 100) == pytest.approx((0.0552, 0.1744), abs=0.0005)


def test_calibration_finds_risks_that_are_right_and_risks_that_are_too_extreme():
    rng = np.random.default_rng(0)
    score = rng.normal(-1.5, 1, 20000)
    outcomes = (rng.random(20000) < 1 / (1 + np.exp(-score))).astype(int)

    right = check.calibration(outcomes, 1 / (1 + np.exp(-score)))
    extreme = check.calibration(outcomes, 1 / (1 + np.exp(-2 * score)))
    assert right["intercept"][0] == pytest.approx(0, abs=0.06) and right["slope"][0] == pytest.approx(1, abs=0.06)
    assert extreme["slope"][0] == pytest.approx(0.5, abs=0.03)


def test_the_apps_shap_is_exact_and_adds_up(man):
    exact, shap, _, gap = check.explain(man)

    assert shap == pytest.approx(exact, abs=1e-5)
    assert gap < 0.0001


def test_effects_from_targets_add_up_and_never_lower_the_risk(man):
    base, effects = check.effects_from_targets(man)

    assert base + sum(effects.values()) == pytest.approx(tehran_model.load_model().predict_proba(man)[0, 1])
    assert all(value >= 0 for value in effects.values())


def test_the_estimate_is_the_average_of_the_five_networks(man):
    each = [risk[0, 1] for risk in check._each_network(man)]

    assert len(each) == 5
    assert np.mean(each) == pytest.approx(tehran_model.load_model().predict_proba(man)[0, 1])
