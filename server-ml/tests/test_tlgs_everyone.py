"""Checks on the Tehran test that includes people with earlier heart disease. All people here are made up."""

import numpy as np
import pandas as pd
import pytest

from scripts import tlgs_everyone as everyone
from scripts import tlgs_experiment as first
from tests.test_tlgs_experiment import YEAR, person
from tests.test_tlgs_risk_model import study_file


def files(disease_free, earlier_disease):
    """The paper's two files: people without earlier disease, and the same people plus those with it."""
    free = study_file(disease_free).assign(prevalence_cvd=0.0)
    return free, pd.concat([free, study_file(earlier_disease).assign(prevalence_cvd=1.0)], ignore_index=True)


def test_adds_earlier_disease_as_an_input_and_keeps_glucose():
    assert "earlier_disease" in everyone.INPUTS and "glucose" in everyone.INPUTS
    assert len(everyone.INPUTS) == 13


def test_families_keep_the_side_they_were_on_and_new_families_are_split_too():
    free, full = files(
        [person(code, cluster_new=code) for code in range(1, 51)],
        [person(100 + code, cluster_new=code) for code in range(1, 51)] + [person(200 + code, cluster_new=200 + code) for code in range(50)],
    )
    held = everyone.held_out_families(free, full)
    before = first.held_out_families(free)
    assert before <= held
    assert not (held - before) & set(free["cluster_new"])
    assert len(held - before) == 10


def test_everyone_of_the_age_is_included_whatever_their_blood_sugar():
    free, full = files(
        [person(1, age1=55, fbs1=80), person(2, age1=55, fbs1=150), person(3, age1=49)],
        [person(4, age1=60, CVD1st=1, CVDsurvival=3 * YEAR)],
    )
    people = everyone.first_phase(full, 50)
    assert people["code"].tolist() == [1, 2, 4]
    assert people["earlier_disease"].tolist() == [0, 0, 1]
    assert people["cvd"].tolist() == [0, 0, 1]


def row(age, name, met, auc=0.73, sensitivity=0.71, specificity=0.63):
    return {"minimum_age": age, "name": name, "met both": met, "auc": auc, "sensitivity": sensitivity, "specificity": specificity}


def test_chooses_the_widest_age_range_that_usually_passes_and_puts_the_best_auc_first():
    rows = [
        row(45, "passes too rarely", 7), row(45, "average too low", 8, sensitivity=0.69),
        row(50, "second", 9, auc=0.72), row(50, "main", 8), row(55, "narrower", 10, auc=0.80),
    ]
    assert everyone.CHOICE_REPEATS == 10
    assert [choice["name"] for choice in everyone.choose(rows)] == ["main", "second"]
    assert everyone.choose(rows[:2]) == []


@pytest.fixture(scope="module")
def study():
    rng = np.random.default_rng(0)

    def people(start, count, risk):
        rows = []
        for code in range(start, start + count):
            age, later = int(rng.integers(40, 80)), code % 10 > 7
            event, seen = int(rng.random() < risk / (1 + np.exp(-(age - 62) / 6))), 8 * YEAR if later else 12 * YEAR
            rows.append(person(code, cluster_new=code // 2, phase=2 if later else 1, age1=age, fbs1=float(rng.normal(105, 10)),
                               sbp1=float(rng.normal(130, 15)), CVD1st=event, Survival=seen,
                               CVDsurvival=float(rng.integers(100, 2500)) if event else seen))
        return rows
    return files(people(0, 1000, 0.6), people(1000, 100, 1.0))


def test_reports_the_groups_and_saves_nothing(study, tmp_path, monkeypatch, capsys):
    paths = [tmp_path / "free.dta", tmp_path / "full.dta"]
    for table, path in zip(study, paths):
        table.to_stata(path, write_index=False)
    monkeypatch.setattr(everyone, "MODELS", ["logistic_regression"])
    monkeypatch.setattr(everyone, "REPEATS", 2)
    monkeypatch.setattr(everyone, "choose", lambda rows: rows[:1])
    monkeypatch.setattr(everyone, "CHOICE_REPEATS", 2)

    everyone.main(["--study", str(paths[0]), "--with-earlier-disease", str(paths[1])])

    printed = capsys.readouterr().out
    for line in ("held-out families, 10 years", "no earlier disease", "later joiners, 7 years", "without glucose", "of 2"):
        assert line in printed
    assert sorted(item.name for item in tmp_path.iterdir()) == ["free.dta", "full.dta"]


def test_at_risk_means_high_blood_pressure_raised_sugar_or_earlier_disease():
    free, full = files(
        [person(1, age1=31, sbp1=150), person(2, age1=31, fbs1=105), person(3, age1=31, hyperdrug1=1), person(4, age1=31, dm=1), person(5, age1=70)],
        [person(6, age1=31)],
    )
    people = everyone.first_phase(full, 30)
    assert people.loc[everyone.at_risk(people), "code"].tolist() == [1, 2, 3, 4, 6]


def test_the_at_risk_group_is_reported_for_people_without_earlier_disease_too(study, tmp_path, monkeypatch, capsys):
    paths = [tmp_path / "free.dta", tmp_path / "full.dta"]
    for table, path in zip(study, paths):
        table.to_stata(path, write_index=False)
    monkeypatch.setattr(everyone, "AT_RISK_MODELS", ["logistic_regression"])
    monkeypatch.setattr(everyone, "REPEATS", 2)

    everyone.main(["--study", str(paths[0]), "--with-earlier-disease", str(paths[1]), "--at-risk"])

    printed = capsys.readouterr().out
    assert "aged 30+ with high blood pressure, raised blood sugar or earlier disease" in printed
    for line in ("held-out families, 10 years", "later joiners, 7 years", "later joiners, no earlier disease", "unseen, no earlier disease", "without glucose",
                 "everyone, overestimate removed", "no earlier disease, overestimate removed"):
        assert line in printed


def test_removing_an_overestimate_brings_the_average_risk_back_to_what_happened(study, monkeypatch):
    people = everyone.first_phase(study[1], 30)
    monkeypatch.setattr(everyone.overall, "cross_checked", lambda people, seed, *_: np.random.default_rng(seed).uniform(0.4, 0.9, len(people)))

    as_it_is = everyone.repeated(people, "any", everyone.INPUTS, 2)
    removed = everyone.repeated(people, "any", everyone.INPUTS, 2, correct=True)

    assert as_it_is["mean_risk"] > as_it_is["observed"] + 0.1
    assert removed["mean_risk"] == pytest.approx(removed["observed"], abs=0.03)
