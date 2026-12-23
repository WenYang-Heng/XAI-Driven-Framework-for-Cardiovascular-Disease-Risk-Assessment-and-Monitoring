"""Lifestyle simulator scored by the 8-rule card: ranking, small crossings, best achievable, errors."""

import math

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import ml_client
from tests.conftest import USER
from tests.test_score_card import CARD_LINES

INTERCEPT, MULTIPLIER = -18.0, 3.511
client = TestClient(app)


def card(inputs: dict) -> dict:
    """What server-ml returns for one input set (same maths as framingham_score.py)."""
    def risk(total):
        return round(1 / (1 + math.exp(-(INTERCEPT + total) / MULTIPLIER)), 4)

    lines = [(field, threshold, label, points, inputs[field] >= threshold) for field, threshold, label, points in CARD_LINES]
    total = sum(points for *_, points, hit in lines if hit)
    level = "low" if risk(total) < 0.10 else "moderate" if risk(total) < 0.20 else "high"
    return {
        "total_points": total, "risk": risk(total), "risk_level": level,
        "breakdown": [
            {"field": f, "threshold": t, "label": lab, "points": p, "applies": hit,
             "risk_if_not_applied": risk(total - p) if hit else None}
            for f, t, lab, p, hit in lines
        ],
    }


@pytest.fixture(autouse=True)
def fake_server_ml(monkeypatch):
    calls = []

    async def score(scenarios):
        calls.append(dict(scenarios))
        return {name: {"name": name, **card(inputs)} for name, inputs in scenarios.items()}

    monkeypatch.setattr(ml_client, "score_card_scenarios", score)
    return calls


BASE = {
    "user_id": USER, "age": 55, "sex": "male", "height_cm": 170, "weight": 65,
    "bp_input_type": "exact", "systolic_bp": 130, "diastolic_bp": 85,
    "cholesterol_input_type": "exact", "total_cholesterol": 190,
    "glucose_category": "normal", "diabetes_history": "no", "smoking_status": "no",
    "activity_level": "medium", "alcohol_intake": "no", "diagnosed_hypertension": "no",
}


def simulate(baseline: dict, scenario: dict):
    return client.post("/api/patient-assessments/simulate", json={"baseline": {**BASE, **baseline}, "scenario": {**BASE, **scenario}})


def test_quitting_smoking_removes_its_points_and_reports_percentage_points():
    smoker = {"smoking_status": "yes", "cigarettes_per_day": "10_or_more"}
    body = simulate(smoker, {"smoking_status": "no"}).json()

    assert body["prediction_source"] == "score_card"
    assert body["baseline"]["total_points"] == 3 + 4 + 2 and body["scenario"]["total_points"] == 7
    assert body["delta_pp"] == round((body["scenario_risk"] - body["baseline_risk"]) * 100, 1) < 0
    (change,) = body["changes"]
    assert change["lever"] == "smoking" and change["points_removed"] == 2 and change["rank"] == 1
    assert change["from_value"] == "smoker (10 or more a day)"
    assert body["pathway"][-1]["risk_score"] == body["scenario_risk"]


def test_equal_point_changes_are_ranked_by_distance_to_the_cut_off_then_fixed_order():
    # Cholesterol 205 is 2.5% above 200; BMI 26.0 is 4% above 25: both lines are worth 2 points.
    baseline = {"total_cholesterol": 205, "weight": 75.1}
    body = simulate(baseline, {"total_cholesterol": 180, "weight": 65}).json()
    assert [c["lever"] for c in body["changes"]] == ["cholesterol", "weight"]
    assert [c["rank"] for c in body["changes"]] == [1, 2]
    assert all(c["points_removed"] == 2 for c in body["changes"])

    # Same distance (smoking counts as 0; cholesterol exactly 200 is 0 too): the fixed order decides.
    smoker = {"smoking_status": "yes", "cigarettes_per_day": "10_or_more", "total_cholesterol": 200}
    body = simulate(smoker, {"smoking_status": "no", "total_cholesterol": 180}).json()
    assert [c["lever"] for c in body["changes"]] == ["smoking", "cholesterol"]


def test_bigger_point_changes_come_first_and_unhelpful_ones_last():
    baseline = {"systolic_bp": 160, "diastolic_bp": 104, "total_cholesterol": 230}
    body = simulate(baseline, {"systolic_bp": 135, "diastolic_bp": 88, "total_cholesterol": 230, "weight": 64}).json()
    assert [(c["lever"], c["points_removed"]) for c in body["changes"]] == [("blood_pressure", 3), ("weight", 0)]


def test_small_threshold_crossing_is_flagged():
    # Height 170: 72.5 kg -> BMI 25.1, 72 kg -> BMI 24.9.
    body = simulate({"weight": 72.5}, {"weight": 72}).json()
    assert body["small_crossing"] is True
    (crossing,) = body["small_crossings"]
    assert (crossing["field"], crossing["from_value"], crossing["to_value"], crossing["threshold"]) == ("BMI", 25.1, 24.9, 25)
    assert body["changes"][0]["small_crossing"] is True


def test_large_change_across_a_cut_off_is_not_a_small_crossing():
    body = simulate({"weight": 90}, {"weight": 70}).json()
    assert body["small_crossing"] is False and body["changes"][0]["points_removed"] == 2


def test_diastolic_101_to_99_is_a_small_crossing():
    body = simulate({"systolic_bp": 150, "diastolic_bp": 101}, {"systolic_bp": 148, "diastolic_bp": 99}).json()
    assert [c["field"] for c in body["small_crossings"]] == ["diaBP"]


def test_best_achievable_removes_every_changeable_line_but_keeps_fixed_ones():
    baseline = {
        "smoking_status": "yes", "cigarettes_per_day": "10_or_more", "diagnosed_hypertension": "yes",
        "systolic_bp": 160, "diastolic_bp": 104, "total_cholesterol": 240, "weight": 85, "diabetes_history": "yes",
    }
    body = simulate(baseline, baseline).json()

    best = body["best_achievable"]
    assert body["baseline"]["total_points"] == 24
    assert best["total_points"] == 3 + 4 + 3  # male, age 50+, diagnosed hypertension stay
    assert body["best_achievable_risk"] == best["risk_score"] < body["baseline_risk"]
    assert best["with_your_doctor"] == ["blood_pressure", "glucose"]
    assert body["changes"] == [] and body["delta_pp"] == 0


def test_best_achievable_needs_no_doctor_for_lifestyle_lines_only():
    body = simulate({"weight": 85}, {"weight": 85}).json()
    assert body["best_achievable"]["with_your_doctor"] == []
    assert body["best_achievable"]["total_points"] == 7


def test_card_lines_mark_fixed_and_changeable_lines():
    body = simulate({"weight": 85}, {"weight": 70}).json()
    lines = {line["field"]: line for line in body["card_lines"]}
    assert not lines["male"]["modifiable"] and not lines["prevalentHyp"]["modifiable"]
    assert lines["prevalentHyp"]["factor"] == "blood_pressure"
    assert lines["BMI"]["baseline_applies"] and not lines["BMI"]["scenario_applies"]


def test_habits_the_card_does_not_use_are_reported_but_not_scored():
    body = simulate({}, {"activity_level": "high", "alcohol_intake": "no", "weight": 65}).json()
    assert body["changes"] == [] and body["delta_pp"] == 0
    body = simulate({"alcohol_intake": "yes", "activity_level": "low"}, {"alcohol_intake": "no", "activity_level": "high"}).json()
    assert body["unscored_changes"] == ["activity", "alcohol"]


def test_two_scoring_calls_per_scenario(fake_server_ml):
    simulate({"weight": 85, "total_cholesterol": 230}, {"weight": 70, "total_cholesterol": 180})
    first, second = fake_server_ml
    assert set(first) == {"baseline", "scenario", "only:weight", "only:cholesterol"}
    assert set(second) == {"best", "step:weight", "step:cholesterol"}


def test_safety_warnings_name_their_factor():
    body = simulate({"weight": 70}, {"weight": 50, "systolic_bp": 85, "diastolic_bp": 55}).json()
    levers = {w["code"]: w["lever"] for w in body["safety_warnings"]}
    assert levers["underweight"] == "weight" and levers["bp_too_low"] == "blood_pressure"


@pytest.mark.parametrize("field, value", [("diagnosed_hypertension", "yes"), ("diabetes_history", "yes"), ("age", 40)])
def test_fixed_inputs_cannot_change(field, value):
    assert simulate({}, {field: value}).status_code == 422


def test_no_fallback_when_server_ml_is_down(monkeypatch):
    async def unavailable(scenarios):
        raise ConnectionError("server-ml unreachable")

    monkeypatch.setattr(ml_client, "score_card_scenarios", unavailable)
    response = simulate({"weight": 85}, {"weight": 70})
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "SCORING_UNAVAILABLE"


def test_rejected_inputs_are_a_422_not_a_retry(monkeypatch):
    import httpx

    async def rejected(scenarios):
        request = httpx.Request("POST", "http://ml/framingham/simulate")
        raise httpx.HTTPStatusError("422", request=request, response=httpx.Response(422, request=request))

    monkeypatch.setattr(ml_client, "score_card_scenarios", rejected)
    response = simulate({"weight": 85}, {"weight": 70})
    assert response.status_code == 422 and response.json()["detail"]["code"] == "INVALID_INPUT"


def test_server_errors_and_malformed_results_are_a_503(monkeypatch):
    import httpx

    async def server_error(scenarios):
        request = httpx.Request("POST", "http://ml/framingham/simulate")
        raise httpx.HTTPStatusError("500", request=request, response=httpx.Response(500, request=request))

    async def missing_points(scenarios):
        return {name: {"name": name, "risk": 0.1, "risk_level": "moderate", "breakdown": []} for name in scenarios}

    async def missing_name(scenarios):
        return {}

    for fake in (server_error, missing_points, missing_name):
        monkeypatch.setattr(ml_client, "score_card_scenarios", fake)
        response = simulate({"weight": 85}, {"weight": 70})
        assert response.status_code == 503 and response.json()["detail"]["code"] == "SCORING_UNAVAILABLE"


def test_confidence_counts_stand_ins_on_either_side():
    unknown_cholesterol = {"cholesterol_input_type": "unknown", "total_cholesterol": None}
    body = simulate(unknown_cholesterol, {"total_cholesterol": 190}).json()
    assert body["missing_inputs"] == ["cholesterol"]
    assert body["confidence_level"] == "medium"


def test_unscored_habits_count_towards_many_changes():
    scenario = {"weight": 60, "total_cholesterol": 180, "activity_level": "high", "alcohol_intake": "yes"}
    body = simulate({"weight": 70, "total_cholesterol": 210}, scenario).json()
    assert len(body["changes"]) == 2 and len(body["unscored_changes"]) == 2
    assert "many_changes" in {w["code"] for w in body["safety_warnings"]}


# --- category inputs ---


def test_cholesterol_category_step_below_the_cut_off_removes_its_points():
    category = {"cholesterol_input_type": "category", "total_cholesterol": None}
    body = simulate({**category, "cholesterol_category": "above_normal"}, {**category, "cholesterol_category": "normal"}).json()
    change = body["changes"][0]
    assert change["lever"] == "cholesterol" and change["points_removed"] == 2
    assert change["small_crossing"] is False  # categories are never small crossings


def test_cholesterol_category_step_that_stays_above_the_cut_off_changes_nothing():
    category = {"cholesterol_input_type": "category", "total_cholesterol": None}
    body = simulate({**category, "cholesterol_category": "well_above_normal"}, {**category, "cholesterol_category": "above_normal"}).json()
    assert body["changes"][0]["points_removed"] == 0
    assert body["delta_pp"] == 0


def test_bp_category_is_never_counted_as_100_plus_or_missing():
    category = {"bp_input_type": "category", "systolic_bp": None, "diastolic_bp": None}
    body = simulate({**category, "bp_category": "well_above_normal"}, {**category, "bp_category": "normal"}).json()
    assert "diastolic_bp" not in body["missing_inputs"]
    assert body["changes"][0]["points_removed"] == 0
    assert not next(line for line in body["card_lines"] if line["field"] == "diaBP")["baseline_applies"]


def test_weight_category_is_used_without_a_height():
    no_height = {"height_cm": None, "weight": None}
    body = simulate({**no_height, "weight_category": "overweight"}, {**no_height, "weight_category": "healthy"}).json()
    assert body["changes"][0]["lever"] == "weight" and body["changes"][0]["points_removed"] == 2
    assert "bmi" not in body["missing_inputs"]


def test_blood_sugar_out_of_the_diabetes_range_removes_its_points():
    body = simulate({"glucose_category": "well_above_normal"}, {"glucose_category": "above_normal"}).json()
    assert body["changes"][0]["points_removed"] == 5
    assert body["best_achievable"]["with_your_doctor"] == []  # not diagnosed


def test_diagnosed_diabetes_keeps_the_blood_sugar_line_and_needs_a_doctor():
    diabetes = {"diabetes_history": "yes", "glucose_category": "well_above_normal"}
    body = simulate(diabetes, {**diabetes, "glucose_category": "normal"}).json()
    assert body["changes"][0]["points_removed"] == 0  # the diagnosis keeps the line on
    assert body["best_achievable"]["with_your_doctor"] == ["glucose"]
    assert body["best_achievable"]["total_points"] == body["baseline"]["total_points"] - 5


# --- same number as the Risk Explorer ---


@pytest.mark.parametrize(
    "intake",
    [
        {},
        {"smoking_status": "yes", "cigarettes_per_day": "under_10", "diagnosed_hypertension": "yes"},
        {"cholesterol_input_type": "category", "total_cholesterol": None, "cholesterol_category": "well_above_normal"},
        {"bp_input_type": "category", "systolic_bp": None, "diastolic_bp": None, "bp_category": "above_normal"},
        {"bp_input_type": "unknown", "systolic_bp": None, "diastolic_bp": None, "height_cm": None, "weight": None},
        {"diabetes_history": "yes", "glucose_category": "unknown", "weight_category": "obese", "height_cm": None, "weight": None},
    ],
)
def test_simulator_baseline_uses_the_same_card_inputs_as_the_assessment(fake_server_ml, intake):
    from app.models import PatientAssessmentRequest
    from app.services import score_card

    body = simulate(intake, intake).json()
    expected, missing = score_card.card_inputs(PatientAssessmentRequest(**{**BASE, **intake}))
    assert fake_server_ml[0]["baseline"] == expected
    assert body["baseline_risk"] == card(expected)["risk"]
    assert body["missing_inputs"] == missing
