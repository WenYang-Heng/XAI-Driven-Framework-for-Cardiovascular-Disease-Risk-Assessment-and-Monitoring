"""Checks on the side-by-side of the app's current model and the Tehran model. All people are made up."""

import re
from pathlib import Path

import numpy as np
import pytest

from app.services import risk_model
from scripts import compare_test_cases as compare


def person(**changes):
    return compare.build_people([compare.BASE | changes])


def test_units_and_high_blood_pressure_flag():
    one = person(chol=5.0, hdl=1.0, glucose=7.0).iloc[0]
    assert (one["tot_chol"], one["hdl"], one["glucose"]) == pytest.approx((193.35, 38.67, 126.1), abs=0.1)
    assert person(sys=139, dia=89)["prevalent_hyp"].item() == 0
    assert person(sys=139, dia=90)["prevalent_hyp"].item() == person(sys=120, dia=70, meds=1)["prevalent_hyp"].item() == 1


def test_every_case_has_what_both_models_need():
    people = compare.build_people([dict(zip(compare.FIELDS, case, strict=True)) for case in compare.CASES.values()])
    assert not people[[*risk_model.FEATURE_COLUMNS, *compare.INPUTS]].isna().any().any()
    assert ((people["cigs_per_day"] > 0) == (people["current_smoker"] == 1)).all()
    assert (people["prevalent_stroke"] <= people["earlier_disease"]).all()


@pytest.mark.parametrize("changes, inside", [
    ({}, True), ({"sys": 120, "dia": 75}, False), ({"sys": 120, "dia": 75, "glucose": 6.0}, True),
    ({"sys": 120, "dia": 75, "earlier": 1}, True), ({"age": 29}, False),
])
def test_who_the_tehran_model_is_for(changes, inside):
    assert compare.in_tehran_group(person(**changes)).tolist() == [inside]


@pytest.mark.parametrize("changes, category", [
    ({}, "low"), ({"diabetes": 1}, "high"), ({"stroke": 1, "earlier": 1}, "high"), ({"sys": 180}, "high"), ({"dia": 110}, "high"),
    ({"sys": 179, "dia": 109}, "low"),
])
def test_the_apps_safety_rules(changes, category):
    assert compare.shown(person(**changes), np.array([0.05])) == [category]


def test_the_blood_pressure_limits_match_the_app():
    source = (Path(__file__).resolve().parents[2] / "server-api/app/services/clinical_safety.py").read_text()
    limits = [int(re.search(rf"^{name} = (\d+)", source, re.M)[1]) for name in ("VERY_HIGH_SYSTOLIC", "VERY_HIGH_DIASTOLIC")]
    assert limits == [compare.VERY_HIGH_SYSTOLIC, compare.VERY_HIGH_DIASTOLIC]


def test_the_websites_answer_is_shown_as_the_website_shows_it():
    assert compare.website(person(age=74, smoker=1, sys=170)) == ["> 30%"]
    assert compare.website(person(diabetes=1))[0].endswith("high (diabetes)")
    assert compare.website(person(earlier=1)) == ["not for these"]


def test_probes_show_what_the_tehran_model_does_not_read():
    people = compare.build_people([compare.BASE | change for change in compare.PROBES.values()])
    rows = dict(zip(compare.PROBES, people[compare.INPUTS].to_numpy().tolist(), strict=True))
    for one, other in (("lower pressure 82", "lower pressure 108"), ("BMI 23", "BMI 40"), ("smokes 3 a day", "smokes 40 a day")):
        assert rows[one] == rows[other]
    assert rows["HDL 0.8 mmol/L"] != rows["HDL 1.8 mmol/L"]
    inside = dict(zip(compare.PROBES, compare.in_tehran_group(people), strict=True))
    assert not inside["just outside the group, 139/89"] and inside["just inside, 140/90"] and not inside["healthy man, 70"]


def test_people_outside_the_group_are_scored_but_never_trained_on(monkeypatch):
    rng = np.random.default_rng(0)
    rows = [compare.BASE | {"age": int(age), "sys": 150 if index % 2 else 120, "dia": 75} for index, age in enumerate(rng.integers(35, 75, 60))]
    adults = compare.build_people(rows).assign(cvd=rng.permutation([0, 1] * 30), cluster_new=np.arange(60) // 2)
    seen = []

    class Recorder:
        def __init__(self, *_):
            pass

        def fit(self, people):
            seen.append(people)
            return self

        def risk(self, people):
            assert not set(people["cluster_new"]) & set(seen[-1]["cluster_new"])
            return np.full(len(people), 0.1)

    monkeypatch.setattr(compare.tehran, "DirectionNetwork", Recorder)
    assert compare.cross_checked(adults, 0).tolist() == [0.1] * 60
    assert len(seen) == 5 and all(compare.in_tehran_group(people).all() for people in seen)
