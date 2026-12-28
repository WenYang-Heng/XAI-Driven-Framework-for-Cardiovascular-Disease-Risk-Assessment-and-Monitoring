"""The Tehran model as the clinician default: two more inputs, two more rules, and older assessments left as they were."""

import re
from pathlib import Path
from typing import get_args

import pytest
from pydantic import ValidationError

from app import features
from app.models import MeasurementCreate, ModelMetricsResponse, ModelName, PatientHistory, PredictionRequest, PredictionResponse
from app.services import clinical, clinical_safety, ml_client, monitoring, storage
from tests.test_clinician import (  # noqa: F401
    CLINICIAN, QUICK_FEATURES, TODAY_READINGS, _assess, _create_patient, client, in_memory_backend,
)


TEHRAN_VERSION = "tehran-cvd10-tehran_network"
TEHRAN_INPUTS = {
    "sex", "age", "current_smoker", "bp_meds", "diabetes", "tot_chol", "hdl", "sys_bp", "glucose", "earlier_disease",
}
NEW = {"sex": 1, "age": 58, "prevalent_stroke": 0, "prevalent_chd": 0, "diabetes": 0, "sys_bp": 128, "dia_bp": 82, "hdl": 45}
BEFORE = {name: value for name, value in NEW.items() if name not in ("prevalent_chd", "hdl")}


@pytest.fixture(autouse=True)
def tehran_by_default(monkeypatch, in_memory_backend):  # noqa: F811
    monkeypatch.setattr(clinical, "_memory_default_model", clinical.DEFAULT_MODEL_FALLBACK)
    sent = {"score": 0.04, "predict": [], "scores": [], "context": []}

    async def predict(payload):
        sent["predict"].append(payload)
        tehran = payload["model_name"] == "tehran_network"
        contributions = [{"feature": name, "value": 0.01} for name in features.model_inputs(payload["model_name"])]
        level = "high" if sent["score"] >= 0.2 else "moderate" if sent["score"] >= 0.1 else "low"
        return PredictionResponse(
            model_name=payload["model_name"], risk_score=sent["score"], predicted_class=int(level == "high"), risk_level=level,
            explanation=[], model_version=TEHRAN_VERSION if tehran else f"framingham-cvd10-{payload['model_name']}",
            xai={"shap": {"base_value": 0.1, "final_value": sent["score"], "contributions": contributions},
                 "lime": {"contributions": contributions}, "summary": []},
        )

    async def scores(values):
        sent["scores"].append(values)
        names = ["tehran_network"] if "hdl" in values else []
        return [{"model_name": name, "risk_score": 0.1, "risk_level": "moderate"} for name in [*names, "logistic_regression"]]

    async def context(payload):
        sent["context"].append(payload)
        return {"available": True, "risk_score": sent["score"]}

    monkeypatch.setattr(ml_client, "predict", predict)
    monkeypatch.setattr(ml_client, "predict_scores", scores)
    monkeypatch.setattr(ml_client, "predict_context", context)
    return sent


def _quick(**changes):
    return client.post("/api/clinician/assessments", json={"clinician_id": CLINICIAN, "features": {**QUICK_FEATURES, **changes}})


def _get(path: str, **params) -> dict:
    response = client.get(f"/api/clinician/{path}", params={"clinician_id": CLINICIAN, **params})
    assert response.status_code == 200, response.text
    return response.json()


def _as_saved_before(result_id: str) -> None:
    """Turn a saved assessment into one from before the change: 14 inputs, scored by logistic regression."""
    result = next(row for row in storage._results if row["result_id"] == result_id)
    result.update(model_name="logistic_regression", model_version="framingham-cvd10-logistic_regression")
    request = next(row for row in storage._requests if row["request_id"] == result["request_id"])
    request["input_features"] = {k: v for k, v in request["input_features"].items() if k not in ("hdl", "prevalent_chd")}


# --- the model ---
def test_the_tehran_model_is_the_default_and_the_others_stay_for_comparison():
    assert clinical.DEFAULT_MODEL_FALLBACK == "tehran_network"
    models = {model["model_name"]: model for model in clinical.list_models()}
    assert models["tehran_network"]["is_default"] and models["tehran_network"]["is_active"]
    assert models["tehran_network"]["model_version"] == TEHRAN_VERSION
    assert models["tehran_network"]["dataset_name"] == "Tehran Lipid and Glucose Study"
    assert models["logistic_regression"]["is_active"]
    assert models["logistic_regression"]["dataset_name"] == "Framingham Heart Study"
    assert clinical.CLINICAL_MODELS >= {"tehran_network", "logistic_regression", "random_forest", "xgboost", "neural_network"}


def test_a_new_assessment_sends_and_saves_all_sixteen_inputs(tehran_by_default):
    case = _create_patient(prevalent_chd=0)["patient_case_id"]
    result = _assess(case, measurement={**TODAY_READINGS, "hdl": 42})

    sent = tehran_by_default["predict"][0]
    assert sent["model_name"] == "tehran_network"
    assert (sent["hdl"], sent["prevalent_chd"]) == (42, 0)
    detail = _get(f"assessments/{result['result_id']}")["assessment"]
    assert set(detail["input_features"]) == set(features.FEATURE_COLUMNS) and len(features.FEATURE_COLUMNS) == 16
    assert detail["outcome"] == "cvd_10y"
    assert detail["input_sources"]["hdl"]["source"] == "clinician"


def test_saved_reasons_are_about_the_models_own_ten_inputs():
    _quick(prevalent_stroke=1)
    for saved in storage._xai_explanations:
        rows = {row["feature"]: row for row in saved["all_feature_contributions"]}
        assert set(rows) == TEHRAN_INPUTS
        assert rows["earlier_disease"]["input_value"] == 1
        assert rows["age"]["input_value"] == QUICK_FEATURES["age"]


# --- the two new inputs ---
def test_an_existing_patient_is_asked_for_the_two_new_inputs():
    case = _create_patient(prevalent_chd=None)["patient_case_id"]
    missing = {**TODAY_READINGS, "hdl": None}
    response = client.post(f"/api/clinician/patients/{case}/assessments", json={"clinician_id": CLINICIAN, "measurement": missing})
    assert response.status_code == 422
    assert "hdl" in response.text and "prevalent_chd" in response.text
    assert {"hdl", "prevalent_chd"} <= set(_get(f"patients/{case}/prefill")["missing"])


def test_hdl_and_earlier_heart_disease_are_reused_at_the_next_visit():
    case = _create_patient(prevalent_chd=None)["patient_case_id"]
    _assess(case, measurement={**TODAY_READINGS, "hdl": 42}, history={"prevalent_chd": 1})
    fields = _get(f"patients/{case}/prefill")["fields"]
    assert fields["hdl"]["value"] == 42
    assert (fields["prevalent_chd"]["value"], fields["prevalent_chd"]["source"]) == (1, "clinician_verified")


@pytest.mark.parametrize("hdl", [9.9, 201])
def test_impossible_hdl_is_refused(hdl):
    with pytest.raises(ValidationError):
        MeasurementCreate(hdl=hdl)
    assert _quick(hdl=hdl).status_code == 422


def test_hdl_cannot_be_more_than_total_cholesterol():
    response = _quick(hdl=150, tot_chol=140)
    assert response.status_code == 422
    assert "hdl must be lower than tot_chol" in response.text


def test_earlier_heart_disease_is_yes_or_no():
    with pytest.raises(ValidationError):
        PatientHistory(prevalent_chd=2)
    assert _quick(prevalent_chd=2).status_code == 422


def test_a_direct_prediction_needs_both():
    PredictionRequest(**QUICK_FEATURES)
    for name in ("hdl", "prevalent_chd"):
        with pytest.raises(ValidationError):
            PredictionRequest(**{key: value for key, value in QUICK_FEATURES.items() if key != name})
    assert PredictionRequest(**QUICK_FEATURES).model_name == "tehran_network"


# --- the rules ---
def _codes(safety: dict) -> list[str]:
    return [alert["code"] for alert in safety["alerts"]]


@pytest.mark.parametrize(("history", "title"), [
    ({"prevalent_chd": 1}, "Earlier heart disease"),
    ({"prevalent_stroke": 1}, "Previous stroke"),
    ({"prevalent_chd": 1, "prevalent_stroke": 1}, "Earlier heart disease and stroke"),
])
def test_earlier_disease_is_always_high_risk_without_a_percentage(history, title):
    safety = clinical_safety.assess({**NEW, **history}, "low")
    assert (safety["score_applies"], safety["risk_category"]) == (False, "high")
    assert _codes(safety) == ["established_cvd"]
    assert safety["alerts"][0]["title"].startswith(f"{title}:")


@pytest.mark.parametrize(("age", "enough"), [(18, False), (29, False), (30, True), (58, True)])
def test_under_thirty_there_is_no_percentage_and_no_band(age, enough):
    safety = clinical_safety.assess({**NEW, "age": age}, "low")
    assert safety["score_applies"] is enough
    assert safety["risk_category"] == ("low" if enough else None)
    assert _codes(safety) == ([] if enough else ["not_enough_data"])


@pytest.mark.parametrize(("finding", "code"), [
    ({"sys_bp": 190}, "very_high_blood_pressure"), ({"diabetes": 1}, "diabetes"), ({"prevalent_chd": 1}, "established_cvd"),
])
def test_under_thirty_the_warning_rules_still_work(finding, code):
    safety = clinical_safety.assess({**NEW, "age": 25, **finding}, "low")
    assert safety["risk_category"] == "high"
    assert safety["score_applies"] is False
    assert _codes(safety)[0] == code


def test_assessments_saved_before_the_change_keep_their_percentage():
    assert clinical_safety.assess({**BEFORE, "age": 25}, "low") == {"score_applies": True, "risk_category": "low", "alerts": []}


def test_an_assessment_without_a_band_does_not_break_the_lists(tehran_by_default):
    case = _create_patient(date_of_birth="2001-01-01")["patient_case_id"]
    young = [_assess(case)["result_id"], _assess(case)["result_id"]]
    tehran_by_default["score"] = 0.3
    older = _assess(_create_patient()["patient_case_id"])["result_id"]

    assert [row["safety"]["risk_category"] for row in _get(f"patients/{case}")["assessments"]] == [None, None]
    overview = _get("overview")
    assert overview["risk_mix"] == {"low": 0, "moderate": 0, "high": 1}
    assert overview["rising_risk"] == []
    assert _get("worklist")["needs_review"][0]["result_id"] == older
    assert {row["result_id"] for row in _get("assessments")["items"]} == {*young, older}
    for level in ("low", "moderate"):
        assert _get("assessments", risk_level=level)["items"] == []


def test_a_batch_row_carries_the_same_rules(tehran_by_default, monkeypatch):
    from app.models import BatchPredictionResponse

    people = [{**QUICK_FEATURES, "age": 25}, {**QUICK_FEATURES, "prevalent_chd": 1}, QUICK_FEATURES]
    text = "\n".join([",".join(QUICK_FEATURES), *(",".join(str(person[name]) for name in QUICK_FEATURES) for person in people)])

    async def batch(content, file_name, file_type, model_name):
        row = {"status": "success", "risk_score": 0.04, "risk_level": "low", "predicted_class": 0, "model_version": TEHRAN_VERSION}
        return BatchPredictionResponse(
            model_name=model_name, summary={"total_rows": 3, "successful_rows": 3, "failed_rows": 0},
            results=[{"row_number": number, **row} for number in (1, 2, 3)],
        )

    monkeypatch.setattr(ml_client, "predict_batch_bytes", batch)
    upload = client.post("/api/batch/uploads", data={"model_name": "tehran_network", "patient_reference_mode": "auto_generate"},
                         files={"file": ("people.csv", text, "text/csv")}).json()["upload_id"]
    result = client.post(f"/api/batch/uploads/{upload}/confirm",
                         json={"model_name": "tehran_network", "patient_reference_mode": "auto_generate"}).json()
    assert [row["safety"]["risk_category"] for row in result["results"]] == [None, "high", "low"]


def test_a_batch_file_without_the_new_columns_says_which_are_missing():
    names = [name for name in QUICK_FEATURES if name not in ("hdl", "prevalent_chd")]
    text = ",".join(names) + "\n" + ",".join(str(QUICK_FEATURES[name]) for name in names)
    upload = client.post("/api/batch/uploads", data={"model_name": "tehran_network", "patient_reference_mode": "auto_generate"},
                         files={"file": ("people.csv", text, "text/csv")}).json()["upload_id"]
    row = client.post(f"/api/batch/uploads/{upload}/preview", json={
        "upload_id": upload, "model_name": "tehran_network", "patient_reference_mode": "auto_generate",
    }).json()["rows"][0]
    assert row["status"] == "invalid"
    assert "hdl" in row["errors"][0] and "prevalent_chd" in row["errors"][0]


# --- assessments saved before the change ---
def test_older_assessments_are_still_compared_and_explained(tehran_by_default):
    result_id = _quick().json()["result_id"]
    _as_saved_before(result_id)

    agreement = _get(f"assessments/{result_id}/agreement")["agreement"]
    assert [score["model_name"] for score in agreement["scores"]] == ["logistic_regression"]
    assert set(tehran_by_default["scores"][-1]) == set(features.FRAMINGHAM_INPUTS)
    assert _get(f"assessments/{result_id}/context")["context"]["available"] is True
    explained = client.post(f"/api/clinician/assessments/{result_id}/explain",
                            json={"clinician_id": CLINICIAN, "model_name": "random_forest"})
    assert explained.status_code == 200


def test_the_tehran_model_cannot_explain_an_older_assessment():
    result_id = _quick().json()["result_id"]
    _as_saved_before(result_id)
    response = client.post(f"/api/clinician/assessments/{result_id}/explain",
                           json={"clinician_id": CLINICIAN, "model_name": "tehran_network"})
    assert response.status_code == 422
    assert "HDL" in response.text


def test_a_change_of_model_is_not_reported_as_rising_risk(tehran_by_default):
    case = _create_patient()["patient_case_id"]
    _as_saved_before(_assess(case)["result_id"])
    tehran_by_default["score"] = 0.3
    _assess(case)
    assert _get("overview")["rising_risk"] == []

    tehran_by_default["score"] = 0.4
    latest = _assess(case)["result_id"]
    assert [row["result_id"] for row in _get("overview")["rising_risk"]] == [latest]


def test_a_new_warning_is_still_reported_as_rising_risk_after_a_change_of_model():
    case = _create_patient()["patient_case_id"]
    _as_saved_before(_assess(case)["result_id"])
    latest = _assess(case, measurement={**TODAY_READINGS, "sys_bp": 194, "dia_bp": 122})["result_id"]
    assert [row["result_id"] for row in _get("overview")["rising_risk"]] == [latest]


def test_drift_checks_the_default_model_and_accepts_older_records(monkeypatch):
    sent = {}

    async def drift(records, model_name):
        sent.update(records=records, model_name=model_name)
        return {}

    monkeypatch.setattr(ml_client, "compute_drift", drift)
    _as_saved_before(_quick().json()["result_id"])
    _quick()
    import asyncio
    asyncio.run(monitoring.drift(7))
    assert sent["model_name"] == "tehran_network"
    assert sorted(record["hdl"] is None for record in sent["records"]) == [False, True]


# --- charts and metrics ---
def test_the_overall_chart_for_the_tehran_model_has_its_ten_inputs(tmp_path, monkeypatch):
    import json

    monkeypatch.setattr(storage, "LOCAL_SHAP_DIR", tmp_path)
    row = {
        "global_explanation_id": "local", "model_id": "tehran_network", "generation_status": "completed", "samples_explained": 300,
        "ml_models": {"model_name": "tehran_network", "model_version": TEHRAN_VERSION},
        "feature_importance": [
            {"feature": name, "mean_abs_shap": 0.01, "rank": rank} for rank, name in enumerate(sorted(TEHRAN_INPUTS), 1)
        ],
    }
    (tmp_path / f"{TEHRAN_VERSION}.json").write_text(json.dumps(row))
    chart = client.get("/api/models/tehran_network/global-shap")
    assert chart.status_code == 200
    assert {entry["feature"]: entry["display_name"] for entry in chart.json()["feature_importance"]}["earlier_disease"] == (
        "Earlier Heart Disease or Stroke"
    )


def test_metrics_keep_who_was_tested_and_which_study():
    import asyncio

    metrics = ModelMetricsResponse(
        model_name="tehran_network", evaluated_on="549 adults", accuracy=0.7, precision=0.4, sensitivity_recall=0.83, specificity=0.65,
        f1_score=0.5, auc_roc=0.8, confusion_matrix={"true_negative": 1, "false_positive": 1, "false_negative": 1, "true_positive": 1},
    )
    assert metrics.evaluated_on == "549 adults"
    storage._model_metric_snapshots.clear()
    asyncio.run(storage.save_model_metric_snapshot(metrics.model_dump(mode="json")))
    assert storage._model_metric_snapshots[-1]["dataset_name"] == "Tehran Lipid and Glucose Study"
    storage._model_metric_snapshots.clear()


# --- Database changes ---


MIGRATIONS = sorted((Path(__file__).parents[2] / "supabase" / "migrations").glob("*.sql"))
ALL_SQL = "\n".join(path.read_text(encoding="utf-8") for path in MIGRATIONS)


@pytest.mark.parametrize("table", ["ml_models", "prediction_requests", "prediction_results", "uploaded_files", "model_metric_snapshots"])
def test_the_database_accepts_every_model_name(table):
    checks = re.findall(rf"add constraint {table}_model_name_check\s+check \(model_name in \(([^)]*)\)\)", ALL_SQL)

    assert set(re.findall(r"'(\w+)'", checks[-1])) == set(get_args(ModelName))


def test_the_new_answers_have_columns_with_the_limits_the_api_uses():
    assert re.search(r"alter table public\.patient_cases\s+add column if not exists prevalent_chd smallint check \(prevalent_chd in \(0, 1\)\)", ALL_SQL)
    assert re.search(r"alter table public\.patient_measurements\s+add column if not exists hdl numeric check \(hdl between 10 and 200\)", ALL_SQL)


def test_the_default_changes_only_in_its_own_last_migration():
    """The first file is applied before the release. The version that is live then does not know the new model."""
    adds, switches = [path for path in MIGRATIONS if "tehran" in path.name]

    assert "is_default = true" not in adds.read_text() and "not is_default" not in adds.read_text()
    assert "set is_default = true where model_name = 'tehran_network'" in switches.read_text()
    assert switches == MIGRATIONS[-1]
