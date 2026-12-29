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
# What the form asks: the study's ten inputs (its one question on earlier disease is two), and diastolic pressure for the
# very-high-blood-pressure warning.
ASKED = {"sex", "age", "current_smoker", "bp_meds", "prevalent_stroke", "prevalent_chd", "diabetes", "tot_chol", "hdl", "sys_bp", "dia_bp", "glucose"}
NOT_ASKED = {"cigs_per_day", "prevalent_hyp", "bmi", "heart_rate"}
SHORT = {name: value for name, value in QUICK_FEATURES.items() if name in ASKED}
SHORT_READINGS = {name: value for name, value in TODAY_READINGS.items() if name in ASKED}


@pytest.fixture(autouse=True)
def tehran_by_default(monkeypatch, in_memory_backend):  # noqa: F811
    monkeypatch.setattr(clinical, "_memory_default_model", clinical.DEFAULT_MODEL_FALLBACK)
    sent = {"score": 0.04, "predict": [], "context": []}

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

    async def context(payload):
        sent["context"].append(payload)
        return {"available": True, "risk_score": sent["score"]}

    monkeypatch.setattr(ml_client, "predict", predict)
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
    request["input_features"] = {name: request["input_features"].get(name, QUICK_FEATURES[name]) for name in features.FRAMINGHAM_INPUTS}


# --- the model ---
def test_the_tehran_model_is_the_default_and_the_others_can_still_be_chosen():
    assert clinical.DEFAULT_MODEL_FALLBACK == "tehran_network"
    models = {model["model_name"]: model for model in clinical.list_models()}
    assert models["tehran_network"]["is_default"] and models["tehran_network"]["is_active"]
    assert models["tehran_network"]["model_version"] == TEHRAN_VERSION
    assert models["tehran_network"]["dataset_name"] == "Tehran Lipid and Glucose Study"
    assert models["logistic_regression"]["is_active"]
    assert models["logistic_regression"]["dataset_name"] == "Framingham Heart Study"
    assert clinical.CLINICAL_MODELS >= {"tehran_network", "logistic_regression", "random_forest", "xgboost", "neural_network"}


def test_a_new_assessment_runs_only_this_model_and_saves_only_what_was_used(tehran_by_default):
    case = _create_patient(prevalent_chd=0)["patient_case_id"]  # their record also has cigarettes and hypertension
    result = _assess(case, measurement={**TODAY_READINGS, "hdl": 42})

    [sent] = tehran_by_default["predict"]
    assert sent["model_name"] == "tehran_network"
    assert (sent["hdl"], sent["prevalent_chd"]) == (42, 0)
    assert set(sent) == {*ASKED, "model_name"}
    assert "model_agreement" not in result
    detail = _get(f"assessments/{result['result_id']}")["assessment"]
    assert set(detail["input_features"]) == set(detail["input_sources"]) == ASKED
    assert detail["outcome"] == "cvd_10y"
    assert detail["input_sources"]["hdl"]["source"] == "clinician"


# --- the form asks only for what the model in use needs ---
def test_an_assessment_does_not_need_what_the_model_does_not_read(tehran_by_default):
    case = _create_patient(cigs_per_day=None, prevalent_hyp=None)["patient_case_id"]
    asked = _get(f"patients/{case}/prefill")
    assert set(asked["fields"]) == ASKED
    assert set(asked["missing"]) == set(SHORT_READINGS)
    saved = _assess(case, measurement=SHORT_READINGS)
    assert saved["inputs"]["ready"] is True
    assert set(tehran_by_default["predict"][0]) == {*ASKED, "model_name"}
    quick = client.post("/api/clinician/assessments", json={"clinician_id": CLINICIAN, "features": SHORT})
    assert quick.status_code == 201, quick.text
    for result_id in (saved["result_id"], quick.json()["result_id"]):
        assert set(_get(f"assessments/{result_id}")["assessment"]["input_features"]) == ASKED
        assert _get(f"assessments/{result_id}/context")["context"]["available"] is True


def test_an_old_reading_the_model_does_not_read_is_not_reported_as_out_of_date():
    case = _create_patient()["patient_case_id"]
    client.post(f"/api/clinician/patients/{case}/measurements", params={"clinician_id": CLINICIAN},
                json={"bmi": 31, "heart_rate": 72, "tot_chol": 200, "measured_at": "2020-01-01T00:00:00Z"})
    assert _get(f"patients/{case}/prefill")["stale"] == ["tot_chol"]


def test_diastolic_pressure_is_still_asked_for_and_still_warns():
    values = {name: value for name, value in SHORT.items() if name != "dia_bp"}
    response = client.post("/api/clinician/assessments", json={"clinician_id": CLINICIAN, "features": values})
    assert response.status_code == 422 and "dia_bp" in response.text
    result = client.post("/api/clinician/assessments", json={"clinician_id": CLINICIAN, "features": {**SHORT, "dia_bp": 115}}).json()
    assert _codes(_get(f"assessments/{result['result_id']}")["assessment"]["safety"]) == ["very_high_blood_pressure"]


def test_the_quick_form_can_ask_which_inputs_to_show(monkeypatch):
    answer = _get("assessment-inputs")
    assert (answer["model_name"], set(answer["inputs"])) == ("tehran_network", ASKED)
    monkeypatch.setattr(clinical, "_memory_default_model", "logistic_regression")
    answer = _get("assessment-inputs")
    assert set(answer["inputs"]) == {*features.FEATURE_COLUMNS} - {"hdl"}


def test_a_fallback_model_asks_for_its_own_inputs_instead_of_guessing_them(tehran_by_default, monkeypatch):
    monkeypatch.setattr(clinical, "_memory_default_model", "logistic_regression")
    case = _create_patient(cigs_per_day=None, prevalent_hyp=None)["patient_case_id"]
    response = client.post(f"/api/clinician/patients/{case}/assessments", json={"clinician_id": CLINICIAN, "measurement": SHORT_READINGS})
    assert response.status_code == 422
    assert response.json()["detail"] == ["Missing required fields: cigs_per_day, prevalent_hyp, bmi, heart_rate"]
    assert set(_get(f"patients/{case}/prefill")["missing"]) >= NOT_ASKED
    assert tehran_by_default["predict"] == []
    # Earlier heart disease is still asked, because the rule for it holds whichever model is used.
    without_hdl = {name: value for name, value in QUICK_FEATURES.items() if name != "hdl"}
    assert client.post("/api/clinician/assessments", json={"clinician_id": CLINICIAN, "features": without_hdl}).status_code == 201
    without_chd = {name: value for name, value in QUICK_FEATURES.items() if name != "prevalent_chd"}
    assert client.post("/api/clinician/assessments", json={"clinician_id": CLINICIAN, "features": without_chd}).status_code == 422


def test_someone_who_stopped_smoking_has_no_cigarette_count_left_on_their_record():
    case = _create_patient(current_smoker=1, cigs_per_day=20)["patient_case_id"]
    _assess(case, measurement=SHORT_READINGS, history={"current_smoker": 0})
    patient = _get(f"patients/{case}")["patient"]
    assert (patient["current_smoker"], patient["cigs_per_day"]) == (0, 0)


@pytest.mark.parametrize("path", ["agreement", "explain"])
def test_the_model_comparison_is_gone(path):
    result_id = _quick().json()["result_id"]
    call = client.get if path == "agreement" else client.post
    assert call(f"/api/clinician/assessments/{result_id}/{path}", params={"clinician_id": CLINICIAN}).status_code == 404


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


def test_a_direct_prediction_needs_what_its_own_model_reads(tehran_by_default):
    PredictionRequest(**SHORT)
    for name in sorted(NOT_ASKED):
        with pytest.raises(ValidationError):
            PredictionRequest(**{key: value for key, value in QUICK_FEATURES.items() if key != name}, model_name="logistic_regression")
    response = client.post("/api/predictions", json={**QUICK_FEATURES, "model_name": "tehran_network"})
    assert response.status_code == 200, response.text
    assert set(tehran_by_default["predict"][0]) == {*ASKED, "model_name"}
    assert set(storage._requests[-1]["input_features"]) == ASKED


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


def test_a_batch_file_needs_only_what_its_model_reads(monkeypatch):
    from app.models import BatchPredictionResponse

    async def batch(content, file_name, file_type, model_name):
        row = {"status": "success", "risk_score": 0.04, "risk_level": "low", "predicted_class": 0, "model_version": TEHRAN_VERSION}
        return BatchPredictionResponse(model_name=model_name, summary={"total_rows": 1, "successful_rows": 1, "failed_rows": 0},
                                       results=[{"row_number": 1, **row}])

    monkeypatch.setattr(ml_client, "predict_batch_bytes", batch)

    def send(person, model_name):
        text = ",".join(person) + "\n" + ",".join(str(value) for value in person.values())
        choice = {"model_name": model_name, "patient_reference_mode": "auto_generate"}
        upload = client.post("/api/batch/uploads", data=choice, files={"file": ("people.csv", text, "text/csv")}).json()["upload_id"]
        [row] = client.post(f"/api/batch/uploads/{upload}/preview", json={"upload_id": upload, **choice}).json()["rows"]
        return upload, choice, row

    # A blank or odd value in a column the model does not read is ignored, like any other extra column.
    for person in (SHORT, {**SHORT, "bmi": "", "heart_rate": 9999}):
        upload, choice, row = send(person, "tehran_network")
        assert row["status"] == "valid", row["errors"]
        [done] = client.post(f"/api/batch/uploads/{upload}/confirm", json=choice).json()["results"]
        assert set(_get(f"assessments/{done['result_id']}")["assessment"]["input_features"]) == ASKED
    assert send(SHORT, "logistic_regression")[2]["errors"] == ["Missing required fields: cigs_per_day, prevalent_hyp, bmi, heart_rate"]


# --- assessments saved before the change ---
def test_an_older_assessment_is_put_in_context_with_its_own_model_and_inputs(tehran_by_default):
    result_id = _quick().json()["result_id"]
    _as_saved_before(result_id)

    assert _get(f"assessments/{result_id}/context")["context"]["available"] is True
    [sent] = tehran_by_default["context"]
    assert set(sent) == {*features.FRAMINGHAM_INPUTS, "model_name"}
    assert sent["model_name"] == "logistic_regression"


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
    adds, switches = [path for path in MIGRATIONS if "tehran_model" in path.name]

    assert "is_default = true" not in adds.read_text() and "not is_default" not in adds.read_text()
    assert "set is_default = true where model_name = 'tehran_network'" in switches.read_text()
    assert MIGRATIONS.index(switches) > MIGRATIONS.index(adds)
    later = MIGRATIONS[MIGRATIONS.index(switches) + 1:]
    assert not [path.name for path in later if "is_default" in path.read_text(encoding="utf-8")]
