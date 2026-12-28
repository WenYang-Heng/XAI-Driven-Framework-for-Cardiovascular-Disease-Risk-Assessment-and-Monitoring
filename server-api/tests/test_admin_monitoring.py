"""The admin's monitoring pages: every number comes from saved records or server-ml, never from samples.

Runs in memory; with CARDIOXAI_TEST_DATABASE_URL set to CI's disposable Postgres, the same tests also run there.
"""
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi import Header
from fastapi.testclient import TestClient

from app.features import FEATURE_COLUMNS
from app.main import app
from app.models import ModelMetricsListResponse, PredictionResponse
from app.services import ai_events, auth, clinical, database, ml_client, monitoring, storage
from app.services.openai_models import AICall
from tests.test_score_card import predict as score_card_prediction, request as check_in


client = TestClient(app)
CLINICIAN, PATIENT, ADMIN = (str(uuid4()) for _ in range(3))
ACCOUNTS = {
    "clinician": auth.Actor(CLINICIAN, "DOMAIN_EXPERT"),
    "patient": auth.Actor(PATIENT, "GENERAL_USER"),
    "admin": auth.Actor(ADMIN, "ADMIN"),
}
FEATURES = {
    "sex": 0, "age": 61, "current_smoker": 1, "cigs_per_day": 10, "bp_meds": 0, "prevalent_stroke": 0, "prevalent_chd": 0,
    "prevalent_hyp": 1, "diabetes": 0, "tot_chol": 240, "hdl": 45, "sys_bp": 150, "dia_bp": 92, "bmi": 27.5,
    "heart_rate": 75, "glucose": 85,
}
MODELS = ("xgboost", "random_forest", "neural_network", "logistic_regression", "tehran_network")


@pytest.fixture(autouse=True, params=[
    "memory",
    pytest.param("postgres", marks=pytest.mark.skipif(
        not os.getenv("CARDIOXAI_TEST_DATABASE_URL"), reason="requires disposable Postgres",
    )),
])
def backend(request, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, auth.verified_actor, lambda test_session=Header("admin"): ACCOUNTS[test_session])
    for name in ("_requests", "_results", "_activity_logs", "_profiles", "_assessments", "_assessment_inputs",
                 "_model_metric_snapshots", "_patient_cases", "_feedback", "_xai_explanations", "_uploads", "_batch_rows"):
        monkeypatch.setattr(storage, name, [])
    monkeypatch.setattr(clinical, "_memory_default_model", clinical.DEFAULT_MODEL_FALLBACK)
    if request.param == "postgres":
        url = os.environ["CARDIOXAI_TEST_DATABASE_URL"]
        assert "127.0.0.1" in url and url.endswith("/cardioxai_ci")
        monkeypatch.setenv("DATABASE_URL", url)
        monkeypatch.setattr(storage, "database_enabled", database.database_enabled)
        storage._query_database("truncate public.user_profiles, public.activity_logs, public.prediction_requests,"
                                " public.model_metric_snapshots, public.assessments, public.ai_events cascade; select 1")
        for user_id in (CLINICIAN, PATIENT, ADMIN):
            storage._query_database("insert into auth.users (id) values (%(id)s) on conflict do nothing; select 1", {"id": user_id})
    else:
        for name in ("DATABASE_URL", "DB_USER", "DB_PASSWORD", "DB_HOST", "DB_NAME"):
            monkeypatch.delenv(name, raising=False)
    return request.param


def metrics(model_name: str, auc: float = 0.74, predicted: float = 0.0958) -> dict:
    return {
        "model_name": model_name, "accuracy": 0.84, "precision": 0.24, "sensitivity_recall": 0.36,
        "specificity": 0.89, "f1_score": 0.29, "auc_roc": auc, "brier_score": 0.0787, "decision_threshold": 0.2,
        "calibration_metrics": {"mean_predicted_risk": predicted, "observed_rate": 0.0898},
        "moderate_cutoff": {"decision_threshold": 0.1, "sensitivity_recall": 0.66, "specificity": 0.72},
        "confusion_matrix": {"true_negative": 603, "false_positive": 76, "false_negative": 43, "true_positive": 24},
    }


def offline(*args, **kwargs):
    raise httpx.ConnectError("connection refused")


@pytest.fixture
def ml(monkeypatch):
    """server-ml is up. `state` holds what it returns and what it was sent."""
    state = {"metrics": [metrics(name) for name in MODELS], "drift_records": None}

    async def all_metrics():
        return ModelMetricsListResponse(metrics=state["metrics"])

    async def reference():
        return {"name": "Framingham General CVD (BMI model)", "citation": "Circulation 2008", "test_auc": 0.7389}

    async def fairness(model_name):
        return {"model_name": model_name, "attributes": []}

    async def drift(records, model_name):
        state["drift_records"] = records
        return {"current_size": len(records), "ready": False, "features": [], "trend": []}

    async def predict(payload):
        level = "high" if payload["age"] >= 60 else "low"
        return PredictionResponse(
            model_name=payload["model_name"], risk_score=0.24 if level == "high" else 0.03,
            predicted_class=int(level == "high"), risk_level=level, explanation=[],
            model_version=f"framingham-cvd10-{payload['model_name']}",
            xai={"shap": {"base_value": 0.1, "final_value": 0.24, "contributions": []},
                 "lime": {"contributions": []}, "summary": []},
        )

    async def scores(_):
        return []

    async def card(request):
        return score_card_prediction(request)

    for name, stub in {"get_all_model_metrics": all_metrics, "get_reference_score": reference, "get_fairness": fairness,
                       "compute_drift": drift, "predict": predict, "predict_scores": scores,
                       "predict_score_card_patient_risk": card}.items():
        monkeypatch.setattr(ml_client, name, stub)
    return state


def take_offline(monkeypatch):
    for name in ("get_all_model_metrics", "get_reference_score", "get_fairness", "compute_drift", "predict", "predict_batch_bytes",
                 "predict_score_card_patient_risk"):
        monkeypatch.setattr(ml_client, name, offline)


def assess(**changes) -> httpx.Response:
    return client.post("/api/clinician/assessments", headers={"test-session": "clinician"},
                       json={"clinician_id": CLINICIAN, "features": {**FEATURES, **changes}})


def patient_check_in() -> httpx.Response:
    return client.post("/api/patient-assessments", headers={"test-session": "patient"},
                       json=check_in(user_id=PATIENT).model_dump(mode="json"))


def direct_prediction() -> httpx.Response:
    return client.post("/api/predictions", headers={"test-session": "clinician"},
                       json={"user_id": CLINICIAN, "model_name": "xgboost", **FEATURES})


def batch_upload() -> httpx.Response:
    row = ",".join(FEATURES) + "\n" + ",".join(str(value) for value in FEATURES.values())
    upload = client.post("/api/batch/uploads", headers={"test-session": "clinician"},
                         data={"user_id": CLINICIAN, "model_name": "xgboost"}, files={"file": ("demo.csv", row, "text/csv")})
    assert upload.status_code == 200, upload.text
    return client.post(f"/api/batch/uploads/{upload.json()['upload_id']}/confirm", headers={"test-session": "clinician"},
                       json={"user_id": CLINICIAN, "model_name": "xgboost", "patient_reference_mode": "auto_generate"})


def backdate(backend: str, days: int) -> None:
    """Move everything saved so far into the past."""
    moved = datetime.now(UTC) - timedelta(days=days)
    if backend == "postgres":
        for table in ("prediction_requests", "prediction_results", "activity_logs", "model_metric_snapshots"):
            storage._query_database(f"update public.{table} set created_at = %(moved)s; select 1", {"moved": moved})
        return
    for rows in (storage._requests, storage._results, storage._activity_logs, storage._model_metric_snapshots):
        for row in rows:
            row["created_at"] = moved.isoformat()


def admin_get(path: str) -> dict:
    response = client.get(f"/api/admin/{path}")
    assert response.status_code == 200, response.text
    return response.json()


def logged_actions(query: str = "") -> list[str]:
    return [item["action"] for item in admin_get(f"activity-logs?page_size=100{query}")["items"]]


# --- Access ---


@pytest.mark.parametrize("role", ["clinician", "patient"])
@pytest.mark.parametrize("path", ["overview", "performance", "fairness", "drift", "activity-logs", "ai-assistant"])
def test_only_admins_see_monitoring(ml, role, path):
    assert client.get(f"/api/admin/{path}", headers={"test-session": role}).status_code == 403


def test_only_admins_can_make_a_report(ml):
    assert client.post("/api/admin/reports", json={"days": 30}, headers={"test-session": "clinician"}).status_code == 403


# --- Assessment activity (FR-04-01) ---


def test_an_empty_system_shows_zeros_not_samples():
    body = admin_get("overview?days=7")

    assert body["clinician"] == {"total": 0, "low": 0, "moderate": 0, "high": 0}
    assert body["patient"] == {"total": 0, "low": 0, "moderate": 0, "high": 0}
    assert body["active_users"] == body["failed_runs"] == 0
    assert len(body["daily"]) == 7


def test_clinician_and_patient_assessments_are_counted_apart(ml):
    assert assess().status_code == assess(age=40).status_code == 201
    assert patient_check_in().status_code == 200

    body = admin_get("overview?days=7")

    assert (body["clinician"]["total"], body["clinician"]["low"], body["clinician"]["high"]) == (2, 1, 1)
    assert body["patient"]["total"] == 1
    assert body["active_users"] == 2
    assert (body["daily"][-1]["clinician"], body["daily"][-1]["patient"]) == (2, 1)


def test_assessments_outside_the_period_or_entered_in_error_are_left_out(ml, backend):
    assess()
    backdate(backend, 40)
    mistake = assess().json()["result_id"]
    assert client.post(f"/api/clinician/assessments/{mistake}/entered-in-error", headers={"test-session": "clinician"},
                       json={"clinician_id": CLINICIAN, "reason": "Wrong patient"}).status_code == 200

    assert admin_get("overview?days=30")["clinician"]["total"] == 0
    assert admin_get("overview?days=90")["clinician"]["total"] == 1


# --- Model performance (FR-04-02) ---


def test_each_model_is_checked_against_every_target(ml):
    ml["metrics"] = [metrics("logistic_regression"), metrics("neural_network", 0.645, predicted=0.16), metrics("xgboost", 0.70, predicted=0.1098)]

    body = admin_get("performance")

    below = {model["model_name"]: model["below_target"] for model in body["models"]}
    assert below == {"logistic_regression": [], "neural_network": ["auc_roc", "calibration_gap"], "xgboost": []}
    assert body["targets"] == {"auc_roc": 0.70, "calibration_gap": 0.02}
    assert body["models"][0]["moderate_cutoff"]["sensitivity_recall"] == 0.66
    assert body["default_model"] == "tehran_network"
    assert body["source"] == "live"
    assert body["reference"]["test_auc"] == 0.7389


def test_history_holds_changes_only(ml, backend):
    admin_get("performance")
    admin_get("performance")
    backdate(backend, 3)
    assert len(admin_get("performance")["history"]) == len(MODELS)

    ml["metrics"][0] = metrics("xgboost", 0.80)
    history = admin_get("performance")["history"]

    assert [row["auc_roc"] for row in history if row["model_name"] == "xgboost"] == [0.80, 0.74]  # newest first
    assert len(history) == len(MODELS) + 1


def test_last_saved_metrics_are_labelled_when_the_model_service_is_down(ml, monkeypatch):
    admin_get("performance")
    take_offline(monkeypatch)

    body = admin_get("performance")

    assert body["source"] == "saved"
    assert body["measured_at"]
    assert {model["model_name"] for model in body["models"]} == set(MODELS)
    assert body["models"][0]["confusion_matrix"]["true_positive"] == 24
    assert body["models"][0]["calibration_metrics"]["mean_predicted_risk"] == 0.0958


def test_calibration_that_was_never_saved_is_not_judged(ml, monkeypatch):
    for row in ml["metrics"]:
        row["calibration_metrics"] = None
    admin_get("performance")
    take_offline(monkeypatch)

    model = admin_get("performance")["models"][0]

    assert model["calibration_metrics"] is None
    assert model["below_target"] == []


def test_performance_is_unavailable_without_live_or_saved_metrics(ml, monkeypatch):
    take_offline(monkeypatch)
    response = client.get("/api/admin/performance")

    assert response.status_code == 503
    assert "sample" not in response.text.lower()


# --- Fairness (FR-04-03) ---


def test_fairness_defaults_to_the_model_clinicians_use(ml):
    assert admin_get("fairness")["model_name"] == "tehran_network"
    assert admin_get("fairness?model_name=xgboost")["model_name"] == "xgboost"


def test_fairness_and_drift_say_so_when_the_model_service_is_down(monkeypatch):
    take_offline(monkeypatch)

    assert client.get("/api/admin/fairness").status_code == 503
    assert client.get("/api/admin/drift").status_code == 503


# --- Drift (FR-04-04) ---


def test_drift_sends_clinician_inputs_without_identifiers(ml):
    assess(sys_bp=163)
    patient_check_in()  # patients answer different questions, scored by a different model

    admin_get("drift?days=30")

    (record,) = ml["drift_records"]
    assert set(record) == {"day", *FEATURE_COLUMNS}
    assert record["sys_bp"] == 163


def test_drift_leaves_out_old_records(ml, backend):
    assess()
    backdate(backend, 40)
    admin_get("drift?days=30")

    assert ml["drift_records"] == []


# --- Activity log (FR-04-05) ---


def test_sign_in_and_out_are_recorded_for_the_signed_in_user():
    assert client.post("/api/activity/login", headers={"test-session": "clinician"}).status_code == 200
    assert client.post("/api/activity/logout", headers={"test-session": "clinician"}).status_code == 200

    items = admin_get("activity-logs?category=sign_in")["items"]
    assert [item["action"] for item in items] == ["USER_LOGOUT", "USER_LOGIN"]
    assert {item["actor"] for item in items} == {CLINICIAN}
    assert all(item["timestamp"] for item in items)


def test_only_sign_in_events_can_be_posted():
    assert client.post("/api/activity/delete-everything", headers={"test-session": "clinician"}).status_code == 422


@pytest.mark.parametrize("run", [assess, direct_prediction, batch_upload, patient_check_in])
def test_a_failed_run_is_logged_without_health_data(ml, monkeypatch, run):
    take_offline(monkeypatch)
    assert run().status_code in (502, 503)

    (item,) = admin_get("activity-logs?status=failed")["items"]
    assert item["action"] == "PREDICTION_FAILED"
    assert item["category"] == "assessment"
    assert item["details"] == {"reason": "The model service could not be reached"}
    assert admin_get("overview?days=7")["failed_runs"] == 1


def test_log_filters_by_type_and_period(ml, backend):
    client.post("/api/activity/login", headers={"test-session": "clinician"})
    backdate(backend, 20)
    assess()

    assert "USER_LOGIN" not in logged_actions("&category=assessment")
    assert "CREATE_PREDICTION_REQUEST" in logged_actions("&category=assessment")
    assert "USER_LOGIN" not in logged_actions("&days=7")
    assert "USER_LOGIN" in logged_actions("&days=30")


def test_entered_in_error_is_a_correction_not_a_failure(ml):
    result_id = assess().json()["result_id"]
    client.post(f"/api/clinician/assessments/{result_id}/entered-in-error", headers={"test-session": "clinician"},
                json={"clinician_id": CLINICIAN, "reason": "Wrong patient"})

    assert "MARK_ASSESSMENT_ENTERED_IN_ERROR" in logged_actions("&status=success")
    assert logged_actions("&status=failed") == []


def test_log_can_be_searched_by_name(backend):
    client.post("/api/profile", headers={"test-session": "clinician"},
                json={"user_id": CLINICIAN, "email": "demo@example.invalid", "full_name": "Demo Clinician", "role": "DOMAIN_EXPERT"})
    client.post("/api/activity/login", headers={"test-session": "clinician"})
    client.post("/api/activity/login", headers={"test-session": "patient"})

    items = admin_get("activity-logs?search=demo clin&category=sign_in")["items"]
    assert [(item["actor_name"], item["actor_role"]) for item in items] == [("Demo Clinician", "DOMAIN_EXPERT")]


# --- Report (FR-04-06) ---


def test_report_combines_every_section_and_is_logged(ml):
    assess()
    response = client.post("/api/admin/reports", json={"days": 30})

    body = response.json()
    assert response.status_code == 200, response.text
    assert body["days"] == 30 and body["generated_at"]
    assert body["overview"]["clinician"]["total"] == 1
    assert body["performance"]["default_model"] == body["fairness"]["model_name"] == "tehran_network"
    assert body["drift"]["current_size"] == 1
    assert body["unavailable"] == []
    assert logged_actions("&category=admin") == ["GENERATE_MONITORING_REPORT"]


def test_report_names_the_sections_it_could_not_include(monkeypatch):
    take_offline(monkeypatch)
    body = client.post("/api/admin/reports", json={"days": 30}).json()

    assert body["unavailable"] == ["performance", "fairness", "drift"]
    assert body["performance"] is body["fairness"] is body["drift"] is None
    assert body["overview"]["clinician"]["total"] == 0


# --- AI assistant ---


def ai_event(outcome, feature="chatbot", reason=None, ago=timedelta(0), seconds=None, tokens=(0, 0), count=1):
    """Saves events as the app does, then moves them back in time."""
    answered = seconds is not None or any(tokens)
    for _ in range(count):
        call = AICall({"input_tokens": tokens[0], "output_tokens": tokens[1]}, int((seconds or 0) * 1000)) if answered else None
        event = {}
        original, ai_events._save = ai_events._save, event.update
        try:
            ai_events._recorded.clear()
            ai_events.record(feature, outcome, reason, "gpt-6-luna" if outcome in {"ai_answer", "blocked", "unavailable"} else None, call)
        finally:
            ai_events._save = original
        ai_events._save({**event, "created_at": (datetime.now(UTC) - ago).isoformat()})
    ai_events._writer.submit(lambda: None).result(timeout=10)  # the background write is done


def ai_assistant(days=30):
    response = client.get(f"/api/admin/ai-assistant?days={days}")
    assert response.status_code == 200, response.text
    return response.json()


def test_the_ai_page_is_empty_before_anything_is_counted():
    page = ai_assistant(7)
    assert page["chat"]["total"] == 0 and page["requests"] == {"total": 0, "unavailable": 0}
    assert page["features"] == [] and page["blocked_reasons"] == [] and page["alerts"] == []
    assert len(page["daily"]) == 7 and page["month"] == {"cost_rm": 0, "budget_rm": 20}


def test_every_outcome_and_reason_can_be_saved():
    for outcome in ("ai_answer", "prepared", "off_topic", "blocked", "unavailable", "emergency", "limit_reached", "error"):
        ai_event(outcome)
    for reason in ("risk_figure", "exercise_limit", "food_to_avoid", "score_explanation"):
        ai_event("blocked", reason=reason)
    for reason in ("no_key", "timeout", "no_connection", "openai_limit", "rejected", "openai_error", "cut_off", "empty", "other"):
        ai_event("unavailable", reason=reason)
    chat = ai_assistant()["chat"]
    assert chat == {"total": 21, "ai_answer": 1, "prepared": 1, "off_topic": 1, "blocked": 5, "unavailable": 10,
                    "emergency": 1, "limit_reached": 1, "error": 1}


def test_the_ai_page_counts_chat_and_plans_apart():
    ai_event("ai_answer", count=3)
    ai_event("ai_answer", feature="action_plan", count=2)
    ai_event("unavailable", feature="action_plan", reason="timeout")
    ai_event("limit_reached", feature="action_plan")
    page = ai_assistant()
    assert page["chat"]["total"] == 3 and page["chat"]["limit_reached"] == 0
    assert page["requests"] == {"total": 6, "unavailable": 1}
    assert [(row["feature"], row["requests"], row["unavailable"]) for row in page["features"]] == [("chatbot", 3, 0), ("action_plan", 3, 1)]


def test_blocked_reasons_are_listed_most_common_first():
    ai_event("blocked", reason="food_to_avoid")
    ai_event("blocked", reason="risk_figure", count=2)
    assert ai_assistant()["blocked_reasons"] == [{"reason": "risk_figure", "count": 2}, {"reason": "food_to_avoid", "count": 1}]


def test_days_show_answers_apart_from_requests_that_failed_or_were_blocked():
    ai_event("ai_answer", count=2)
    ai_event("blocked", reason="risk_figure")
    ai_event("unavailable", reason="timeout")
    ai_event("prepared")
    ai_event("ai_answer", ago=timedelta(days=2))
    days = ai_assistant(7)["daily"]
    assert (days[-1]["answered"], days[-1]["not_answered"]) == (2, 2) and (days[-3]["answered"], days[-3]["not_answered"]) == (1, 0)


def test_events_before_the_period_are_left_out():
    ai_event("emergency", ago=timedelta(days=8))
    ai_event("emergency")
    assert ai_assistant(7)["chat"]["emergency"] == 1 and ai_assistant(30)["chat"]["emergency"] == 2


def test_time_tokens_and_cost_for_each_feature():
    for seconds in range(1, 21):
        ai_event("ai_answer", seconds=seconds, tokens=(1_000_000, 0))
    ai_event("ai_answer", feature="action_plan", seconds=9, tokens=(3000, 1000))
    chat, plans = ai_assistant()["features"]
    assert chat["typical_ms"] == 10500 and chat["slow_ms"] == 19000
    assert chat["tokens_each"] == 1_000_000 and chat["cost_rm"] == pytest.approx(20 * 0.10 * 4.19)
    assert plans["typical_ms"] == 9000 and plans["slow_ms"] is None  # one request can't show the slowest 5%
    assert plans["tokens_each"] == 4000


def test_a_failed_request_does_not_count_towards_time_or_tokens():
    ai_event("ai_answer", seconds=2, tokens=(100, 100))
    ai_event("unavailable", reason="timeout")
    row, = ai_assistant()["features"]
    assert row["requests"] == 2 and row["typical_ms"] == 2000 and row["tokens_each"] == 200


@pytest.mark.parametrize("failed, answered, alert", [(3, 10, True), (2, 0, False), (3, 100, False)])
def test_failing_requests_raise_an_alert(failed, answered, alert):
    ai_event("ai_answer", count=answered)
    ai_event("unavailable", reason="timeout", count=failed)
    page = ai_assistant()
    assert ("ai_failing" in page["alerts"]) is alert
    assert page["last_24_hours"] == {"total": failed + answered, "unavailable": failed, "main_reason": "timeout"}


def test_old_failures_do_not_raise_an_alert():
    ai_event("unavailable", reason="no_key", ago=timedelta(hours=25), count=5)
    page = ai_assistant()
    assert page["alerts"] == [] and page["requests"]["unavailable"] == 5
    assert page["last_24_hours"] == {"total": 0, "unavailable": 0, "main_reason": None}


@pytest.fixture
def middle_of_month(monkeypatch):
    """It is 15 November, so events from "today" and "last month" never meet."""
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 11, 15, 12, tzinfo=UTC).astimezone(tz)
    monkeypatch.setattr(monitoring, "datetime", Clock)
    return datetime.now(UTC) - datetime(2026, 11, 15, 11, tzinfo=UTC)


def test_the_budget_covers_this_month_whatever_the_period(middle_of_month, monkeypatch):
    monkeypatch.setenv("AI_BUDGET_RM", "10")
    ai_event("ai_answer", tokens=(19_000_000, 0), ago=middle_of_month + timedelta(days=9))  # 6 November: RM7.96
    ai_event("ai_answer", tokens=(50_000_000, 0), ago=middle_of_month + timedelta(days=20))  # October
    page = ai_assistant(7)
    assert page["month"] == {"cost_rm": pytest.approx(7.961), "budget_rm": 10} and page["alerts"] == []
    ai_event("ai_answer", tokens=(1_000_000, 0), ago=middle_of_month)
    assert ai_assistant(7)["alerts"] == ["budget"]


@pytest.mark.parametrize("value, budget", [("", 20), ("abc", 20), ("-5", 20), ("nan", 20), ("35.5", 35.5), ("0", 0)])
def test_a_mistyped_budget_keeps_the_default(monkeypatch, value, budget):
    monkeypatch.setenv("AI_BUDGET_RM", value)
    ai_event("ai_answer", tokens=(1000, 0))
    page = ai_assistant()
    assert page["month"]["budget_rm"] == budget and page["alerts"] == []


def test_requests_without_a_known_price_are_named(monkeypatch):
    monkeypatch.setattr("app.services.openai_models.PRICES_USD_PER_MILLION", {})
    ai_event("ai_answer", tokens=(1000, 100))
    page = ai_assistant()
    assert page["requests_without_price"] == 1 and page["models"] == ["gpt-6-luna"]


def test_the_ai_page_names_nobody():
    ai_event("emergency")
    text = client.get("/api/admin/ai-assistant").text
    assert not any(user_id in text for user_id in (CLINICIAN, PATIENT, ADMIN))
