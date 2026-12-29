import json

import numpy as np
import pandas as pd
import pytest

from scripts import tlgs_risk_model as risk_model
from tests.test_tlgs_experiment import YEAR, person


def study_file(rows):
    """Adds the columns that the first experiment did not use."""
    return pd.DataFrame([{"ceratenin1": 1.0, "familiy_history": 0, "tg1": 150, "waist1": 90, **row} for row in rows])


@pytest.fixture(scope="module")
def people():
    """Made-up adults in whom a higher blood pressure goes with FEWER events, as heart rate did in the real data."""
    rng = np.random.default_rng(0)
    table = pd.DataFrame({
        "age": rng.uniform(40, 75, 900), "sex": rng.integers(0, 2, 900), "sys_bp": rng.normal(130, 18, 900),
        "hdl": rng.normal(45, 10, 900), "glucose": rng.normal(110, 25, 900),
    })
    score = (table["age"] - 58) / 8 - (table["sys_bp"] - 130) / 25 + (table["glucose"] - 110) / 40 - 1.2
    return table.assign(cvd=(score + rng.logistic(size=900) > 0).astype(int))


@pytest.fixture(scope="module")
def model(people):
    return risk_model.DirectionNetwork(list(people.columns[:-1]), hidden=4).fit(people)


@pytest.mark.parametrize(("name", "change", "direction"), [("age", 9, 1), ("sys_bp", 20, 1), ("glucose", 30, 1), ("hdl", 12, -1)])
def test_an_input_can_only_act_in_its_known_direction(people, model, name, change, direction):
    difference = model.risk(people.assign(**{name: people[name] + change})) - model.risk(people)

    assert (direction * difference >= -1e-12).all()


def test_the_model_still_learns_and_its_average_risk_matches_the_event_rate(people, model):
    risks = model.risk(people)

    assert risks[people["cvd"] == 1].mean() > risks[people["cvd"] == 0].mean() + 0.1
    assert risks.mean() == pytest.approx(people["cvd"].mean(), abs=0.01)


def test_training_twice_gives_the_same_model(people, model):
    again = risk_model.DirectionNetwork(model.inputs, hidden=4).fit(people)

    assert again.risk(people) == pytest.approx(model.risk(people), abs=1e-12)


def test_a_saved_model_gives_the_same_risks_and_holds_no_patients(people, model, tmp_path):
    path = tmp_path / "model.json"
    path.write_text(json.dumps(model.to_dict()))
    saved = json.loads(path.read_text())

    assert risk_model.DirectionNetwork.from_dict(saved).risk(people) == pytest.approx(model.risk(people))
    assert set(saved) == {"inputs", "hidden", "center", "spread", "members"}


def test_outcomes_by_a_given_year():
    people = risk_model.load_people(study_file([
        person(1), person(2, CVD1st=1, CVDsurvival=4 * YEAR), person(3, CVD1st=1, CVDsurvival=8 * YEAR),
        person(4, CVDsurvival=6 * YEAR, Survival=6 * YEAR), person(5, Death=1, CVDsurvival=3 * YEAR),
    ]))

    assert risk_model.outcome_by(people, 10)["code"].tolist() == [1, 2, 3, 5]
    assert risk_model.outcome_by(people, 10)["cvd"].tolist() == [0, 1, 1, 0]
    assert risk_model.outcome_by(people, 5)["cvd"].tolist() == [0, 1, 0, 0, 0]


def test_later_joiners_are_new_only_if_no_relative_was_trained_on():
    people = risk_model.load_people(study_file([
        *[person(code) for code in range(1, 11)], person(20, phase=2, cluster_new=1), person(21, phase=2, cluster_new=99),
    ]))
    training, held_out, later = risk_model.split(people, held_out={10})

    assert training["code"].tolist() == list(range(1, 10))
    assert held_out["code"].tolist() == [10]
    assert later["code"].tolist() == [21]


def test_raised_blood_sugar_group():
    people = risk_model.load_people(study_file([person(1), person(2, fbs1=100), person(3, dm=1), person(4, fbs1=130, age1=39)]))

    assert people["raised_sugar_40"].tolist() == [False, True, True, False]


def row(auc, both, inputs, behind, error):
    return {"auc": auc, "both": both, "inputs": inputs, "behind": behind, "error": error}


def test_the_simplest_model_tied_with_the_best_is_chosen():
    best, tied = row(0.740, 0.9, 13, 0, 0), row(0.737, 0.8, 9, 0.003, 0.004)

    assert risk_model.choose([best, tied]) is tied
    assert risk_model.choose([best, tied | {"behind": 0.006}]) is best


def test_a_model_that_often_misses_a_target_is_never_chosen():
    assert risk_model.choose([row(0.78, 0.7, 9, 0, 0)]) is None
