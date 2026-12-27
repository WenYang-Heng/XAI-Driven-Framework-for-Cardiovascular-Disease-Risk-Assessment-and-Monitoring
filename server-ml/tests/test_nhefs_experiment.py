"""The NHEFS experiment, checked on made-up records with the CDC's own codes."""

import numpy as np
import pandas as pd
import pytest

from app.services import risk_model
from scripts import nhefs_experiment
from scripts.nhefs_experiment import (
    FILES, HABITS, STAY_FILES, SYMPTOMS, build_people, first_event_years, main, outcome_within, read_fixed,
)

# A 60-year-old man examined on 1 June 1973, free of CVD, interviewed in 1983, 1987 and 1992.
FOLLOW_UP = {
    "exam_month": "06", "exam_day": "01", "exam_year": "73", "age": "60", "sex": "1",
    "cause": "", "death_month": "", "death_day": "", "death_year": "",
    "month_82": "07", "day_82": "01", "year_82": "83", "month_86": "", "day_86": "", "year_86": "98",
    "month_87": "07", "day_87": "01", "year_87": "87", "month_92": "09", "day_92": "01", "year_92": "92",
}
NO_INTERVIEWS = {f"year_{wave}": "99" for wave in ("82", "86", "87", "92")}
BASELINE = {
    "history": {"heart_failure": "2", "heart_attack": "2", "high_bp": "2", "stroke": "2", "bp_medicine": "3",
                "kidney_disease": "2", "water_pills": "3", "usual_activity": "2", "exercise": "2"},
    "supplement": {"ever_smoked": "2", "smokes_now": "", "cigarettes": "", "diabetes": "",
                   "told_high_bp": "", "told_hypertension": "", "takes_bp_medicine": "",
                   "breathless": "2", "chest_pain": "2", "chest_pressure": "2", "severe_chest_pain": "2",
                   "leg_pain": "2", "speech_trouble": "2", "weakness": "2"},
    "exam": {"pulse": "072", "systolic": "130", "diastolic": "080"},
    "blood": {"cholesterol": "0210", "cholesterol_note": "0", "urine_glucose": "0"},
    "body": {"kilograms": "08100", "centimetres": "1800"},
}


def died(year: str, cause: str) -> dict:
    return {"cause": cause, "death_month": "06", "death_day": "02", "death_year": year}


def stay(year: str, code: str, position: int = 1) -> dict:
    """A hospital stay; diagnosis codes start in the second of six characters, after a P for 'possible'."""
    code = code if code.startswith("P") else f" {code}"
    return {"month": "06", "day": "15", "year": year, f"diagnosis_{position}": code}


def study(*people: dict) -> dict[str, pd.DataFrame]:
    """People given as {"stays": [...], "history": {...}, ...}; anything not given is the healthy man above."""
    tables = {name: [] for name in ("follow_up", *BASELINE, "stays")}
    for number, changes in enumerate(people):
        key = {"id": f"{number:05d}"}
        tables["follow_up"].append(key | FOLLOW_UP | changes.get("follow_up", {}))
        for name, values in BASELINE.items():
            tables[name].append(key | values | changes.get(name, {}))
        tables["stays"] += [key | values for values in changes.get("stays", [])]
    columns = ["id", "month", "day", "year", *(f"diagnosis_{n}" for n in range(1, 11))]
    frames = {name: pd.DataFrame(rows) for name, rows in tables.items()}
    frames["stays"] = frames["stays"].reindex(columns=columns).fillna("").astype(str)
    return frames


def outcomes(tables, outcome="service", years=10) -> list:
    people, _ = build_people(tables)
    result = outcome_within(people, first_event_years(tables, people, outcome), years)
    return [None if pd.isna(value) else int(value) for value in result]


def test_columns_are_cut_at_the_given_positions(tmp_path):
    path = tmp_path / "file.txt"
    path.write_text("00012AB 7\n00340CD  \n")

    table = read_fixed(path, {"id": (1, 5), "last": (8, 9)})

    assert table.to_dict("list") == {"id": ["00012", "00340"], "last": [" 7", "  "]}


def test_a_heart_attack_or_stroke_in_hospital_is_an_event_wherever_it_is_listed():
    assert outcomes(study({}, {"stays": [stay("78", "4109")]}, {"stays": [stay("80", "436", position=7)]})) == [0, 1, 1]


def test_a_possible_diagnosis_or_another_disease_is_not_an_event():
    assert outcomes(study({"stays": [stay("78", "P4109")]}, {"stays": [stay("78", "4860")]})) == [0, 0]


def test_the_date_of_the_first_event_decides_whether_it_is_in_time():
    late = study({"stays": [stay("88", "4109"), stay("85", "4109")]})

    assert [outcomes(late, years=years) for years in (10, 12, 15)] == [[0], [0], [1]]


def test_angina_counts_only_in_the_wider_outcomes():
    angina = study({"stays": [stay("78", "4139")]})
    heart_failure = study({"stays": [stay("78", "4280")]})

    assert [outcomes(angina, name) for name in ("service", "with_angina", "general_cvd")] == [[0], [1], [1]]
    assert [outcomes(heart_failure, name) for name in ("service", "with_angina", "general_cvd")] == [[0], [0], [1]]


def test_causes_of_death():
    coronary, cancer = {"follow_up": NO_INTERVIEWS | died("80", "4140")}, {"follow_up": NO_INTERVIEWS | died("80", "1629")}
    no_certificate = {"follow_up": NO_INTERVIEWS | died("80", "0000")}

    assert outcomes(study(coronary, cancer, no_certificate)) == [1, 0, None]


def test_people_not_followed_long_enough_are_unknown_not_healthy():
    last_seen_1982 = {"follow_up": NO_INTERVIEWS | {"year_82": "82"}}

    assert outcomes(study({}, last_seen_1982)) == [0, None]


@pytest.mark.parametrize("answers", [
    {"heart_attack": ""}, {"stroke": ""}, {"heart_failure": "1"}, {"heart_failure": "3"},
])
def test_earlier_cvd_is_left_out_including_answers_the_survey_left_blank(answers):
    people, _ = build_people(study({}, {"history": answers}))

    assert list(people["id"]) == ["00000"]


def test_a_cvd_stay_before_the_examination_is_left_out():
    people, _ = build_people(study({}, {"stays": [stay("72", "4109")]}))

    assert list(people["id"]) == ["00000"]


@pytest.mark.parametrize("change", [
    {"exam": {"systolic": "888"}}, {"exam": {"diastolic": "999"}}, {"exam": {"pulse": "888"}},
    {"blood": {"cholesterol": "8888", "cholesterol_note": "8"}}, {"blood": {"cholesterol_note": "1"}},
    {"body": {"kilograms": "88888"}}, {"supplement": {"ever_smoked": ""}},
    {"supplement": {"ever_smoked": "1", "smokes_now": "1", "cigarettes": "88"}},
])
def test_codes_for_missing_and_filled_in_values_are_never_read_as_measurements(change):
    people, counts = build_people(study({}, change))

    assert list(people["id"]) == ["00000"]
    assert counts["no earlier CVD"] == 2


def test_inputs_have_the_units_and_codes_of_the_current_model():
    woman = {"follow_up": {"sex": "2"}, "supplement": {"ever_smoked": "1", "smokes_now": "1", "cigarettes": "20", "diabetes": "1"}}
    people, _ = build_people(study({}, woman))

    assert list(people["sex"]) == [1, 0]
    assert list(people["bmi"].round(1)) == [25.0, 25.0]
    assert list(people["cigs_per_day"]) == [0, 20]
    assert list(people["current_smoker"]) == [0, 1]
    assert list(people["diabetes"]) == [0, 1]
    assert set(risk_model.FEATURE_COLUMNS) - set(people.columns) == {"prevalent_stroke", "glucose"}


def test_blood_pressure_history_comes_from_whichever_questionnaire_was_used():
    first = {"history": {"high_bp": "1", "bp_medicine": "1"}}
    second = {"history": {"high_bp": "", "bp_medicine": ""},
              "supplement": {"told_high_bp": "2", "told_hypertension": "1", "takes_bp_medicine": "1"}}
    second_without = {"history": {"high_bp": "", "bp_medicine": ""},
                      "supplement": {"told_high_bp": "2", "told_hypertension": "2"}}
    people, _ = build_people(study({}, first, second, second_without))

    assert list(people["prevalent_hyp"]) == [0, 1, 1, 0]
    assert list(people["bp_meds"]) == [0, 1, 1, 0]


def test_extra_questions_are_yes_or_no_and_a_blank_is_not_a_yes():
    ex_smoker = {"supplement": {"ever_smoked": "1", "smokes_now": "2", "breathless": "1", "chest_pressure": "1",
                                "weakness": "1", "leg_pain": "8"},
                 "history": {"usual_activity": "3", "exercise": "3", "kidney_disease": "3", "water_pills": "2"}}
    people, _ = build_people(study({}, ex_smoker))
    healthy, other = (dict(zip(HABITS + SYMPTOMS, row)) for row in people[HABITS + SYMPTOMS].to_numpy())

    assert not any(healthy.values())
    assert [name for name, answer in other.items() if answer == 0] == ["severe_chest_pain", "leg_pain"]


def test_urine_glucose_runs_from_none_to_very_dark_and_a_test_not_done_is_unknown():
    codes = ["0", "5", "1", "2", "3", "4", "8", ""]  # the survey codes a trace as 5 and a missing test as 8
    people, _ = build_people(study(*({"blood": {"urine_glucose": code}} for code in codes)))

    assert [None if pd.isna(value) else value for value in people["urine_glucose"]] == [0, 1, 2, 3, 4, 5, None, None]


def write_fixed(path, columns: dict, rows: pd.DataFrame) -> None:
    path.parent.mkdir(exist_ok=True)
    lines = []
    for row in rows.to_dict("records"):
        line = [" "] * max(end for _, end in columns.values())
        for name, (start, end) in columns.items():
            line[start - 1:end] = str(row[name]).ljust(end - start + 1)
        lines.append("".join(line))
    path.write_text("".join(f"{line}\n" for line in lines))


def test_the_whole_run_reports_every_model_and_saves_no_model(tmp_path, capsys, monkeypatch):
    rng = np.random.default_rng(0)
    people = []
    for _ in range(500):
        age, pressure = int(rng.integers(30, 75)), int(rng.normal(135, 20))
        event = rng.random() < 1 / (1 + np.exp(-(-1.2 + 0.09 * (age - 60) + 0.03 * (pressure - 135))))
        people.append({"follow_up": {"age": str(age)}, "exam": {"systolic": f"{pressure:03d}"},
                       "stays": [stay(str(rng.integers(74, 91)), "4109")] if event else []})
    tables = study(*people)
    for name, (file, columns) in FILES.items():
        write_fixed(tmp_path / file, columns, tables[name])
    for number, (file, columns) in enumerate(STAY_FILES):
        write_fixed(tmp_path / file, columns, tables["stays"].iloc[number::len(STAY_FILES)])
    models = tmp_path / "models"
    monkeypatch.setattr(nhefs_experiment, "REPEATS", 1)
    monkeypatch.setattr(risk_model, "MODEL_ARTIFACT_DIR", models)

    main(["--folder", str(tmp_path)])

    printed = capsys.readouterr().out
    for name in ("logistic_regression", "random_forest", "xgboost", "neural_network"):
        assert name in printed
    assert "held-out" in printed
    assert "published Framingham score" in printed
    assert "random_forest, 45+, habits and symptoms" in printed
    assert "random_forest, 45+, habits and symptoms + urine glucose" in printed
    assert not models.exists()
