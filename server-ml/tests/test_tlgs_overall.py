import numpy as np
import pandas as pd
import pytest

from scripts import tlgs_overall as overall
from tests.test_tlgs_experiment import YEAR, person
from tests.test_tlgs_risk_model import study_file


@pytest.fixture(scope="module")
def study():
    """Made-up adults with raised blood sugar in families of two. One in five joined later and was seen for 8 years."""
    rng, rows = np.random.default_rng(0), []
    for code in range(1000):
        age, later = int(rng.integers(40, 80)), code % 10 > 7
        event = int(rng.random() < 1 / (1 + np.exp(-(age - 66) / 6)))
        seen = 8 * YEAR if later else 12 * YEAR
        rows.append(person(code, cluster_new=code // 2, phase=2 if later else 1, age1=age, fbs1=float(rng.normal(115, 6)),
                           sbp1=float(rng.normal(130, 15)), CVD1st=event, Survival=seen,
                           CVDsurvival=float(rng.integers(100, 2500)) if event else seen))
    return study_file(rows)


def test_uses_blood_glucose_and_not_heart_rate():
    assert "glucose" in overall.INPUTS
    assert "heart_rate" not in overall.INPUTS
    assert len(overall.INPUTS) == 12


def test_only_people_aged_40_or_over_with_raised_blood_sugar_are_scored():
    training, held_out, later = overall.groups(study_file([
        *[person(code, fbs1=110) for code in range(1, 6)], person(6, fbs1=90), person(7, fbs1=110, age1=39), person(8, fbs1=90, dm=1),
        person(20, phase=2, fbs1=110), person(21, phase=2, fbs1=90),
    ]))

    assert sorted([*training["code"], *held_out["code"]]) == [1, 2, 3, 4, 5, 8]
    assert later["code"].tolist() == [20]


def test_nobody_scored_as_unseen_has_a_relative_in_training(study):
    training, held_out, later = overall.groups(study)

    assert len(held_out) > 0 and len(later) > 0
    assert not set(training["cluster_new"]) & {*held_out["cluster_new"], *later["cluster_new"]}


def test_the_full_check_never_scores_a_person_with_a_model_that_saw_their_family(study, monkeypatch):
    people, seen = overall.groups(study)[0], []

    def spy(name, train, other, inputs):
        seen.append((set(train["cluster_new"]), other))
        return other["age"].to_numpy() / 100

    monkeypatch.setattr(overall, "_fit_and_predict", spy)
    risks = overall.cross_checked(people, seed=0)

    assert risks == pytest.approx(people["age"].to_numpy() / 100)
    assert sum(len(other) for _, other in seen) == len(people)
    assert all(not families & set(other["cluster_new"]) for families, other in seen)


@pytest.mark.parametrize(("auc", "both", "expected"), [(0.74, True, True), (0.70, True, False), (0.74, False, False)])
def test_the_requirement_includes_the_auc(auc, both, expected):
    assert overall.meets_requirement({"auc": auc, "meets_target": both}) is expected


def test_reports_the_overall_result_with_its_parts_and_saves_nothing(study, tmp_path, monkeypatch, capsys):
    path = tmp_path / "study.dta"
    study.to_stata(path, write_index=False)
    monkeypatch.setattr(overall, "MODEL", "logistic_regression")
    monkeypatch.setattr(overall, "REPEATS", 2)

    overall.main(["--study", str(path)])

    printed = capsys.readouterr().out
    for line in ("held-out families, 10 years", "later joiners, 7 years", "all unseen people together", "of 2 repeats"):
        assert line in printed
    assert [item.name for item in tmp_path.iterdir()] == ["study.dta"]
