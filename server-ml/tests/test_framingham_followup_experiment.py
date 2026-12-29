import numpy as np
import pandas as pd

from scripts import framingham_followup_experiment as experiment

YEAR = 365.25


def exam(person, **changes):
    """One healthy first exam in the teaching file's own column names, followed for 24 years."""
    row = {
        "RANDID": person, "PERIOD": 1, "TIME": 0, "SEX": 1, "AGE": 50, "CURSMOKE": 0, "CIGPDAY": 0, "BPMEDS": 0,
        "PREVSTRK": 0, "PREVHYP": 0, "PREVCHD": 0, "DIABETES": 0, "TOTCHOL": 220, "SYSBP": 130, "DIABP": 80,
        "BMI": 25, "HEARTRTE": 75, "GLUCOSE": 80, "ANYCHD": 0, "TIMECHD": 8766, "CVD": 0, "TIMECVD": 8766,
    }
    return row | changes


def write(tmp_path, rows):
    path = tmp_path / "teaching.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    return str(path)


def test_blood_sugar_is_one_of_the_inputs():
    assert "glucose" in experiment.INPUTS


def test_events_count_only_inside_the_follow_up_period(tmp_path):
    data = experiment.load_teaching(write(tmp_path, [
        exam(1),
        exam(2, CVD=1, TIMECVD=17 * YEAR),
        exam(3, ANYCHD=1, TIMECHD=17 * YEAR),  # angina is recorded here and not in CVD
        exam(4, CVD=1, TIMECVD=19 * YEAR),
    ]))

    assert experiment.build_cohort(data, 18)["cvd"].tolist() == [0, 1, 1, 0]
    assert experiment.build_cohort(data, 10)["cvd"].tolist() == [0, 0, 0, 0]


def test_leaves_out_earlier_disease_later_exams_and_missing_blood_sugar(tmp_path):
    data = experiment.load_teaching(write(tmp_path, [
        exam(1), exam(1, PERIOD=2, TIME=2190), exam(2, PREVCHD=1), exam(3, PREVSTRK=1), exam(4, GLUCOSE=None),
    ]))

    assert experiment.build_cohort(data, 18)["RANDID"].tolist() == [1]


def test_the_held_out_people_are_the_same_for_every_follow_up_length(tmp_path):
    data = experiment.load_teaching(write(tmp_path, [exam(person) for person in range(1, 101)]))
    held_out = experiment.held_out_people(data)

    assert len(held_out) == 20
    assert held_out == experiment.held_out_people(data.sample(frac=1, random_state=1))


def test_reports_training_and_held_out_results_and_saves_nothing(tmp_path, monkeypatch, capsys):
    rng = np.random.default_rng(0)
    rows = []
    for person in range(1, 601):
        age = int(rng.integers(35, 70))
        event = int(rng.random() < (age - 30) / 80)
        day = float(rng.integers(100, 8000)) if event else 8766
        rows.append(exam(person, AGE=age, SYSBP=float(rng.normal(130, 15)), GLUCOSE=float(rng.normal(85, 10)),
                         CVD=event, TIMECVD=day))
    path = write(tmp_path, rows)
    monkeypatch.setattr(experiment, "REPEATS", 1)

    experiment.main(["--teaching", path])

    printed = capsys.readouterr().out
    assert "logistic_regression, 18 years" in printed
    assert "held-out people" in printed
    assert [item.name for item in tmp_path.iterdir()] == ["teaching.csv"]
