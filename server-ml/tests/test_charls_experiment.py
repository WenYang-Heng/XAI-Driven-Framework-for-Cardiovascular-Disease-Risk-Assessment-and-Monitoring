"""The CHARLS experiment, checked on made-up files with CHARLS's own variable names and codes."""

import numpy as np
import pandas as pd
import pytest

from app.services import risk_model
from scripts.charls_experiment import build_cohort, main, read_stata_columns, score_at_cutoff


def person(number: int, **changes) -> dict:
    """A 60-year-old man, free of CVD at every interview. Wave 1 and later files use different IDs."""
    row = {
        "ID": f"{number:09d}0{number % 2 + 1:02d}", "ID_w1": f"{number:09d}{number % 2 + 1:02d}",
        "householdID": f"{number:09d}0", "ragender": 1, "r1agey": 60, "r1smoken": 0, "r1smokef": 0,
        "r1rxhibp": 0, "r1hibpe": 0, "r1diabe": 0, "r1systo": 130, "r1diasto": 75, "r1mbmi": 24, "r1pulse": 72,
    }
    row |= {f"r{wave}{disease}": 0 for wave in (1, 2, 3, 4) for disease in ("hearte", "stroke")}
    return row | changes


def harmonized(*people: dict) -> pd.DataFrame:
    return pd.DataFrame(people).rename(columns=str.lower)


def blood_for(people: pd.DataFrame, **changes) -> pd.DataFrame:
    """The 2011 blood file is keyed by the wave 1 ID."""
    return pd.DataFrame({"id": people["id_w1"], "newglu": 105.0, "newcho": 190.0} | changes)


def outcomes(people: pd.DataFrame, wave5: pd.DataFrame | None = None) -> dict[str, int]:
    cohort, _ = build_cohort(people, blood_for(people), wave5)
    return dict(zip(cohort["id"], cohort["cvd"]))


def test_columns_are_found_whatever_their_letter_case(tmp_path):
    path = tmp_path / "file.dta"
    pd.DataFrame({"ID": ["a"], "NewGlu": [100.0], "extra": [1]}).to_stata(path, write_index=False)

    assert list(read_stata_columns(path, ["id", "newglu"]).columns) == ["id", "newglu"]


def test_missing_columns_are_named(tmp_path):
    path = tmp_path / "file.dta"
    pd.DataFrame({"ID": ["a"]}).to_stata(path, write_index=False)

    with pytest.raises(ValueError, match="file.dta.*newglu"):
        read_stata_columns(path, ["id", "newglu"])


def test_heart_disease_or_stroke_at_any_later_interview_is_an_event():
    people = harmonized(person(1), person(2, r2hearte=1, r3hearte=1, r4hearte=1), person(3, r4stroke=1))

    assert list(outcomes(people).values()) == [0, 1, 1]


@pytest.mark.parametrize("change", [
    {"r1hearte": 1}, {"r1stroke": 1}, {"r1hearte": np.nan}, {"r1agey": 44}, {"r1systo": np.nan}, {"r1mbmi": 2755},
], ids=["heart disease", "stroke", "unknown history", "under 45", "no blood pressure", "impossible BMI"])
def test_people_who_cannot_be_used_at_baseline_are_left_out(change):
    people = harmonized(person(1), person(2, **change))

    assert list(outcomes(people)) == [people["id"][0]]


def test_people_not_seen_at_the_last_interview_are_left_out_with_or_without_an_event():
    lost = {"r4hearte": np.nan, "r4stroke": np.nan}
    people = harmonized(person(1), person(2, **lost), person(3, r2hearte=1, **lost))

    cohort, counts = build_cohort(people, blood_for(people))

    assert list(cohort["id"]) == [people["id"][0]]
    assert counts["seen at the last interview"] == 1


def test_blood_results_are_joined_on_the_wave_1_id():
    people = harmonized(person(1), person(2))
    blood = blood_for(people, newcho=[150.0, 250.0]).iloc[::-1]

    cohort, _ = build_cohort(people, blood)

    assert list(cohort["tot_chol"]) == [150.0, 250.0]


def test_inputs_use_the_same_names_and_codes_as_the_current_model():
    people = harmonized(person(1, ragender=1), person(2, ragender=2))

    cohort, _ = build_cohort(people, blood_for(people))

    assert list(cohort["sex"]) == [1, 0]
    assert set(risk_model.FEATURE_COLUMNS) - set(cohort.columns) == {"prevalent_stroke"}


def test_the_2020_interview_adds_new_and_previously_reported_disease():
    people = harmonized(person(1), person(2), person(3), person(4))
    # DA003: ever told by a doctor (1 yes, 2 no). DA002: how a disease reported earlier has changed
    # (1-3), or 99 if the person did not have it.
    wave5 = pd.DataFrame({
        "id": people["id"],
        "da002_7_": [np.nan, np.nan, 3, 99], "da003_7_": [2, 1, np.nan, 2],
        "da002_8_": np.nan, "da003_8_": [2, 2, 2, 2],
    })

    assert list(outcomes(people, wave5).values()) == [0, 1, 1, 0]


def test_disease_reported_earlier_still_counts_when_2020_does_not_ask_again():
    people = harmonized(person(1), person(2, r3stroke=1, r4stroke=1), person(3))
    wave5 = pd.DataFrame({"id": people["id"][:2], "da002_7_": np.nan, "da002_8_": np.nan,
                          "da003_7_": [2, 2], "da003_8_": [2, np.nan]})

    # The third person was not interviewed in 2020.
    assert list(outcomes(people, wave5).values()) == [0, 1]


def test_the_cutoff_itself_counts_as_flagged():
    result = score_at_cutoff(np.array([1, 1, 0, 0, 0]), np.array([0.20, 0.10, 0.19, 0.05, 0.30]), 0.20)

    assert result["sensitivity"] == 0.5
    assert result["specificity"] == pytest.approx(2 / 3)
    assert not result["meets_target"]


def test_the_whole_run_reports_every_model_and_saves_no_model(tmp_path, capsys, monkeypatch):
    rng = np.random.default_rng(0)
    people = []
    for number in range(400):
        age, pressure = int(rng.integers(45, 80)), float(rng.normal(130, 20))
        event = int(rng.random() < 1 / (1 + np.exp(-(-1.4 + 0.08 * (age - 60) + 0.03 * (pressure - 130)))))
        people.append(person(number, r1agey=age, r1systo=pressure, r4hearte=event))
    table = pd.DataFrame(people)
    table.to_stata(tmp_path / "h.dta", write_index=False)
    blood_for(table.rename(columns=str.lower)).to_stata(tmp_path / "b.dta", write_index=False)
    models = tmp_path / "models"
    monkeypatch.setattr(risk_model, "MODEL_ARTIFACT_DIR", models)

    main(["--harmonized", str(tmp_path / "h.dta"), "--blood", str(tmp_path / "b.dta")])

    printed = capsys.readouterr().out
    for name in ("logistic_regression", "random_forest", "xgboost", "neural_network"):
        assert name in printed
    assert "sensitivity" in printed
    assert not models.exists()
