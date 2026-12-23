"""Guideline safety rules for clinician assessments (services/clinical_safety.py)."""

from uuid import uuid4

import pytest

from app.models import PredictionResponse
from app.services import clinical, clinical_safety, ml_client
from tests.test_clinician import CLINICIAN, TODAY_READINGS, _assess, _create_patient, client, in_memory_backend  # noqa: F401


NORMAL = {"prevalent_stroke": 0, "diabetes": 0, "sys_bp": 128, "dia_bp": 82}
VERY_HIGH_BP = {**TODAY_READINGS, "sys_bp": 194, "dia_bp": 122}


def _codes(safety: dict) -> list[str]:
    return [alert["code"] for alert in safety["alerts"]]


@pytest.mark.parametrize("level", ["low", "moderate", "high"])
def test_without_a_rule_the_model_band_is_the_risk_category(level):
    assert clinical_safety.assess(NORMAL, level) == {"score_applies": True, "risk_category": level, "alerts": []}


@pytest.mark.parametrize(("sys_bp", "dia_bp", "flagged"), [(179, 109, False), (180, 90, True), (150, 110, True), (194, 122, True)])
def test_very_high_blood_pressure_is_high_risk_whatever_the_model_says(sys_bp, dia_bp, flagged):
    safety = clinical_safety.assess({**NORMAL, "sys_bp": sys_bp, "dia_bp": dia_bp}, "low")

    assert safety["risk_category"] == ("high" if flagged else "low")
    assert _codes(safety) == (["very_high_blood_pressure"] if flagged else [])
    assert safety["score_applies"] is True


def test_diabetes_is_high_risk_whatever_the_model_says():
    safety = clinical_safety.assess({**NORMAL, "diabetes": 1}, "low")

    assert safety["risk_category"] == "high"
    assert _codes(safety) == ["diabetes"]


def test_previous_stroke_means_the_score_does_not_apply():
    safety = clinical_safety.assess({**NORMAL, "prevalent_stroke": 1}, "low")

    assert safety["score_applies"] is False
    assert safety["risk_category"] == "high"
    assert _codes(safety) == ["established_cvd"]


def test_every_matching_rule_is_reported_with_the_urgent_one_first():
    safety = clinical_safety.assess({"prevalent_stroke": 1, "diabetes": 1, "sys_bp": 185, "dia_bp": 100}, "low")

    assert _codes(safety) == ["very_high_blood_pressure", "established_cvd", "diabetes"]


def test_missing_inputs_do_not_crash_or_flag():
    assert clinical_safety.assess({"sys_bp": None}, "low")["alerts"] == []
    assert clinical_safety.assess(None, "low")["alerts"] == []


# --- the API: every place that shows the score carries the same safety result ---
@pytest.fixture
def low_model(monkeypatch, in_memory_backend):  # noqa: F811
    """The model gives everyone a low score, so any high category comes from the rules."""
    scores = {"next": 0.04}

    async def predict(payload):
        level = "high" if scores["next"] >= 0.2 else "moderate" if scores["next"] >= 0.1 else "low"
        return PredictionResponse(
            model_name=payload["model_name"], risk_score=scores["next"], predicted_class=int(level == "high"), risk_level=level,
            explanation=[], model_version=f"framingham-cvd10-{payload['model_name']}",
            xai={"shap": {"base_value": 0.1, "final_value": scores["next"], "contributions": []}, "lime": {"contributions": []}, "summary": []},
        )

    monkeypatch.setattr(ml_client, "predict", predict)
    return scores


def _get(path: str, **params) -> dict:
    response = client.get(f"/api/clinician/{path}", params={"clinician_id": CLINICIAN, **params})
    assert response.status_code == 200, response.text
    return response.json()


def test_assessment_detail_and_history_carry_the_safety_result(low_model):
    case = _create_patient()["patient_case_id"]
    result_id = _assess(case, measurement=VERY_HIGH_BP)["result_id"]

    detail = _get(f"assessments/{result_id}")["assessment"]
    assert detail["risk_level"] == "low"  # the stored model output is not rewritten
    assert detail["safety"]["risk_category"] == "high"
    assert _get("assessments")["items"][0]["safety"]["risk_category"] == "high"
    assert _get(f"patients/{case}")["assessments"][0]["safety"]["risk_category"] == "high"
    assert _get("patients")["items"][0]["latest_safety"]["risk_category"] == "high"


def test_patient_without_an_assessment_has_no_safety_result():
    _create_patient()
    assert _get("patients")["items"][0]["latest_safety"] is None


def test_other_outcomes_have_no_safety_result(low_model):
    from app.services import storage

    result_id = _assess(_create_patient()["patient_case_id"], measurement=VERY_HIGH_BP)["result_id"]
    storage._results[0]["outcome"] = "unknown"
    assert _get(f"assessments/{result_id}")["assessment"]["safety"] is None


def test_risk_filter_uses_the_risk_category(low_model):
    flagged = _assess(_create_patient()["patient_case_id"], measurement=VERY_HIGH_BP)["result_id"]
    plain = _assess(_create_patient()["patient_case_id"])["result_id"]

    assert [row["result_id"] for row in _get("assessments", risk_level="high")["items"]] == [flagged]
    assert [row["result_id"] for row in _get("assessments", risk_level="low")["items"]] == [plain]


def test_risk_filter_pages_after_filtering(low_model):
    flagged = [_assess(_create_patient()["patient_case_id"], measurement=VERY_HIGH_BP)["result_id"] for _ in range(3)]
    _assess(_create_patient()["patient_case_id"])

    first = _get("assessments", risk_level="high", limit=2)["items"]
    second = _get("assessments", risk_level="high", limit=2, offset=2)["items"]
    assert len(first) == 2
    assert {row["result_id"] for row in first + second} == set(flagged)


def test_home_puts_guideline_high_risk_first_and_counts_it(low_model):
    flagged = _assess(_create_patient()["patient_case_id"], measurement=VERY_HIGH_BP)["result_id"]
    low_model["next"] = 0.15
    for _ in range(9):  # more than the 8 rows Home shows, all with a higher model score
        _assess(_create_patient()["patient_case_id"])

    overview = _get("overview")
    assert overview["needs_review"][0]["result_id"] == flagged
    assert overview["counts"]["high_risk_this_month"] == 1
    assert overview["risk_mix"] == {"low": 0, "moderate": 9, "high": 1}

    worklist = _get("worklist")
    assert worklist["needs_review"][0]["result_id"] == flagged
    assert worklist["counts"]["high_risk_unreviewed"] == 1


def test_rising_risk_follows_the_risk_category(low_model):
    case = _create_patient()["patient_case_id"]
    _assess(case)
    _assess(case, measurement=VERY_HIGH_BP)

    rising = _get("overview")["rising_risk"]
    assert [(row["previous_risk_level"], row["safety"]["risk_category"]) for row in rising] == [("low", "high")]


def test_scores_that_do_not_apply_are_not_compared_for_rising_risk(low_model):
    case = _create_patient(prevalent_stroke=1)["patient_case_id"]
    _assess(case)
    low_model["next"] = 0.4
    _assess(case)

    assert _get("overview")["rising_risk"] == []


def test_database_rows_are_annotated_filtered_and_paged(monkeypatch):
    """The Postgres path returns raw rows; the same rule must run on them before the page is cut."""
    rows = [
        {"result_id": str(uuid4()), "outcome": "cvd_10y", "risk_level": "low", "risk_score": 0.04, "input_features": {**NORMAL, "sys_bp": bp}}
        for bp in (190, 120, 195)
    ]
    monkeypatch.setattr(clinical, "database_enabled", lambda: True)
    sent = {}

    def query(sql, params):
        sent.update(params, sql=sql)
        return [dict(row) for row in rows]

    monkeypatch.setattr(clinical.storage, "_query_database", query)

    items = clinical.list_assessments(CLINICIAN, risk_level="high", limit=1, offset=1)
    assert [row["result_id"] for row in items] == [rows[2]["result_id"]]
    assert (sent["limit"], sent["offset"]) == (None, 0)
    assert "pr.risk_level = " not in sent["sql"]


def test_urgent_blood_pressure_comes_before_other_high_risk_patients(low_model):
    urgent = _assess(_create_patient()["patient_case_id"], measurement=VERY_HIGH_BP)["result_id"]
    low_model["next"] = 0.4
    for _ in range(9):
        _assess(_create_patient()["patient_case_id"])

    assert _get("overview")["needs_review"][0]["result_id"] == urgent
    assert _get("worklist")["needs_review"][0]["result_id"] == urgent
