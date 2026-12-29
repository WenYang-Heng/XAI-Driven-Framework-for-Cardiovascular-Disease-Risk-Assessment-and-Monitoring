import numpy as np
import pandas as pd

from scripts import tlgs_experiment as experiment

YEAR = 365.25


def person(code, **changes):
    """One healthy adult in the study file's own column names, seen for 12 years without an event."""
    row = {
        "code": code, "cluster_new": code, "phase": 1, "age1": 50, "sex1": 0, "curntSmkng1": 0, "hyperdrug1": 0, "dm": 0,
        "sbp1": 120, "dbp1": 78, "tc1": 200, "hdl1": 45, "bmi1": 26, "HR12": 75, "fbs1": 90,
        "CVD1st": 0, "CVDsurvival": 12 * YEAR, "Death": 0, "Survival": 12 * YEAR,
    }
    return row | changes


def test_blood_sugar_is_an_input_and_unrecorded_inputs_are_not():
    assert "glucose" in experiment.INPUTS
    assert not {"cigs_per_day", "prevalent_stroke"} & set(experiment.INPUTS)


def test_ten_year_outcomes_leave_out_people_who_were_lost_early():
    cohort = experiment.build_cohort(pd.DataFrame([
        person(1),
        person(2, CVD1st=1, CVDsurvival=4 * YEAR),
        person(3, CVD1st=1, CVDsurvival=11 * YEAR),
        person(4, Death=1, CVDsurvival=5 * YEAR, Survival=5 * YEAR),  # died of something else
        person(5, CVDsurvival=6 * YEAR, Survival=6 * YEAR),  # moved away
        person(6, phase=2, CVD1st=1, CVDsurvival=2 * YEAR),  # joined too late to be followed for 10 years
    ]))

    assert cohort["code"].tolist() == [1, 2, 3, 4]
    assert cohort["cvd"].tolist() == [0, 1, 0, 0]


def test_people_lost_early_can_be_counted_as_having_no_event():
    data = pd.DataFrame([person(1), person(5, CVDsurvival=6 * YEAR, Survival=6 * YEAR)])

    assert experiment.build_cohort(data, keep_lost=True)["cvd"].tolist() == [0, 0]


def test_high_blood_pressure_comes_from_the_readings_or_the_medicine():
    cohort = experiment.build_cohort(pd.DataFrame([
        person(1), person(2, sbp1=140), person(3, dbp1=90), person(4, hyperdrug1=1), person(5, sbp1=None),
    ]))

    assert cohort["prevalent_hyp"].tolist() == [0, 1, 1, 1]
    assert cohort["bp_meds"].tolist() == [0, 0, 0, 1]


def test_families_are_held_out_together():
    data = pd.DataFrame([person(code, cluster_new=code // 3) for code in range(300)])
    held_out = experiment.held_out_families(data)

    assert len(held_out) == 20
    assert held_out == experiment.held_out_families(data.sample(frac=1, random_state=1))


def test_chooses_the_widest_ages_that_passed_every_time():
    def row(age, inputs, met, sensitivity):
        return {"minimum_age": age, "inputs": inputs, "met both": met, "sensitivity": sensitivity, "specificity": "0.700"}

    every_time = experiment.REPEATS
    rows = [
        row(40, "app", every_time - 1, "0.900"), row(55, "app", every_time, "0.800"),
        row(50, "app and HDL", every_time, "0.790"), row(50, "app", every_time, "0.710"), row(50, "app", every_time, "0.720"),
    ]

    assert experiment.choose(rows) is rows[4]
    assert experiment.choose(rows[:1]) is None


def test_risk_groups_are_made_from_the_first_visit():
    cohort = experiment.build_cohort(pd.DataFrame([
        person(1), person(2, fbs1=100), person(3, fbs1=99.9), person(4, dm=1), person(5, sbp1=140),
        person(6, curntSmkng1=1), person(7, tc1=240, bmi1=30),
    ]))
    groups = {name: cohort["code"][members].tolist() for name, members in experiment.risk_groups(cohort).items()}

    assert groups == {
        "1 or more risk factors": [2, 4, 5, 6, 7], "2 or more risk factors": [7],
        "high BP or raised blood sugar": [2, 4, 5], "high BP or diabetes": [4, 5],
        "high BP": [5], "raised blood sugar": [2, 4], "diabetes": [4],
    }


def test_chooses_the_largest_risk_group_that_passed_every_time():
    def row(people, inputs, met):
        return {"people": people, "inputs": inputs, "met both": met, "sensitivity": "0.720", "specificity": "0.640"}

    every_time = experiment.REPEATS
    rows = [row(900, "app", every_time - 1), row(400, "app", every_time), row(700, "app and HDL", every_time)]

    assert experiment.choose(rows, width=lambda row: -row["people"]) is rows[2]


def test_reports_one_held_out_result_and_saves_nothing(tmp_path, monkeypatch, capsys):
    rng = np.random.default_rng(0)
    rows = []
    for code in range(900):
        age = int(rng.integers(30, 80))
        event = int(rng.random() < 1 / (1 + np.exp(-(age - 62) / 5)))
        rows.append(person(code, age1=age, sbp1=float(rng.normal(125, 15)), fbs1=float(rng.normal(95, 15)),
                           CVD1st=event, CVDsurvival=float(rng.integers(100, 3600)) if event else 12 * YEAR))
    path = tmp_path / "study.dta"
    pd.DataFrame(rows).to_stata(path, write_index=False)
    monkeypatch.setattr(experiment, "REPEATS", 1)
    monkeypatch.setattr(experiment, "MODELS", ["logistic_regression"])

    experiment.main(["--study", str(path)])

    printed = capsys.readouterr().out
    assert "logistic_regression, 30+, app" in printed
    assert "3. The one choice, on the held-out people" in printed
    assert "logistic_regression, 30+, app, raised blood sugar" in printed
    assert "6. The one risk group, on the held-out people" in printed
    assert [item.name for item in tmp_path.iterdir()] == ["study.dta"]
