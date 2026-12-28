"""Admin monitoring: fairness by patient group and input drift against the training patients."""
from datetime import date, timedelta

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import monitoring
from app.services.risk_model import get_evaluation_split


client = TestClient(app)


def people(count: int, events: int, risk: float, caught: int = 0, false_alarms: int = 0) -> pd.DataFrame:
    """`events` of `count` people had an event; `caught` of those and `false_alarms` of the rest were flagged."""
    actual = [1] * events + [0] * (count - events)
    flagged = [1] * caught + [0] * (events - caught) + [1] * false_alarms + [0] * (count - events - false_alarms)
    return pd.DataFrame({"actual": actual, "flagged": flagged, "probability": [risk] * count})


def by_name(groups):
    return {group.group: group for group in groups}


def test_group_with_matching_risk_is_calibrated():
    group = monitoring.group_result("A", people(1000, 100, 0.10))

    assert group.observed_rate == 0.1
    assert group.predicted_rate == 0.1
    assert group.calibration_status == "in_line"


@pytest.mark.parametrize("risk, status", [(0.05, "underestimates"), (0.20, "overestimates")])
def test_group_with_wrong_risk_is_flagged(risk, status):
    assert monitoring.group_result("A", people(1000, 100, risk)).calibration_status == status


def test_small_group_gets_no_verdict():
    group = monitoring.group_result("A", people(100, 5, 0.50))

    assert group.calibration_status == "not_enough_data"
    assert group.sensitivity_status == "not_enough_data"


def test_group_whose_events_are_missed_more_often_is_flagged():
    groups = by_name(monitoring.compare_groups([
        ("Women", people(1000, 100, 0.1, caught=20)),
        ("Men", people(1000, 100, 0.1, caught=50)),
    ]))

    assert groups["Women"].sensitivity_status == "misses_more"
    assert groups["Women"].sensitivity_gap == -0.3
    assert groups["Men"].sensitivity_status == "in_line"
    assert groups["Men"].sensitivity_gap == 0


def test_gap_that_chance_could_explain_is_not_flagged():
    groups = by_name(monitoring.compare_groups([
        ("Women", people(400, 40, 0.1, caught=16)),
        ("Men", people(400, 40, 0.1, caught=21)),
    ]))

    assert groups["Women"].sensitivity_status == "in_line"


def test_fairness_covers_everyone_once_by_sex_and_age():
    body = client.get("/monitoring/fairness/logistic_regression").json()

    assert body["decision_threshold"] == 0.2
    assert [attribute["attribute"] for attribute in body["attributes"]] == ["sex", "age_group"]
    for attribute in body["attributes"]:
        assert sum(group["sample_size"] for group in attribute["groups"]) == body["sample_size"] == 3730


# --- Drift ---


def training_records(count: int, **overrides) -> list[dict]:
    rows = get_evaluation_split()[0].sample(count, random_state=1).to_dict("records")
    return [{**row, "day": date(2026, 12, 1).isoformat(), **overrides} for row in rows]


def drift(records: list[dict]) -> dict:
    response = client.post("/monitoring/drift", json={"records": records})
    assert response.status_code == 200, response.text
    return response.json()


def feature(body: dict, name: str) -> dict:
    return next(item for item in body["features"] if item["feature"] == name)


def test_no_drift_verdict_below_the_minimum():
    body = drift(training_records(99, sys_bp=200))

    assert body["ready"] is False
    assert {item["status"] for item in body["features"]} == {"not_enough_data"}
    assert all(item["psi"] is None for item in body["features"])


def test_people_like_the_training_patients_do_not_drift():
    body = drift(training_records(1000))

    assert body["ready"] is True
    assert {item["status"] for item in body["features"]} == {"stable"}


def test_a_shifted_input_is_flagged_and_listed_first():
    body = drift(training_records(300, sys_bp=180))

    assert body["features"][0]["feature"] == "sys_bp"
    assert body["features"][0]["status"] == "significant"
    assert feature(body, "bmi")["status"] == "stable"


def test_values_outside_the_training_range_are_counted_from_the_first_record():
    body = drift([*training_records(2), *training_records(1, age=84, prevalent_stroke=1)])

    assert body["records_outside_training"] == 1
    assert feature(body, "age")["outside_training"] == 1
    assert feature(body, "age")["training_max"] == 70
    # Nobody in the training data had a previous stroke, so the model has never seen one.
    assert feature(body, "prevalent_stroke")["outside_training"] == 1


def test_trend_gives_weekly_averages_with_counts():
    monday = date(2026, 12, 7)
    body = drift([
        *training_records(2, sys_bp=120, day=monday.isoformat()),
        *training_records(1, sys_bp=150, day=(monday + timedelta(days=6)).isoformat()),
        *training_records(1, sys_bp=160, day=(monday + timedelta(days=7)).isoformat()),
    ])

    assert [(week["week"], week["records"], week["means"]["sys_bp"]) for week in body["trend"]] == [
        ("2026-12-07", 3, 130.0),
        ("2026-12-14", 1, 160.0),
    ]


def test_no_records_is_an_empty_answer_not_an_error():
    body = drift([])

    assert body["current_size"] == 0
    assert body["ready"] is False
    assert body["trend"] == []
    assert feature(body, "sys_bp")["current_mean"] is None


def test_lab_ranges_on_the_chart_are_named_in_mmol():
    labels = [bin_["label"] for bin_ in feature(drift(training_records(1)), "tot_chol")["distribution"]]

    assert labels == ["Under 5.2", "5.2 to 5.8", "5.8 to 6.3", "6.3 to 7.0", "7.0 and over"]
    assert feature(drift(training_records(1)), "bmi")["distribution"][0]["label"].startswith("Under 22")
