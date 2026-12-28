"""Checks on how the NHANES 1999-2008 experiment codes answers and its outcome. All people here are made up."""

import numpy as np
import pandas as pd

from scripts import nhanes1999_experiment as experiment

PERSON = dict(
    RIAGENDR=1, RIDAGEYR=70, BPQ020=2, BPQ050A=None, DIQ010=2, MCQ160B=2, MCQ160E=2, MCQ160F=2, SMQ020=2, SMQ040=None,
    BPXPLS=70, BPXSY1=130, BPXDI1=80, BMXBMI=25.0, LBXTC=200, LBDHDL=50, LBXSGL=95, LBXGH=5.5,
    eligible="1", died="0", cause="   ", months="200",
)


def people(*changes):
    raw = pd.DataFrame([{**PERSON, "SEQN": number, **change} for number, change in enumerate(changes, start=1)])
    return experiment.code_people(raw).set_index("id")


def test_inputs_match_the_nhanes3_experiment():
    table = people(dict(RIAGENDR=2, BPQ050A=1, BPQ020=1, DIQ010=1, MCQ160E=1, MCQ160B=1), dict(DIQ010=3), dict(BPXSY1=140))
    assert set(experiment.WIDEST_INPUTS) <= set(table.columns)
    assert table.loc[1, ["sex", "bp_meds", "prevalent_hyp", "diabetes", "heart_attack", "heart_failure"]].tolist() == [0, 1, 1, 1, 1, 1]
    assert table.loc[2, "diabetes"] == 0  # borderline is not diabetes
    assert table["prevalent_hyp"].tolist() == [1, 0, 1]


def test_blood_pressure_is_the_average_of_real_readings():
    table = people(dict(BPXSY1=120, BPXSY2=130, BPXSY3=140, BPXDI1=80, BPXDI2=70, BPXDI3=0))
    assert table.loc[1, ["sys_bp", "dia_bp"]].tolist() == [130, 75]  # a diastolic reading of 0 is not a pressure


def test_cigarettes_come_from_whichever_question_that_year_asked():
    smoker = dict(SMQ020=1, SMQ040=1)
    table = people(
        {**smoker, "SMD070": 20}, {**smoker, "SMQ040": 2, "SMD090": 5}, {**smoker, "SMD070": None, "SMD650": 10},
        {**smoker, "SMD070": 999}, dict(SMQ020=1, SMQ040=3, SMD070=20), dict(),
    )
    assert table["current_smoker"].tolist() == [1, 1, 1, 1, 0, 0]
    assert table.loc[[1, 2, 3, 5, 6], "cigs_per_day"].tolist() == [20, 5, 10, 0, 0]
    assert pd.isna(table.loc[4, "cigs_per_day"])


def test_hdl_is_found_under_each_name():
    table = people(dict(), dict(LBDHDL=None, LBXHDD=40), dict(LBDHDL=None, LBDHDD=60))
    assert table["hdl"].tolist() == [50, 40, 60]


def test_outcome_and_follow_up():
    table = people(
        dict(died="1", cause="001", months="120"), dict(died="1", cause="005", months=" 30"), dict(died="1", cause="001", months="121"),
        dict(died="1", cause="002", months=" 30"), dict(died="0", months="100"), dict(eligible="2"), dict(months="  ."),
    )
    assert table.index.tolist() == [1, 2, 3, 4, 5]  # not eligible, and never examined, are left out
    assert table["cvd"].tolist()[:4] == [1, 1, 0, 0]
    assert pd.isna(table.loc[5, "cvd"])


def test_earlier_disease_needs_three_clear_noes():
    assert people(dict(), dict(MCQ160F=1), dict(MCQ160B=9))["earlier_disease"].tolist() == [False, True, True]


def test_corrected_risks_match_what_happened_and_keep_their_order():
    random = np.random.default_rng(0)
    true_risk = random.uniform(0.02, 0.4, 4000)
    outcomes = (random.random(4000) < true_risk).astype(float)
    odds = 2.5 * true_risk / (1 - true_risk)
    too_high = odds / (1 + odds)
    corrected = experiment.corrected(outcomes, too_high)
    assert too_high.mean() > outcomes.mean() + 0.1
    assert abs(corrected.mean() - outcomes.mean()) < 0.01
    assert np.corrcoef(corrected, too_high)[0, 1] > 0.95
