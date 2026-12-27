"""Framingham models on the same scale as a market calculator. All people are made up."""

import numpy as np
import pandas as pd
import pytest

from scripts import framingham_market_match as match
from tests.test_framingham_followup_experiment import exam, write

YEAR = 365.25


def third_exam(person, **changes):
    defaults = {"PERIOD": 3, "TIME": 4000, "HDLC": 50, "LDLC": 130, "STROKE": 0, "TIMESTRK": 8766, "DEATH": 0, "TIMEDTH": 8766}
    return exam(person, **(defaults | changes))


def build(tmp_path, rows, period=3):
    return match.build_exam(match.load_teaching(write(tmp_path, rows)), period)


def test_the_chosen_inputs_are_nine_that_the_app_already_asks_for():
    chosen = match.INPUT_SETS[match.CHOSEN[2]]
    assert len(chosen) == 9 and "glucose" in chosen
    assert set(chosen) <= set(match.SERVICE_INPUTS)


def test_events_are_counted_from_the_third_exam(tmp_path):
    people = build(tmp_path, [
        third_exam(1),
        third_exam(2, CVD=1, TIMECVD=4000 + 9 * YEAR),
        third_exam(3, ANYCHD=1, TIMECHD=4000 + 9 * YEAR),  # angina: in the wider outcome, not in the app's
        third_exam(4, CVD=1, TIMECVD=4000 + 11 * YEAR),
        third_exam(5, DEATH=1, TIMEDTH=4000 + 5 * YEAR),
    ])
    assert people["cvd"].tolist() == [0, 1, 0, 0, 0]
    assert people["any_event"].tolist() == [0, 1, 1, 0, 0]
    assert people["other_death"].tolist() == [0, 0, 0, 0, 1]


def test_hdl_is_needed_only_at_the_third_exam_and_earlier_disease_is_left_out(tmp_path):
    rows = [third_exam(1), third_exam(2, HDLC=None), third_exam(3, PREVCHD=1), third_exam(4, PREVSTRK=1),
            third_exam(5, PERIOD=1, TIME=0, HDLC=None)]
    assert build(tmp_path, rows)["RANDID"].tolist() == [1]
    assert build(tmp_path, rows, period=1)["RANDID"].tolist() == [5]


def test_deaths_from_other_causes_count_as_follow_up_ending():
    people = pd.DataFrame({"age": [50.0] * 4, "days": [1000, 2000, 3652.5, 3652.5], "other_death": [1, 0, 0, 0], "any_event": [0, 1, 0, 0]})
    # After the death, the other three stand in for four; one of the three has an event.
    assert match.follow_up_weights(people) == pytest.approx([0, 4 / 3, 4 / 3, 4 / 3])
    assert match.observed_risk(people) == pytest.approx(1 / 3)


def test_the_gap_stops_at_30_percent_and_leaves_out_people_over_74(monkeypatch):
    monkeypatch.setattr(match.same, "website_risk", lambda people: np.array([0.30, 0.10])[: len(people)])
    people = pd.DataFrame({"age": [70.0, 60.0, 80.0]})
    gap = match.gap_to_calculator(people, np.array([0.55, 0.18, 0.99]))
    assert gap == pytest.approx({"average gap": 0.04, "typical gap": 0.04, "within 5 points": 0.5})


@pytest.mark.parametrize("changes, expected", [
    ({}, True), ({"meets 70% / 60%": 0.8}, False), ({"average risk": 0.22}, False), ({"typical gap": 0.05}, False),
])
def test_a_setup_must_pass_every_rule(changes, expected):
    row = {"meets 70% / 60%": 0.9, "average risk": 0.19, "observed": 0.18, "typical gap": 0.03} | changes
    assert match.acceptable(pd.Series(row)) is expected


def test_nobody_is_scored_by_a_model_that_saw_any_of_their_exams(monkeypatch):
    person = np.arange(40)
    exams = {period: pd.DataFrame({"RANDID": person, "cvd": person % 2, "any_event": person % 2}) for period in (1, 2, 3)}

    def check(name, train, other, inputs, seed):
        assert not set(train["RANDID"]) & set(other["RANDID"])
        assert len(train) == 3 * (40 - len(other))
        return other["RANDID"].to_numpy() / 100

    monkeypatch.setattr(match, "fit_and_predict", check)
    assert match.cross_checked(exams, match.CHOSEN, 0) == pytest.approx(person / 100)


def test_reports_all_three_parts_and_saves_nothing(tmp_path, monkeypatch, capsys):
    rng, rows = np.random.default_rng(0), []
    for person in range(1, 401):
        age = int(rng.integers(45, 74))
        event = int(rng.random() < (age - 35) / 70)
        for period, start in ((1, 0), (2, 2000), (3, 4000)):
            rows.append(third_exam(person, PERIOD=period, TIME=start, AGE=age, SEX=1 + person % 2, SYSBP=float(rng.normal(130, 15)),
                                   GLUCOSE=float(rng.normal(85, 10)), CVD=event, TIMECVD=float(rng.integers(4100, 7600)) if event else 8766))
    path = write(tmp_path, rows)
    monkeypatch.setattr(match, "MODELS", ("logistic_regression",))
    monkeypatch.setattr(match, "CHOSEN", ("logistic_regression", *match.CHOSEN[1:]))
    monkeypatch.setattr(match, "SEARCH_REPEATS", 1)
    monkeypatch.setattr(match, "FINAL_REPEATS", 1)

    match.main(["--teaching", path])

    printed = capsys.readouterr().out
    for line in ("Training people only", "Held-out people, scored once", "Everyone at the third exam", "MySihatPal website", "within 5 points"):
        assert line in printed
    assert [item.name for item in tmp_path.iterdir()] == ["teaching.csv"]
