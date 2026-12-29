"""The published formula adjusted to Framingham data. All people are made up."""

import numpy as np
import pandas as pd
import pytest

from app.services.framingham_reference import general_cvd_risk
from scripts import framingham_updated_formula as updated
from tests.test_framingham_followup_experiment import write
from tests.test_framingham_market_match import third_exam

INPUTS = updated.INPUT_SETS[updated.CHOSEN]


def crowd(size=3000, true_risk=general_cvd_risk, seed=0):
    rng = np.random.default_rng(seed)
    people = pd.DataFrame({
        "RANDID": np.arange(size), "exam": rng.integers(1, 4, size), "sex": rng.integers(0, 2, size), "age": rng.uniform(40, 74, size),
        "sys_bp": rng.normal(135, 18, size), "bp_meds": rng.integers(0, 2, size), "current_smoker": rng.integers(0, 2, size),
        "diabetes": (rng.random(size) < 0.1).astype(int), "bmi": rng.normal(26, 3, size), "glucose": rng.normal(90, 15, size).clip(50),
        "weight": 1.0,
    })
    event = (rng.random(size) < true_risk(people)).astype(int)
    return people.assign(any_event=event, cvd=event)


def test_the_chosen_inputs_are_on_the_apps_form_and_include_glucose():
    assert len(INPUTS) == 8 and "glucose" in INPUTS
    assert set(INPUTS) <= set(updated.match.SERVICE_INPUTS)


def test_a_very_strong_penalty_gives_back_the_published_formula():
    people = crowd()
    model = updated.UpdatedFormula(INPUTS, 1e9).fit(people)
    assert model.predict(people) == pytest.approx(general_cvd_risk(people), abs=1e-4)


def test_it_learns_an_effect_the_formula_lacks():
    people = crowd(12000, lambda people: 1 - (1 - general_cvd_risk(people)) ** np.exp(0.04 * (people["glucose"] - 90)))
    model = updated.UpdatedFormula(INPUTS, 1).fit(people)
    pair = people.iloc[[0, 0]].assign(glucose=[80.0, 120.0])
    low, high = model.predict(pair)
    assert high > 1.5 * low


def test_missing_events_do_not_lower_the_papers_level_of_risk():
    people = crowd(12000, lambda people: general_cvd_risk(people) / 2)
    model = updated.UpdatedFormula(INPUTS, 1000).fit(people)
    assert model.exam_levels[3] < -0.4
    assert model.predict(people).mean() == pytest.approx(general_cvd_risk(people).mean(), abs=0.02)
    assert model.predict(people, exam_level=3).mean() == pytest.approx(people["any_event"].mean(), abs=0.02)


def test_an_extra_input_must_be_worth_it():
    eight, nine, ten, twelve = updated.INPUT_SETS
    assert updated.fewest_worth_having({eight: 0.4360, nine: 0.4356, ten: 0.4358, twelve: 0.4352}) == eight
    assert updated.fewest_worth_having({eight: 0.4370, nine: 0.4356, ten: 0.4358, twelve: 0.4352}) == nine


def test_nobody_is_scored_by_a_formula_that_saw_any_of_their_exams(monkeypatch):
    person = np.arange(40)
    everyone = pd.concat([pd.DataFrame({"RANDID": person, "exam": exam, "cvd": person % 2, "any_event": person % 2}) for exam in (1, 2, 3)])

    class Check:
        def __init__(self, inputs, penalty): pass

        def fit(self, people):
            self.seen = set(people["RANDID"])
            return self

        def predict(self, people):
            assert not self.seen & set(people["RANDID"]) and len(self.seen) == 40 - len(people)
            return people["RANDID"].to_numpy() / 100

    monkeypatch.setattr(updated, "UpdatedFormula", Check)
    monkeypatch.setattr(updated, "best_penalty", lambda people, inputs: (1, 0))
    assert updated.cross_checked(everyone, INPUTS, 3, 0) == pytest.approx(person / 100)


def test_reports_all_four_parts_and_saves_nothing(tmp_path, monkeypatch, capsys):
    rng, rows = np.random.default_rng(0), []
    for person in range(1, 301):
        age = int(rng.integers(45, 74))
        event = int(rng.random() < (age - 35) / 70)
        for period, start in ((1, 0), (2, 2000), (3, 4000)):
            rows.append(third_exam(person, PERIOD=period, TIME=start, AGE=age, SEX=1 + person % 2, SYSBP=float(rng.normal(130, 15)),
                                   BMI=float(rng.normal(26, 3)), GLUCOSE=float(rng.normal(85, 10)), CURSMOKE=person % 3 // 2,
                                   CVD=event, TIMECVD=float(rng.integers(4100, 7600)) if event else 8766))
    # Constant columns cannot be scaled, so a few people differ.
    for index, row in enumerate(rows):
        row |= {"DIABETES": int(index % 11 == 0), "BPMEDS": int(index % 7 == 0)}
    path = write(tmp_path, rows)
    monkeypatch.setattr(updated, "INPUT_SETS", {updated.CHOSEN: INPUTS})
    monkeypatch.setattr(updated, "PENALTIES", (100, 1000))
    monkeypatch.setattr(updated, "REPEATS", 1)

    updated.main(["--teaching", path])

    printed = capsys.readouterr().out
    for line in ("training people only", "Everyone at the third exam", "Held-out people, used before", "exam 1, ages 44+", "MySihatPal website"):
        assert line in printed
    assert [item.name for item in tmp_path.iterdir()] == ["teaching.csv"]
