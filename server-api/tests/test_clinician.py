from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi import Header
from fastapi.testclient import TestClient

from app.features import FEATURE_COLUMNS, validate_features
from app.main import app
from app.models import ModelMetricsResponse, PredictionResponse
from app.services import auth, clinical, ml_client, storage


client = TestClient(app)
CLINICIAN = str(uuid4())
OTHER_CLINICIAN = str(uuid4())


@pytest.fixture(autouse=True)
def in_memory_backend(monkeypatch):
    def signed_in(test_session: str = Header("clinician")):
        accounts = {"clinician": auth.Actor(CLINICIAN, "DOMAIN_EXPERT"),
                    "other": auth.Actor(OTHER_CLINICIAN, "DOMAIN_EXPERT"),
                    "admin": auth.Actor(CLINICIAN, "ADMIN"),
                    "patient": auth.Actor(CLINICIAN, "GENERAL_USER")}
        return accounts[test_session]

    monkeypatch.setitem(app.dependency_overrides, auth.verified_actor, signed_in)
    clinical._visit_receipts.clear()
    for name in ("DATABASE_URL", "DB_USER", "DB_PASSWORD", "DB_HOST", "DB_NAME", "user", "password", "host", "dbname"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(storage, "SUPABASE_URL", "")
    for store in (
        storage._requests,
        storage._results,
        storage._patient_cases,
        storage._feedback,
        storage._activity_logs,
        storage._xai_explanations,
        storage._profiles,
        clinical._measurements,
    ):
        store.clear()
    monkeypatch.setattr(clinical, "_memory_default_model", "logistic_regression")

    calls: list[dict] = []

    async def fake_predict(payload: dict) -> PredictionResponse:
        calls.append(payload)
        contributions = [{"feature": feature, "value": 0.01} for feature in FEATURE_COLUMNS]
        return PredictionResponse(
            model_name=payload["model_name"],
            risk_score=0.24,
            predicted_class=1,
            risk_level="high",
            explanation=["Current smoking raises CHD risk."],
            model_version=f"framingham-cvd10-{payload['model_name']}",
            xai={
                "shap": {"base_value": 0.15, "final_value": 0.24, "contributions": contributions},
                "lime": {"contributions": contributions},
                "summary": ["Summary."],
            },
        )

    async def fake_scores(features: dict) -> list[dict]:
        return [
            {"model_name": "logistic_regression", "risk_score": 0.24, "risk_level": "high"},
            {"model_name": "random_forest", "risk_score": 0.21, "risk_level": "high"},
            {"model_name": "xgboost", "risk_score": 0.09, "risk_level": "low"},
            {"model_name": "neural_network", "risk_score": 0.22, "risk_level": "high"},
        ]

    monkeypatch.setattr(ml_client, "predict", fake_predict)
    monkeypatch.setattr(ml_client, "predict_scores", fake_scores)
    return calls


def _create_patient(**overrides) -> dict:
    payload = {
        "clinician_id": CLINICIAN,
        "display_name": "Patient A",
        "date_of_birth": "1968-03-15",
        "sex": 1,
        "current_smoker": 1,
        "cigs_per_day": 20,
        "bp_meds": 0,
        "prevalent_stroke": 0,
        "prevalent_chd": 0,
        "prevalent_hyp": 1,
        "diabetes": 0,
        "history_source": "self_reported",
        **overrides,
    }
    response = client.post("/api/clinician/patients", json=payload)
    assert response.status_code == 201, response.text
    return response.json()["patient"]


TODAY_READINGS = {"sys_bp": 150, "dia_bp": 95, "heart_rate": 80, "height_cm": 175, "weight_kg": 88, "tot_chol": 260, "hdl": 45, "glucose": 90}


def _assess(patient_case_id: str, **overrides) -> dict:
    response = client.post(
        f"/api/clinician/patients/{patient_case_id}/assessments",
        json={"clinician_id": CLINICIAN, "measurement": TODAY_READINGS, **overrides},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_prefill_reports_missing_readings_and_derives_age():
    patient = _create_patient()

    response = client.get(f"/api/clinician/patients/{patient['patient_case_id']}/prefill", params={"clinician_id": CLINICIAN})

    body = response.json()
    assert response.status_code == 200
    assert body["ready"] is False
    assert set(body["missing"]) == {"sys_bp", "dia_bp", "bmi", "heart_rate", "tot_chol", "hdl", "glucose"}
    assert body["fields"]["age"]["value"] >= 58
    assert body["fields"]["current_smoker"]["source"] == "self_reported"


def test_assessment_uses_default_model_and_records_sources(in_memory_backend):
    patient = _create_patient()

    body = _assess(patient["patient_case_id"])

    sent = in_memory_backend[0]
    assert sent["model_name"] == "logistic_regression"
    assert set(sent) == {*FEATURE_COLUMNS, "model_name"}
    assert sent["bmi"] == 28.7
    assert body["inputs"]["ready"] is True
    assert body["inputs"]["fields"]["sys_bp"]["source"] == "clinician"
    assert body["model_agreement"]["agrees"] is False
    assert "disagree" in body["model_agreement"]["message"]
    stored = storage._requests[0]
    assert stored["feature_set"] == "framingham"
    assert stored["input_sources"]["current_smoker"]["source"] == "self_reported"
    assert stored["measurement_id"] is not None


def test_assessment_without_readings_returns_missing_fields():
    patient = _create_patient()

    response = client.post(
        f"/api/clinician/patients/{patient['patient_case_id']}/assessments",
        json={"clinician_id": CLINICIAN},
    )

    assert response.status_code == 422
    assert "Missing required fields" in response.json()["detail"][0]


def test_old_lab_results_are_flagged_stale():
    patient = _create_patient()
    two_years_ago = (datetime.now(UTC) - timedelta(days=730)).isoformat()
    client.post(
        f"/api/clinician/patients/{patient['patient_case_id']}/measurements",
        params={"clinician_id": CLINICIAN},
        json={"tot_chol": 210, "hdl": 45, "glucose": 88, "measured_at": two_years_ago, "source": "lab"},
    )
    client.post(
        f"/api/clinician/patients/{patient['patient_case_id']}/measurements",
        params={"clinician_id": CLINICIAN},
        json={"sys_bp": 128, "dia_bp": 82, "heart_rate": 70, "bmi": 24.5},
    )

    body = client.get(
        f"/api/clinician/patients/{patient['patient_case_id']}/prefill",
        params={"clinician_id": CLINICIAN},
    ).json()

    assert body["ready"] is True
    assert set(body["stale"]) == {"tot_chol", "hdl", "glucose"}


def test_review_flow_moves_assessment_through_worklist():
    patient = _create_patient()
    result_id = _assess(patient["patient_case_id"])["result_id"]

    worklist = client.get("/api/clinician/worklist", params={"clinician_id": CLINICIAN}).json()
    assert worklist["counts"] == {"needs_review": 1, "high_risk_unreviewed": 1, "drafts": 0}

    no_action = client.put(
        f"/api/clinician/assessments/{result_id}/review",
        json={"clinician_id": CLINICIAN, "sign_off": True},
    )
    assert no_action.status_code == 422

    draft = client.put(
        f"/api/clinician/assessments/{result_id}/review",
        json={"clinician_id": CLINICIAN, "clinician_risk_level": "moderate", "flagged_features": ["heart_rate"]},
    )
    assert draft.status_code == 200
    assert client.get("/api/clinician/worklist", params={"clinician_id": CLINICIAN}).json()["counts"]["drafts"] == 1

    signed = client.put(
        f"/api/clinician/assessments/{result_id}/review",
        json={"clinician_id": CLINICIAN, "clinical_action": "lifestyle", "flagged_features": ["heart_rate"], "sign_off": True},
    )
    assert signed.status_code == 200
    assert signed.json()["review"]["review_status"] == "signed_off"
    assert len(storage._feedback) == 1

    edit_after_sign_off = client.put(
        f"/api/clinician/assessments/{result_id}/review",
        json={"clinician_id": CLINICIAN, "clinical_action": "refer"},
    )
    assert edit_after_sign_off.status_code == 409

    final = client.get("/api/clinician/worklist", params={"clinician_id": CLINICIAN}).json()
    assert final["counts"]["needs_review"] == 0
    assert final["recently_signed_off"][0]["clinical_action"] == "lifestyle"


def test_review_rejects_unknown_flagged_feature():
    patient = _create_patient()
    result_id = _assess(patient["patient_case_id"])["result_id"]

    response = client.put(
        f"/api/clinician/assessments/{result_id}/review",
        json={"clinician_id": CLINICIAN, "flagged_features": ["thalach"]},
    )

    assert response.status_code == 422


def test_other_clinician_cannot_open_patient():
    patient = _create_patient()

    response = client.get(f"/api/clinician/patients/{patient['patient_case_id']}", params={"clinician_id": OTHER_CLINICIAN}, headers={"test-session": "other"})

    assert response.status_code == 404


def test_patient_page_returns_timeline():
    patient = _create_patient()
    _assess(patient["patient_case_id"], visit_label="Visit 1")
    _assess(patient["patient_case_id"], visit_label="Visit 2")

    body = client.get(f"/api/clinician/patients/{patient['patient_case_id']}", params={"clinician_id": CLINICIAN}).json()

    assert [row["visit_label"] for row in body["assessments"]] == ["Visit 2", "Visit 1"]
    assert len(body["measurements"]) == 2
    listing = client.get("/api/clinician/patients", params={"clinician_id": CLINICIAN, "q": "patient a"}).json()
    assert listing["items"][0]["latest_risk_level"] == "high"


def test_admin_default_model_is_used_for_new_assessments(in_memory_backend):
    response = client.put("/api/admin/models/default", headers={"test-session": "admin"}, json={"model_name": "xgboost"})
    assert response.status_code == 200
    models = client.get("/api/admin/models").json()
    assert models["default_model"] == "xgboost"

    patient = _create_patient()
    _assess(patient["patient_case_id"])

    assert in_memory_backend[-1]["model_name"] == "xgboost"


def test_duplicate_patient_reference_is_rejected():
    _create_patient(patient_reference_id="CASE-2026-0100")

    response = client.post(
        "/api/clinician/patients",
        json={"clinician_id": CLINICIAN, "patient_reference_id": "case-2026-0100"},
    )

    assert response.status_code == 409


def test_legacy_prediction_endpoint_accepts_framingham_payload(in_memory_backend):
    payload = {
        "model_name": "random_forest",
        "sex": 0,
        "age": 50,
        "current_smoker": 0,
        "cigs_per_day": 0,
        "bp_meds": 0,
        "prevalent_stroke": 0,
        "prevalent_chd": 0,
        "prevalent_hyp": 0,
        "diabetes": 0,
        "tot_chol": 200,
        "hdl": 50,
        "sys_bp": 120,
        "dia_bp": 80,
        "bmi": 23,
        "heart_rate": 70,
        "glucose": 80,
    }

    response = client.post("/api/predictions", json=payload)

    assert response.status_code == 200, response.text
    assert in_memory_backend[-1]["model_name"] == "random_forest"
    assert storage._requests[-1]["feature_set"] == "framingham"


def test_validate_features_catches_inconsistent_smoking():
    values = {feature: 0 for feature in FEATURE_COLUMNS} | {
        "age": 50, "tot_chol": 200, "hdl": 50, "sys_bp": 120, "dia_bp": 80, "bmi": 23, "heart_rate": 70, "glucose": 80,
        "cigs_per_day": 10,
    }

    assert validate_features(values) == ["cigs_per_day must be 0 when current_smoker is 0."]


def test_models_in_same_band_agree_even_with_wide_spread(monkeypatch):
    async def same_band_scores(features: dict) -> list[dict]:
        return [
            {"model_name": "logistic_regression", "risk_score": 0.43, "risk_level": "high"},
            {"model_name": "random_forest", "risk_score": 0.32, "risk_level": "high"},
            {"model_name": "xgboost", "risk_score": 0.42, "risk_level": "high"},
            {"model_name": "neural_network", "risk_score": 0.50, "risk_level": "high"},
        ]

    monkeypatch.setattr(ml_client, "predict_scores", same_band_scores)
    patient = _create_patient()

    agreement = _assess(patient["patient_case_id"])["model_agreement"]

    assert agreement["agrees"] is True
    assert agreement["spread"] == 0.18
    assert agreement["message"] is None


QUICK_FEATURES = {
    "sex": 1, "age": 58, "current_smoker": 1, "cigs_per_day": 15, "bp_meds": 0, "prevalent_stroke": 0, "prevalent_chd": 0,
    "prevalent_hyp": 1, "diabetes": 0, "tot_chol": 240, "hdl": 45, "sys_bp": 150, "dia_bp": 95, "bmi": 28, "heart_rate": 80, "glucose": 90,
}


def _quick_assess(clinician_id: str = CLINICIAN) -> dict:
    response = client.post("/api/clinician/assessments", json={"clinician_id": clinician_id, "features": QUICK_FEATURES})
    assert response.status_code == 201, response.text
    return response.json()


def _list(**params) -> list[dict]:
    response = client.get("/api/clinician/assessments", params={"clinician_id": CLINICIAN, **params})
    assert response.status_code == 200, response.text
    return response.json()["items"]


def test_quick_assessment_has_no_patient_and_is_private():
    body = _quick_assess()

    assert body["patient_case_id"] is None
    assert storage._patient_cases == []  # no placeholder patient is created
    assert [row["result_id"] for row in _list(unlinked=True)] == [body["result_id"]]
    other = client.get(f"/api/clinician/assessments/{body['result_id']}", params={"clinician_id": OTHER_CLINICIAN}, headers={"test-session": "other"})
    assert other.status_code == 404


def test_quick_assessment_requires_all_inputs():
    response = client.post(
        "/api/clinician/assessments",
        json={"clinician_id": CLINICIAN, "features": {**QUICK_FEATURES, "glucose": None}},
    )

    assert response.status_code == 422


def test_quick_assessment_can_be_linked_to_a_patient_once():
    body = _quick_assess()
    patient = _create_patient()

    linked = client.post(
        f"/api/clinician/assessments/{body['result_id']}/link",
        json={"clinician_id": CLINICIAN, "patient_case_id": patient["patient_case_id"]},
    )

    assert linked.status_code == 200, linked.text
    assert linked.json()["assessment"]["patient"]["patient_case_id"] == patient["patient_case_id"]
    assert _list(unlinked=True) == []
    again = client.post(
        f"/api/clinician/assessments/{body['result_id']}/link",
        json={"clinician_id": CLINICIAN, "patient_case_id": patient["patient_case_id"]},
    )
    assert again.status_code == 409


def test_explain_scores_saved_inputs_with_another_model(in_memory_backend):
    body = _quick_assess()

    response = client.post(
        f"/api/clinician/assessments/{body['result_id']}/explain",
        json={"clinician_id": CLINICIAN, "model_name": "xgboost"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["prediction"]["model_name"] == "xgboost"
    assert in_memory_backend[-1]["model_name"] == "xgboost"
    assert in_memory_backend[-1]["glucose"] == 90


def test_history_filters_by_review_status_and_patient():
    patient = _create_patient()
    signed = _assess(patient["patient_case_id"])["result_id"]
    _quick_assess()
    client.put(
        f"/api/clinician/assessments/{signed}/review",
        json={"clinician_id": CLINICIAN, "clinical_action": "lifestyle", "sign_off": True},
    )

    assert len(_list()) == 2
    assert [row["result_id"] for row in _list(status="signed_off")] == [signed]
    assert [row["result_id"] for row in _list(patient_case_id=patient["patient_case_id"])] == [signed]
    assert len(_list(status="unreviewed")) == 1


def test_overview_counts_rising_risk_and_follow_ups(monkeypatch):
    scores = iter([0.08, 0.24])

    async def rising_predict(payload: dict) -> PredictionResponse:
        risk = next(scores)
        contributions = [{"feature": feature, "value": 0.01} for feature in FEATURE_COLUMNS]
        return PredictionResponse(
            model_name=payload["model_name"], risk_score=risk, predicted_class=int(risk >= 0.2),
            risk_level="high" if risk >= 0.2 else "low", explanation=[],
            model_version="framingham-cvd10-test",
            xai={"shap": {"base_value": 0.15, "final_value": risk, "contributions": contributions}, "lime": {"contributions": contributions}, "summary": []},
        )

    monkeypatch.setattr(ml_client, "predict", rising_predict)
    patient = _create_patient()
    _assess(patient["patient_case_id"])
    latest = _assess(patient["patient_case_id"])["result_id"]
    follow_up = (datetime.now(UTC).date() + timedelta(days=3)).isoformat()
    client.put(
        f"/api/clinician/assessments/{latest}/review",
        json={"clinician_id": CLINICIAN, "follow_up_on": follow_up},
    )

    body = client.get("/api/clinician/overview", params={"clinician_id": CLINICIAN}).json()

    assert body["counts"]["assessments_this_month"] == 2
    assert body["counts"]["active_patients"] == 1
    assert body["counts"]["awaiting_sign_off"] == 2
    assert body["counts"]["high_risk_this_month"] == 1
    assert body["risk_mix"] == {"low": 0, "moderate": 0, "high": 1}
    assert [row["result_id"] for row in body["rising_risk"]] == [latest]
    assert body["rising_risk"][0]["change"] == 0.16
    assert body["follow_ups"][0]["days_until"] == 3
    assert body["follow_ups"][0]["overdue"] is False


# =========================
# CORRECTING RECORDS WITHOUT DELETING THEM
# =========================
def _mark_in_error(result_id: str, reason: str | None = "Wrong blood pressure entered") -> "httpx.Response":
    body = {"clinician_id": CLINICIAN}
    if reason is not None:
        body["reason"] = reason
    return client.post(f"/api/clinician/assessments/{result_id}/entered-in-error", json=body)


def test_entered_in_error_needs_a_reason():
    result_id = _assess(_create_patient()["patient_case_id"])["result_id"]

    assert _mark_in_error(result_id, reason=None).status_code == 422
    assert _mark_in_error(result_id, reason="  ").status_code == 422


def test_entered_in_error_keeps_the_record_but_drops_it_from_worklist_and_overview():
    patient = _create_patient()
    result_id = _assess(patient["patient_case_id"])["result_id"]

    marked = _mark_in_error(result_id)

    assert marked.status_code == 200, marked.text
    assessment = client.get(f"/api/clinician/assessments/{result_id}", params={"clinician_id": CLINICIAN}).json()["assessment"]
    assert assessment["entered_in_error_reason"] == "Wrong blood pressure entered"
    assert assessment["entered_in_error_at"]
    timeline = client.get(f"/api/clinician/patients/{patient['patient_case_id']}", params={"clinician_id": CLINICIAN}).json()["assessments"]
    assert [row["result_id"] for row in timeline] == [result_id]
    assert timeline[0]["entered_in_error_at"]
    assert client.get("/api/clinician/worklist", params={"clinician_id": CLINICIAN}).json()["counts"]["needs_review"] == 0
    overview = client.get("/api/clinician/overview", params={"clinician_id": CLINICIAN}).json()
    assert overview["counts"]["assessments_this_month"] == 0
    listing = client.get("/api/clinician/patients", params={"clinician_id": CLINICIAN}).json()["items"]
    assert listing[0]["latest_result_id"] is None
    assert any(log["action"] == "MARK_ASSESSMENT_ENTERED_IN_ERROR" for log in storage._activity_logs)


def test_entered_in_error_assessment_cannot_be_reviewed_or_marked_again():
    result_id = _assess(_create_patient()["patient_case_id"])["result_id"]
    _mark_in_error(result_id)

    review = client.put(
        f"/api/clinician/assessments/{result_id}/review",
        json={"clinician_id": CLINICIAN, "clinical_action": "lifestyle", "sign_off": True},
    )

    assert review.status_code == 409
    assert _mark_in_error(result_id).status_code == 409


def test_other_clinician_cannot_mark_assessment_in_error():
    result_id = _assess(_create_patient()["patient_case_id"])["result_id"]

    response = client.post(
        f"/api/clinician/assessments/{result_id}/entered-in-error",
        headers={"test-session": "other"},
        json={"clinician_id": OTHER_CLINICIAN, "reason": "Not mine"},
    )

    assert response.status_code == 404


def test_archive_hides_patient_until_restored():
    patient = _create_patient()
    patient_id = patient["patient_case_id"]
    _assess(patient_id)

    assert client.post(f"/api/clinician/patients/{patient_id}/archive", json={"clinician_id": CLINICIAN}).status_code == 422
    archived = client.post(
        f"/api/clinician/patients/{patient_id}/archive",
        json={"clinician_id": CLINICIAN, "reason": "Duplicate record"},
    )

    assert archived.status_code == 200, archived.text
    assert archived.json()["patient"]["case_status"] == "archived"
    assert archived.json()["patient"]["archive_reason"] == "Duplicate record"
    assert client.get("/api/clinician/patients", params={"clinician_id": CLINICIAN}).json()["items"] == []
    archived_list = client.get("/api/clinician/patients", params={"clinician_id": CLINICIAN, "archived": True}).json()["items"]
    assert [row["patient_case_id"] for row in archived_list] == [patient_id]
    assert client.get("/api/clinician/worklist", params={"clinician_id": CLINICIAN}).json()["counts"]["needs_review"] == 0

    restored = client.post(f"/api/clinician/patients/{patient_id}/restore", json={"clinician_id": CLINICIAN})

    assert restored.status_code == 200
    assert restored.json()["patient"]["case_status"] == "active"
    assert len(client.get("/api/clinician/patients", params={"clinician_id": CLINICIAN}).json()["items"]) == 1
    actions = [log["action"] for log in storage._activity_logs]
    assert "ARCHIVE_PATIENT" in actions and "RESTORE_PATIENT" in actions


def test_profile_update_cannot_archive_without_a_reason():
    patient = _create_patient()

    client.patch(
        f"/api/clinician/patients/{patient['patient_case_id']}",
        json={"clinician_id": CLINICIAN, "case_status": "archived"},
    )

    assert len(client.get("/api/clinician/patients", params={"clinician_id": CLINICIAN}).json()["items"]) == 1


def test_prediction_results_cannot_be_deleted():
    result_id = _assess(_create_patient()["patient_case_id"])["result_id"]

    response = client.delete(f"/api/predictions/{result_id}")

    assert response.status_code in (404, 405)
    assert client.get(f"/api/clinician/assessments/{result_id}", params={"clinician_id": CLINICIAN}).status_code == 200


def test_archived_patient_cannot_be_assessed():
    patient_id = _create_patient()["patient_case_id"]
    client.post(f"/api/clinician/patients/{patient_id}/archive", json={"clinician_id": CLINICIAN, "reason": "Transferred"})

    response = client.post(
        f"/api/clinician/patients/{patient_id}/assessments",
        json={"clinician_id": CLINICIAN, "measurement": TODAY_READINGS},
    )

    assert response.status_code == 409


def test_readings_from_an_assessment_in_error_are_not_reused_by_prefill():
    patient_id = _create_patient()["patient_case_id"]
    result_id = _assess(patient_id)["result_id"]

    _mark_in_error(result_id)

    prefill = client.get(f"/api/clinician/patients/{patient_id}/prefill", params={"clinician_id": CLINICIAN}).json()
    assert prefill["fields"]["sys_bp"]["value"] is None
    assert "sys_bp" in prefill["missing"]
    readings = client.get(f"/api/clinician/patients/{patient_id}", params={"clinician_id": CLINICIAN}).json()["measurements"]
    assert len(readings) == 1
    assert readings[0]["entered_in_error_at"]


# FasterRisk is kept only as a benchmark in the report: clinicians no longer get score-card results.
def _rejects_model_name(response) -> bool:
    return response.status_code == 422 and any(error["loc"][-1] == "model_name" for error in response.json()["detail"])


def test_assessment_cannot_use_the_retired_score_card():
    patient = _create_patient()

    response = client.post(
        f"/api/clinician/patients/{patient['patient_case_id']}/assessments",
        json={"clinician_id": CLINICIAN, "measurement": TODAY_READINGS, "model_name": "fasterrisk"},
    )

    assert _rejects_model_name(response), response.text


def test_saved_assessment_cannot_be_explained_with_the_score_card():
    body = _quick_assess()

    response = client.post(
        f"/api/clinician/assessments/{body['result_id']}/explain",
        json={"clinician_id": CLINICIAN, "model_name": "fasterrisk"},
    )

    assert _rejects_model_name(response), response.text


def test_prediction_api_rejects_the_score_card():
    response = client.post("/api/predictions", json={**QUICK_FEATURES, "model_name": "fasterrisk"})

    assert _rejects_model_name(response), response.text


def test_admin_cannot_make_the_score_card_the_default_model():
    response = client.put("/api/admin/models/default", headers={"test-session": "admin"}, json={"model_name": "fasterrisk"})

    assert _rejects_model_name(response), response.text
    assert clinical.default_model_name() == "logistic_regression"


def test_score_card_is_not_offered_as_an_active_model():
    items = client.get("/api/admin/models").json()["items"]

    active = [item["model_name"] for item in items if item["is_active"]]
    assert "fasterrisk" not in active
    assert "logistic_regression" in active


def test_model_agreement_leaves_out_the_score_card(monkeypatch):
    async def scores_with_card(features: dict) -> list[dict]:
        return [
            {"model_name": "logistic_regression", "risk_score": 0.24, "risk_level": "high"},
            {"model_name": "fasterrisk", "risk_score": 0.05, "risk_level": "low"},
        ]

    monkeypatch.setattr(ml_client, "predict_scores", scores_with_card)
    patient = _create_patient()

    agreement = _assess(patient["patient_case_id"])["model_agreement"]

    assert [score["model_name"] for score in agreement["scores"]] == ["logistic_regression"]
    assert agreement["agrees"] is True


def test_score_card_endpoint_is_gone():
    assert client.get("/api/models/fasterrisk/score-card").status_code == 404


def test_old_score_card_assessments_still_open():
    body = _quick_assess()
    for row in storage._results:
        if row["result_id"] == body["result_id"]:
            row["model_name"] = "fasterrisk"

    response = client.get(f"/api/clinician/assessments/{body['result_id']}", params={"clinician_id": CLINICIAN})

    assert response.status_code == 200, response.text
    assert response.json()["assessment"]["model_name"] == "fasterrisk"
    assert [row["result_id"] for row in _list(unlinked=True)] == [body["result_id"]]


def test_model_metrics_cover_only_the_models_the_app_runs(monkeypatch):
    asked: list[str] = []

    async def fake_metrics(model_name: str) -> ModelMetricsResponse:
        if model_name == "fasterrisk":
            raise httpx.HTTPStatusError("score card metrics fail", request=httpx.Request("GET", "http://ml"), response=httpx.Response(500))
        asked.append(model_name)
        return ModelMetricsResponse(
            model_name=model_name, accuracy=0.8, precision=0.2, sensitivity_recall=0.4, specificity=0.9, f1_score=0.3, auc_roc=0.75,
            confusion_matrix={"true_negative": 600, "false_positive": 80, "false_negative": 40, "true_positive": 26},
        )

    monkeypatch.setattr(ml_client, "get_model_metrics", fake_metrics)

    response = client.get("/api/models/metrics")

    assert response.status_code == 200, response.text
    assert sorted(metric["model_name"] for metric in response.json()["metrics"]) == sorted(clinical.CLINICAL_MODELS)
    assert "fasterrisk" not in asked


def test_clinical_routes_require_session_and_clinician_role(monkeypatch):
    denied = client.get("/api/clinician/overview", headers={"test-session": "patient"})
    assert denied.status_code == 403
    mismatched = client.get("/api/clinician/patients", params={"clinician_id": OTHER_CLINICIAN})
    assert mismatched.status_code == 403
    mismatched = client.post("/api/clinician/patients", json={"clinician_id": OTHER_CLINICIAN})
    assert mismatched.status_code == 403
    monkeypatch.delitem(app.dependency_overrides, auth.verified_actor)
    assert client.get("/api/clinician/overview").status_code == 401


def test_verified_user_role_comes_from_auth_service(monkeypatch):
    monkeypatch.delitem(app.dependency_overrides, auth.verified_actor)
    monkeypatch.setenv("SUPABASE_URL", "https://auth.example.invalid")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "local-test-key")

    async def verified_user(self, url, headers):
        assert url == "https://auth.example.invalid/auth/v1/user"
        assert headers == {"apikey": "local-test-key", "Authorization": "Bearer test-session"}
        return httpx.Response(200, json={"id": CLINICIAN, "app_metadata": {},
                                        "user_metadata": {"role": "DOMAIN_EXPERT"}},
                              request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", verified_user)
    assert client.get("/api/clinician/overview", headers={"Authorization": "Bearer test-session"}).status_code == 403


def test_failed_visit_leaves_previous_history_and_readings(monkeypatch):
    patient = _create_patient()
    path = f"/api/clinician/patients/{patient['patient_case_id']}/assessments"
    visit = {"clinician_id": CLINICIAN, "history": {"diabetes": 1}, "measurement": {"heart_rate": 77}}
    assert client.post(path, json=visit).status_code == 422

    async def offline(_):
        raise httpx.ConnectError("ML unavailable")

    monkeypatch.setattr(ml_client, "predict", offline)
    visit["measurement"] = TODAY_READINGS
    assert client.post(path, json=visit).status_code == 502
    assert clinical.get_patient(patient["patient_case_id"])["diabetes"] == 0
    assert clinical.list_measurements(patient["patient_case_id"]) == []
    assert storage._results == []


def test_retry_returns_original_visit_and_rejects_changed_submission(in_memory_backend):
    patient = _create_patient()
    path = f"/api/clinician/patients/{patient['patient_case_id']}/assessments"
    visit = {"clinician_id": CLINICIAN, "submission_id": str(uuid4()), "measurement": TODAY_READINGS}
    first = client.post(path, json=visit)
    second = client.post(path, json=visit)
    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    assert len(in_memory_backend) == len(clinical._measurements) == len(storage._results) == 1
    assert client.post(path, json={**visit, "visit_label": "Different visit"}).status_code == 409


def test_legacy_outcome_stays_readable_and_out_of_comparisons():
    patient = _create_patient()
    first = _assess(patient["patient_case_id"])
    storage._results[0].update(outcome="unknown", model_version="framingham-chd10-logistic_regression", risk_score=0.02)
    _assess(patient["patient_case_id"])
    detail = clinical.get_assessment(first["result_id"], CLINICIAN)
    assert detail["outcome"] == "unknown"
    assert clinical.overview(CLINICIAN)["rising_risk"] == []
    assert [r["outcome"] for r in clinical.patient_timeline(patient["patient_case_id"])] == ["cvd_10y", "unknown"]
    assert client.get(f"/api/clinician/assessments/{first['result_id']}/agreement",
                      params={"clinician_id": CLINICIAN}).json()["agreement"]["available"] is False


# --- What puts an estimate in context: typical person, model range, similar estimates ---
CONTEXT = {
    "available": True, "reason": None, "model_name": "logistic_regression", "risk_score": 0.24,
    "peers": {"count": 258, "typical_risk": 0.2, "effects": [{"factor": "blood_pressure", "value": 0.04}]},
    "model_range": {"low": 0.2, "high": 0.29, "refits": 300},
    "track_record": {"low": 0.2, "high": 0.28, "people": 150, "events": 33},
}


@pytest.fixture
def ml_context(monkeypatch):
    calls: list[dict] = []
    reply = dict(CONTEXT)

    async def fake_context(payload: dict) -> dict:
        calls.append(payload)
        if "error" in reply:
            raise reply["error"]
        return reply

    monkeypatch.setattr(ml_client, "predict_context", fake_context)
    return calls, reply


def _context(result_id: str, session: str = "clinician"):
    return client.get(f"/api/clinician/assessments/{result_id}/context",
                      params={"clinician_id": OTHER_CLINICIAN if session == "other" else CLINICIAN},
                      headers={"test-session": session})


def test_context_is_worked_out_from_the_saved_inputs_and_model(ml_context):
    calls, _ = ml_context
    result = _assess(_create_patient()["patient_case_id"])

    response = _context(result["result_id"])

    assert response.status_code == 200
    assert response.json()["context"] == CONTEXT
    assert calls[0]["model_name"] == "logistic_regression"
    assert calls[0]["sys_bp"] == TODAY_READINGS["sys_bp"]
    assert set(calls[0]) == {*FEATURE_COLUMNS, "model_name"}


def test_context_is_left_out_when_the_model_has_changed_since_the_assessment(ml_context):
    _, reply = ml_context
    result = _assess(_create_patient()["patient_case_id"])
    reply["risk_score"] = 0.26

    context = _context(result["result_id"]).json()["context"]

    assert context == {"available": False, "reason": "model_changed", "peers": None, "model_range": None, "track_record": None}


def test_context_passes_on_why_the_model_service_left_it_out(ml_context):
    _, reply = ml_context
    result = _assess(_create_patient()["patient_case_id"])
    reply.update(available=False, reason="age_outside_study", peers=None, model_range=None, track_record=None)

    assert _context(result["result_id"]).json()["context"]["reason"] == "age_outside_study"


def test_context_does_not_break_the_page_when_the_model_service_is_down(ml_context):
    _, reply = ml_context
    result = _assess(_create_patient()["patient_case_id"])
    reply["error"] = httpx.ConnectError("down")

    response = _context(result["result_id"])

    assert response.status_code == 200
    assert response.json()["context"]["available"] is False
    assert response.json()["context"]["reason"] == "unavailable"


def test_no_context_when_the_score_does_not_apply_or_the_model_is_retired(ml_context):
    calls, _ = ml_context
    stroke = _assess(_create_patient(prevalent_stroke=1)["patient_case_id"])
    assert _context(stroke["result_id"]).json()["context"]["reason"] == "not_applicable"

    result = _assess(_create_patient()["patient_case_id"])
    storage._results[-1]["model_name"] = "fasterrisk"
    storage._requests[-1]["model_name"] = "fasterrisk"
    assert _context(result["result_id"]).json()["context"]["reason"] == "not_applicable"

    storage._results[-1].update(model_name="logistic_regression", outcome="unknown")
    assert _context(result["result_id"]).json()["context"]["reason"] == "not_applicable"
    assert calls == []


def test_context_of_a_quick_assessment_is_private_to_its_clinician(ml_context):
    features = {**dict.fromkeys(FEATURE_COLUMNS, 0), "age": 50, "tot_chol": 200, "hdl": 50, "sys_bp": 120, "dia_bp": 80,
                "bmi": 24, "heart_rate": 70, "glucose": 90}
    created = client.post("/api/clinician/assessments", json={"clinician_id": CLINICIAN, "features": features}).json()
    assert _context(created["result_id"]).status_code == 200
    assert _context(created["result_id"], "other").status_code == 404
    assert _context(created["result_id"], "patient").status_code == 403
