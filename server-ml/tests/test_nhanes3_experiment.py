"""Checks on how the NHANES III experiment reads the files and defines its outcome. All people here are made up."""

import pandas as pd
import pytest

from scripts import nhanes3_experiment as experiment


def line(columns, **values):
    """A fixed-width line with the given text at each column's position."""
    text = [" "] * max(last for _, last in columns.values())
    for name, value in values.items():
        first, last = columns[name]
        text[first - 1:last] = str(value).rjust(last - first + 1)
    return "".join(text)


ANSWERS = dict(sex=1, age=70, heart_failure=2, stroke=2, heart_attack=2, diabetes=2, high_bp=2, bp_medicine="", ever_smoked=2)
EXAM = dict(pulse=70, systolic=130, diastolic=80, bmi="25.0")
BLOOD = dict(cholesterol=200, hdl=50, glucose=95, hba1c="5.5")
ALIVE = dict(eligible=1, died=0, months=200)


@pytest.fixture
def people(tmp_path):
    def build(*changes):
        rows = {name: [] for name in experiment.FILES}
        for number, change in enumerate(changes, start=1):
            for name, defaults in (("deaths", ALIVE), ("adult", ANSWERS), ("lab", BLOOD), ("exam", EXAM)):
                columns = experiment.FILES[name][1]
                values = {**defaults, **{key: value for key, value in change.items() if key in columns}}
                rows[name].append(line(columns, id=number, **values))
        for name, (file, _) in experiment.FILES.items():
            (tmp_path / file).write_text("\n".join(rows[name]) + "\n")
        return experiment.load_people(tmp_path).set_index("id")
    return build


def test_only_heart_or_stroke_deaths_within_ten_years_count_as_events(people):
    table = people(
        dict(died=1, cause="001", months=120), dict(died=1, cause="005", months=30), dict(died=1, cause="001", months=121),
        dict(died=1, cause="002", months=30), dict(), dict(died=0, months=100), dict(died=1, months=30),
    )
    assert table["cvd"].tolist()[:5] == [1, 1, 0, 0, 0]
    assert table["cvd"].iloc[5:].isna().all()  # not followed for 10 years, and cause of death not known


def test_inputs_are_coded_like_the_app(people):
    table = people(
        dict(sex=2, ever_smoked=1, smokes_now=1, cigarettes=20, bp_medicine=1, diabetes=1),
        dict(systolic=140), dict(ever_smoked=1, smokes_now=2), dict(glucose=888),
    )
    assert table.loc[1, ["sex", "current_smoker", "cigs_per_day", "bp_meds", "diabetes", "glucose"]].tolist() == [0, 1, 20, 1, 1, 95]
    assert table["prevalent_hyp"].tolist() == [0, 1, 0, 0]
    assert table.loc[3, ["current_smoker", "cigs_per_day"]].tolist() == [0, 0]
    assert pd.isna(table.loc[4, "glucose"])
    assert experiment.INPUT_SETS["app inputs"] == experiment.risk_model.FEATURE_COLUMNS


def test_pregnancy_diabetes_does_not_count(people):
    table = people(dict(diabetes=1, only_pregnant=1, other_time=2), dict(diabetes=1, only_pregnant=1, other_time=1))
    assert table["diabetes"].tolist() == [0, 1]


def test_earlier_disease_needs_three_clear_noes_to_be_ruled_out(people):
    table = people(dict(), dict(heart_attack=1), dict(stroke=1), dict(heart_failure=8))
    assert table["earlier_disease"].tolist() == [False, True, True, True]
    assert table["heart_attack"].tolist() == [0, 1, 0, 0]


def test_people_not_eligible_for_follow_up_are_left_out(people):
    assert people(dict(), dict(eligible=2)).index.tolist() == [1]


def test_held_out_people_are_fixed_and_cover_both_groups():
    table = pd.DataFrame({
        **{name: 1.0 for name in experiment.WIDEST_INPUTS},
        "id": range(1000), "age": 65.0, "cvd": [0.0, 0.0, 0.0, 1.0] * 250, "earlier_disease": [False] * 700 + [True] * 300,
    })
    chosen = experiment.held_out(table)
    assert chosen.equals(experiment.held_out(table))
    assert chosen[:700].sum() == 140 and chosen[700:].sum() == 60
