"""Patient-centred clinician workflow: profiles, measurements, pre-filled assessments, review and sign-off.

Mirrors storage.py: Postgres when DATABASE_URL is set, in-memory lists otherwise.
"""

import hashlib
import json
from contextlib import contextmanager
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from typing import Any, get_args
from uuid import uuid4

import httpx
from fastapi import HTTPException

from app.features import (
    ADDED_INPUTS,
    FEATURE_COLUMNS,
    HISTORY_FIELDS,
    MEASUREMENT_FIELDS,
    STALE_AFTER_DAYS,
    TEHRAN_MODEL,
    age_on,
    bmi_from,
    coerce_features,
    days_since,
    is_complete,
    model_dataset,
    model_version,
    validate_features,
)
from app.models import ClinicalModelName
from app.services import appointments, clinical_safety, ml_client, storage
from app.services.database import database_enabled, get_connection, visit_transaction


# Used when the database has no default set. Matches the tehran_model migration.
DEFAULT_MODEL_FALLBACK = TEHRAN_MODEL
# The FasterRisk score card is a benchmark only (migration 014 retires it), so it is never run or compared here.
CLINICAL_MODELS = set(get_args(ClinicalModelName))
MODEL_DISPLAY_NAMES = {
    TEHRAN_MODEL: "Tehran Model",
    "logistic_regression": "Logistic Regression",
    "random_forest": "Random Forest",
    "xgboost": "XGBoost",
    "neural_network": "Neural Network",
    "fasterrisk": "FasterRisk Score Card",
}

_measurements: list[dict[str, Any]] = []
_memory_default_model = DEFAULT_MODEL_FALLBACK


class NotFoundError(Exception):
    pass


class ConflictError(Exception):
    pass


class ValidationFailedError(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


# =========================
# DEFAULT MODEL (admin)
# =========================
def default_model_name() -> str:
    if database_enabled():
        rows = storage._query_database(
            "select model_name from public.ml_models where is_default and coalesce(is_active, true) limit 1"
        )
        return rows[0]["model_name"] if rows else DEFAULT_MODEL_FALLBACK
    return _memory_default_model


def list_models() -> list[dict[str, Any]]:
    if database_enabled():
        return storage._query_database(
            """
            select model_name, display_name, model_version, dataset_name, is_active, is_default,
                   auc_roc, brier_score, metrics_updated_at
            from public.ml_models
            order by is_default desc, model_name
            """
        )
    return [
        {
            "model_name": name,
            "display_name": display_name,
            "model_version": model_version(name),
            "dataset_name": model_dataset(name),
            "is_active": name in CLINICAL_MODELS,
            "is_default": name == _memory_default_model,
        }
        for name, display_name in MODEL_DISPLAY_NAMES.items()
    ]


async def set_default_model(model_name: str, admin_id: str | None) -> dict[str, Any]:
    global _memory_default_model

    if database_enabled():
        with get_connection() as connection:
            with connection.cursor() as cursor:
                # Clear first: a partial unique index allows only one default.
                cursor.execute(
                    "update public.ml_models set is_default = false where is_default and model_name <> %(name)s",
                    {"name": model_name},
                )
                cursor.execute(
                    """
                    update public.ml_models set is_default = true
                    where model_name = %(name)s and coalesce(is_active, true)
                    returning model_name
                    """,
                    {"name": model_name},
                )
                if cursor.fetchone() is None:
                    connection.rollback()
                    raise NotFoundError(f"Model {model_name} does not exist or is not active.")
    else:
        _memory_default_model = model_name

    await storage.log_activity(admin_id, "SET_DEFAULT_MODEL", "ml_models", None)
    return next(model for model in list_models() if model["model_name"] == model_name)


# =========================
# PATIENT PROFILES
# =========================
def _history_sources(values: dict[str, Any], source: str, existing: dict[str, Any] | None = None) -> dict[str, Any]:
    sources = dict(existing or {})
    stamp = storage._now()
    for field, value in values.items():
        if value is not None:
            sources[field] = {"source": source, "updated_at": stamp}
    return sources


def _can_access(patient: dict[str, Any], clinician_id: str | None) -> bool:
    if clinician_id is None:
        return True
    owners = {patient.get("assigned_clinician_id"), patient.get("created_by")}
    return bool(clinician_id) and clinician_id in owners


def get_patient(patient_case_id: str, clinician_id: str | None = None) -> dict[str, Any]:
    if database_enabled():
        rows = storage._query_database(
            "select * from public.patient_cases where patient_case_id = %(id)s limit 1",
            {"id": patient_case_id},
        )
        patient = rows[0] if rows else None
    else:
        patient = next((case for case in storage._patient_cases if case["patient_case_id"] == patient_case_id), None)

    if not patient or not _can_access(patient, clinician_id):
        raise NotFoundError("Patient not found.")
    return patient


async def create_patient(payload: dict[str, Any]) -> dict[str, Any]:
    clinician_id = payload["clinician_id"]
    await storage.ensure_user_profile(clinician_id)
    reference = storage._normalise_patient_reference(payload.get("patient_reference_id"))
    if any(
        case["patient_reference_id"].lower() == reference.lower()
        for case in storage.search_patient_cases(patient_reference_id=reference)
    ):
        raise ConflictError(f"Patient reference {reference} already exists.")

    history = {field: payload.get(field) for field in HISTORY_FIELDS}
    record = {
        "patient_reference_id": reference,
        "created_by": clinician_id,
        "assigned_clinician_id": clinician_id,
        "case_status": "active",
        "display_name": payload.get("display_name"),
        "date_of_birth": payload.get("date_of_birth"),
        **history,
        "history_sources": _history_sources(history, payload.get("history_source", "clinician")),
        "created_at": storage._now(),
        "updated_at": storage._now(),
    }

    if database_enabled():
        patient = await storage._insert("patient_cases", record)
    else:
        patient = {"patient_case_id": str(uuid4()), **record}
        storage._patient_cases.append(patient)

    await storage.log_activity(clinician_id, "CREATE_PATIENT_PROFILE", "patient_cases", patient["patient_case_id"])
    return patient


async def update_patient(patient_case_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    clinician_id = payload["clinician_id"]
    patient = get_patient(patient_case_id, clinician_id)
    history = {field: payload.get(field) for field in HISTORY_FIELDS if payload.get(field) is not None}
    changes: dict[str, Any] = {
        **history,
        **{field: payload[field] for field in ("display_name", "date_of_birth") if payload.get(field) is not None},
    }
    if not changes:
        return patient

    changes["history_sources"] = _history_sources(
        history,
        payload.get("history_source", "clinician"),
        patient.get("history_sources"),
    )
    changes["updated_at"] = storage._now()

    if database_enabled():
        storage._update_database("patient_cases", "patient_case_id", patient_case_id, changes)
    else:
        patient.update(changes)

    await storage.log_activity(clinician_id, "UPDATE_PATIENT_PROFILE", "patient_cases", patient_case_id)
    return get_patient(patient_case_id)


async def archive_patient(patient_case_id: str, clinician_id: str, reason: str) -> dict[str, Any]:
    """Hide a patient from active lists without deleting their record."""
    patient = get_patient(patient_case_id, clinician_id)
    if patient.get("case_status") == "archived":
        raise ConflictError("This patient is already archived.")
    await storage.ensure_user_profile(clinician_id)
    changes = {
        "case_status": "archived",
        "archived_at": storage._now(),
        "archived_by": clinician_id,
        "archive_reason": reason,
        "updated_at": storage._now(),
    }
    _save_patient_changes(patient, changes)
    await storage.log_activity(clinician_id, "ARCHIVE_PATIENT", "patient_cases", patient_case_id)
    return get_patient(patient_case_id)


async def restore_patient(patient_case_id: str, clinician_id: str) -> dict[str, Any]:
    patient = get_patient(patient_case_id, clinician_id)
    if patient.get("case_status") != "archived":
        raise ConflictError("This patient is not archived.")
    changes = {"case_status": "active", "archived_at": None, "archived_by": None, "archive_reason": None, "updated_at": storage._now()}
    _save_patient_changes(patient, changes)
    await storage.log_activity(clinician_id, "RESTORE_PATIENT", "patient_cases", patient_case_id)
    return get_patient(patient_case_id)


def _save_patient_changes(patient: dict[str, Any], changes: dict[str, Any]) -> None:
    if database_enabled():
        storage._update_database("patient_cases", "patient_case_id", patient["patient_case_id"], changes)
    else:
        patient.update(changes)


def _with_latest_safety(row: dict[str, Any]) -> dict[str, Any]:
    features = row.pop("latest_input_features", None)
    level = row.get("latest_risk_level")
    return {**row, "latest_safety": clinical_safety.assess(features, level) if level else None}


def _add_app_patients(clinician_id: str) -> None:
    """Give every app patient assigned to this doctor (doctor_patient_assignments) a clinical record.

    The assignment is made when a patient first books or asks for a plan review. The record is linked by
    linked_user_id, so it is made once, stays archived if archived, and follows the patient to a new doctor.
    """
    if not database_enabled():
        linked = {case.get("linked_user_id"): case for case in storage._patient_cases}
        for patient_id, summary in appointments.patient_summaries(appointments.patient_ids_for_doctor(clinician_id)).items():
            if patient_id in linked:
                linked[patient_id]["assigned_clinician_id"] = clinician_id
                continue
            storage._patient_cases.append({
                "patient_case_id": str(uuid4()),
                "patient_reference_id": _app_patient_reference(),
                "created_by": None,
                "assigned_clinician_id": clinician_id,
                "linked_user_id": patient_id,
                "case_status": "active",
                "display_name": (summary.get("full_name") or "").strip() or None,
                "history_sources": {},
                "created_at": storage._now(),
                "updated_at": storage._now(),
            })
        return

    pending = storage._query_database(
        """
        select a.patient_id, nullif(trim(up.full_name), '') as display_name
        from public.doctor_patient_assignments a
        left join public.user_profiles up on up.user_id = a.patient_id
        left join public.patient_cases pc on pc.linked_user_id = a.patient_id
        where a.doctor_id = %(clinician_id)s
          and pc.assigned_clinician_id is distinct from a.doctor_id
        """,
        {"clinician_id": clinician_id},
    )
    if pending and not storage.get_user_profile(clinician_id):
        storage._ensure_user_profile_database(clinician_id, "DOMAIN_EXPERT")
    for row in pending:
        # Two lists can load at once: the second insert finds the first one's record.
        storage._query_database(
            """
            insert into public.patient_cases
              (patient_reference_id, assigned_clinician_id, linked_user_id, case_status, display_name)
            values (%(reference)s, %(clinician_id)s, %(patient_id)s, 'active', %(display_name)s)
            on conflict (linked_user_id) do update set assigned_clinician_id = excluded.assigned_clinician_id
            returning patient_case_id
            """,
            {**row, "clinician_id": clinician_id, "reference": _app_patient_reference()},
        )


def _app_patient_reference() -> str:
    """Random, so it reveals no account id and two requests at once only ever conflict on linked_user_id."""
    return f"APP-{uuid4().hex[:8].upper()}"


def list_patients(clinician_id: str, query: str | None = None, archived: bool = False) -> list[dict[str, Any]]:
    _add_app_patients(clinician_id)
    case_status = "archived" if archived else "active"
    if database_enabled():
        params: dict[str, Any] = {"clinician_id": clinician_id, "case_status": case_status}
        search = ""
        if query:
            search = "and (pc.patient_reference_id ilike %(query)s or pc.display_name ilike %(query)s)"
            params["query"] = f"%{query.strip()}%"
        rows = storage._query_database(
            f"""
            select
              pc.*,
              latest.result_id as latest_result_id,
              latest.risk_score as latest_risk_score,
              latest.risk_level as latest_risk_level,
              latest.input_features as latest_input_features,
              latest.created_at as latest_assessed_at,
              latest.review_status as latest_review_status
            from public.patient_cases pc
            left join lateral (
              select
                pr.result_id, pr.risk_score, pr.risk_level, pr.created_at, req.input_features,
                coalesce(
                  (select def.review_status from public.domain_expert_feedback def
                   where def.result_id = pr.result_id order by def.created_at desc limit 1),
                  'unreviewed'
                ) as review_status
              from public.prediction_requests req
              join public.prediction_results pr on pr.request_id = req.request_id
              where req.patient_case_id = pc.patient_case_id
                and pr.entered_in_error_at is null and pr.outcome = 'cvd_10y'
              order by pr.created_at desc
              limit 1
            ) latest on true
            where (pc.assigned_clinician_id = %(clinician_id)s or pc.created_by = %(clinician_id)s)
              and pc.case_status = %(case_status)s
              {search}
            order by coalesce(latest.created_at, pc.updated_at) desc
            """,
            params,
        )
        return [_with_latest_safety(row) for row in rows]

    patients = [
        case
        for case in storage._patient_cases
        if clinician_id in (case.get("assigned_clinician_id"), case.get("created_by"))
        and case.get("case_status", "active") == case_status
    ]
    if query:
        needle = query.strip().lower()
        patients = [
            case
            for case in patients
            if needle in case["patient_reference_id"].lower() or needle in (case.get("display_name") or "").lower()
        ]

    rows = []
    for patient in patients:
        latest = next((row for row in _memory_assessments(patient["patient_case_id"]) if not row["entered_in_error_at"] and row["outcome"] == "cvd_10y"), None)
        rows.append(_with_latest_safety(
            {
                **patient,
                "latest_input_features": latest["input_features"] if latest else None,
                "latest_result_id": latest["result_id"] if latest else None,
                "latest_risk_score": latest["risk_score"] if latest else None,
                "latest_risk_level": latest["risk_level"] if latest else None,
                "latest_assessed_at": latest["assessed_at"] if latest else None,
                "latest_review_status": latest["review_status"] if latest else None,
            }
        ))
    return sorted(rows, key=lambda row: row["latest_assessed_at"] or row.get("updated_at") or "", reverse=True)


# =========================
# MEASUREMENTS
# =========================
def _measurement_record(patient_case_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    readings = {field: payload.get(field) for field in [*MEASUREMENT_FIELDS, "height_cm", "weight_kg"]}
    if readings["bmi"] is None:
        readings["bmi"] = bmi_from(readings["height_cm"], readings["weight_kg"])
    if all(value is None for value in readings.values()):
        return None

    return {
        "patient_case_id": patient_case_id,
        "measured_at": payload.get("measured_at") or storage._now(),
        **readings,
        "source": payload.get("source", "clinician"),
        "recorded_by": payload.get("recorded_by"),
        "notes": payload.get("notes"),
        "created_at": storage._now(),
    }


async def _save_measurement(record: dict[str, Any]) -> dict[str, Any]:
    if database_enabled():
        measurement = await storage._insert("patient_measurements", record)
    else:
        measurement = {"measurement_id": str(uuid4()), **record}
        _measurements.append(measurement)

    await storage.log_activity(record.get("recorded_by"), "RECORD_MEASUREMENT", "patient_measurements", measurement["measurement_id"])
    return measurement


async def add_measurement(patient_case_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    record = _measurement_record(patient_case_id, payload)
    return await _save_measurement(record) if record else None


def list_measurements(patient_case_id: str) -> list[dict[str, Any]]:
    if database_enabled():
        return storage._query_database(
            """
            select * from public.patient_measurements
            where patient_case_id = %(id)s
            order by measured_at desc
            """,
            {"id": patient_case_id},
        )
    rows = [row for row in _measurements if row["patient_case_id"] == patient_case_id]
    return sorted(rows, key=lambda row: row["measured_at"], reverse=True)


# =========================
# PRE-FILL
# =========================
def prefill(patient_case_id: str, clinician_id: str | None = None) -> dict[str, Any]:
    """Assemble every model input from the profile and latest readings, with provenance and staleness."""
    patient = get_patient(patient_case_id, clinician_id)
    return _assemble_inputs(patient, list_measurements(patient_case_id))


def _assemble_inputs(patient: dict, measurements: list[dict]) -> dict:
    patient_case_id = patient["patient_case_id"]
    now = datetime.now(UTC)
    sources = patient.get("history_sources") or {}
    fields: dict[str, dict[str, Any]] = {}

    age = age_on(patient.get("date_of_birth"))
    fields["age"] = {
        "value": age,
        "source": "date_of_birth" if age is not None else None,
        "recorded_at": None,
        "days_old": None,
        "stale": False,
    }

    for field in HISTORY_FIELDS:
        value = patient.get(field)
        # A non-smoker smokes 0 cigarettes per day even if the count was never entered.
        if field == "cigs_per_day" and value is None and patient.get("current_smoker") == 0:
            value = 0
        source = sources.get(field, {})
        fields[field] = {
            "value": value,
            "source": source.get("source"),
            "recorded_at": source.get("updated_at"),
            "days_old": days_since(source.get("updated_at"), now),
            "stale": False,
        }

    # Readings recorded with an assessment that was entered in error are kept but never reused.
    measurements = sorted((row for row in measurements if not row.get("entered_in_error_at")),
                          key=lambda row: datetime.fromisoformat(str(row["measured_at"])).timestamp(), reverse=True)
    for field in MEASUREMENT_FIELDS:
        latest = next((row for row in measurements if row.get(field) is not None), None)
        days_old = days_since(latest["measured_at"], now) if latest else None
        fields[field] = {
            "value": latest[field] if latest else None,
            "source": latest["source"] if latest else None,
            "recorded_at": latest["measured_at"] if latest else None,
            "days_old": days_old,
            "stale": days_old is not None and days_old > STALE_AFTER_DAYS[field],
        }

    ordered = {feature: fields[feature] for feature in FEATURE_COLUMNS}
    missing = [feature for feature, item in ordered.items() if item["value"] is None]
    return {
        "patient_case_id": patient_case_id,
        "fields": ordered,
        "missing": missing,
        "stale": [feature for feature, item in ordered.items() if item["stale"]],
        "ready": not missing,
    }


# =========================
# ASSESSMENT
# =========================
_visit_receipts: dict[tuple[str, str, str], dict] = {}


def _visit_receipt(key: dict, digest: str) -> dict | None:
    if not key["submission_id"]:
        return None
    if database_enabled():
        rows = storage._query_database(
            """select payload_hash, response from public.clinical_visit_receipts
               where patient_case_id = %(patient_case_id)s and clinician_id = %(clinician_id)s
                 and submission_id = %(submission_id)s""", key)
        row = rows[0] if rows else None
    else:
        row = _visit_receipts.get(tuple(key.values()))
    if row and row["payload_hash"] != digest:
        raise ConflictError("This submission ID was already used for a different visit.")
    return row["response"] if row else None


@contextmanager
def _visit_writes(patient: dict):
    if database_enabled():
        with visit_transaction() as conn:
            with conn.cursor() as cursor:
                cursor.execute("select 1 from public.patient_cases where patient_case_id = %s for update",
                               (patient["patient_case_id"],))
            yield
    else:
        if storage._supabase_enabled():
            raise ConflictError("Configure DATABASE_URL for persistent clinician assessments.")
        # In-memory writes below do not perform I/O or yield to another request.
        before = patient.copy()
        stores = (_measurements, storage._activity_logs, storage._requests, storage._results, storage._xai_explanations)
        sizes = [len(store) for store in stores]
        try:
            yield
        except BaseException:
            patient.clear()
            patient.update(before)
            for store, size in zip(stores, sizes):
                del store[size:]
            raise


async def run_assessment(patient_case_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    clinician_id = payload["clinician_id"]
    patient = get_patient(patient_case_id, clinician_id)
    key = {"patient_case_id": patient_case_id, "clinician_id": clinician_id, "submission_id": payload.get("submission_id")}
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    previous = _visit_receipt(key, digest)
    if previous:
        return previous
    if patient.get("case_status") == "archived":
        raise ConflictError("Restore this patient before running a new assessment.")

    history = {field: value for field, value in (payload.get("history") or {}).items() if value is not None}
    changes = {}
    if history:
        changes = {**history, "history_sources": _history_sources(history, "clinician_verified", patient.get("history_sources")),
                   "updated_at": storage._now()}
    record = _measurement_record(patient_case_id, {**(payload.get("measurement") or {}), "recorded_by": clinician_id})
    readings = list_measurements(patient_case_id)
    inputs = _assemble_inputs({**patient, **changes}, ([record] if record else []) + readings)
    original_update = patient.get("updated_at")
    values = {feature: item["value"] for feature, item in inputs["fields"].items()}
    errors = validate_features(values)
    if errors:
        raise ValidationFailedError(errors)

    features = coerce_features(values)
    model_name = payload.get("model_name") or default_model_name()
    prediction = await _predict(clinician_id, {**features, "model_name": model_name})
    agreement = await _model_agreement(features, model_name)

    input_sources = {
        feature: {key: item[key] for key in ("source", "recorded_at", "stale")}
        for feature, item in inputs["fields"].items()
    }
    with _visit_writes(patient):
        current = get_patient(patient_case_id, clinician_id)
        previous = _visit_receipt(key, digest)
        if previous:
            return previous
        if (
            current.get("case_status") == "archived"
            or current.get("updated_at") != original_update
            or list_measurements(patient_case_id) != readings
        ):
            raise ConflictError("The patient record changed. Reload the assessment before submitting.")
        if changes:
            _save_patient_changes(current, changes)
            await storage.log_activity(clinician_id, "UPDATE_PATIENT_PROFILE", "patient_cases", patient_case_id)
        measurement = await _save_measurement(record) if record else None
        request_id, result_id, _, patient_reference_id = await storage.save_prediction(
            {
                **features,
                "user_id": clinician_id,
                "model_name": model_name,
                "patient_reference_id": patient["patient_reference_id"],
                "visit_label": payload.get("visit_label"),
            },
            prediction,
            input_sources=input_sources,
            measurement_id=measurement["measurement_id"] if measurement else None,
        )

        response = {
            "request_id": request_id,
            "result_id": result_id,
            "patient_case_id": patient_case_id,
            "patient_reference_id": patient_reference_id,
            "model_name": model_name,
            "prediction": prediction,
            "model_agreement": agreement,
            "inputs": inputs,
        }
        if key["submission_id"]:
            receipt = {**key, "payload_hash": digest, "response": response}
            if database_enabled():
                await storage._insert("clinical_visit_receipts", receipt)
            else:
                _visit_receipts[tuple(key.values())] = receipt
        return response


async def _predict(clinician_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return (await ml_client.predict(payload)).model_dump(mode="json")
    except (httpx.HTTPError, HTTPException) as error:
        await storage.log_failed_prediction(clinician_id, error)
        raise


async def _model_agreement(features: dict[str, Any], model_name: str) -> dict[str, Any]:
    try:
        scores = await ml_client.predict_scores(features)
    except httpx.HTTPError:
        return {"available": False, "scores": [], "spread": None, "agrees": None, "message": None}

    scores = [score for score in scores if score["model_name"] in CLINICAL_MODELS]
    if not scores:
        return {"available": False, "scores": [], "spread": None, "agrees": None, "message": None}

    values = [score["risk_score"] for score in scores]
    spread = round(max(values) - min(values), 4)
    levels = {score["risk_level"] for score in scores}
    # The risk band drives the clinical action, so only a band disagreement is flagged;
    # within-band spread is reported but expected (models diverge most at high risk).
    agrees = len(levels) == 1
    message = None
    if not agrees:
        message = (
            f"Models disagree: scores range from {min(values):.0%} to {max(values):.0%}"
            f" across the {', '.join(sorted(levels))} risk bands. Review the inputs and drivers carefully."
        )
    return {
        "available": True,
        "scores": [{**score, "is_selected": score["model_name"] == model_name} for score in scores],
        "spread": spread,
        "agrees": agrees,
        "message": message,
    }


def get_assessment(result_id: str, clinician_id: str | None = None) -> dict[str, Any]:
    if database_enabled():
        rows = storage._query_database(
            """
            select
              pr.result_id, pr.request_id, pr.user_id, pr.model_name, pr.model_version, pr.outcome, pr.risk_score,
              pr.predicted_class, pr.risk_level, pr.explanation, pr.xai, pr.created_at as assessed_at,
              pr.entered_in_error_at, pr.entered_in_error_by, pr.entered_in_error_reason,
              req.patient_case_id, req.input_features, req.input_sources, req.visit_label, req.feature_set,
              req.measurement_id
            from public.prediction_results pr
            join public.prediction_requests req on req.request_id = pr.request_id
            where pr.result_id = %(result_id)s
            limit 1
            """,
            {"result_id": result_id},
        )
        assessment = rows[0] if rows else None
    else:
        assessment = next((row for row in _memory_assessment_rows() if row["result_id"] == result_id), None)

    if not assessment:
        raise NotFoundError("Assessment not found.")
    # An assessment without a patient is only visible to the clinician who ran it.
    if not assessment.get("patient_case_id") and clinician_id and assessment.get("user_id") != clinician_id:
        raise NotFoundError("Assessment not found.")

    patient = get_patient(assessment["patient_case_id"], clinician_id) if assessment.get("patient_case_id") else None
    reviews = storage.feedback_for_result(result_id)
    own_review = next((review for review in reviews if review.get("expert_id") == clinician_id), None) if clinician_id else None
    return {**_with_safety(assessment), "patient": patient, "reviews": reviews, "my_review": own_review}


# =========================
# QUICK ASSESSMENT (no patient) + LINKING
# =========================
async def run_quick_assessment(payload: dict[str, Any]) -> dict[str, Any]:
    """Assess hand-entered values without a patient profile; it can be linked to a patient later."""
    clinician_id = payload["clinician_id"]
    errors = validate_features(payload["features"])
    if errors:
        raise ValidationFailedError(errors)

    features = coerce_features(payload["features"])
    model_name = default_model_name()
    prediction = await _predict(clinician_id, {**features, "model_name": model_name})
    agreement = await _model_agreement(features, model_name)
    entered = {"source": "clinician", "recorded_at": storage._now(), "stale": False}
    request_id, result_id, _, _ = await storage.save_prediction(
        {**features, "user_id": clinician_id, "model_name": model_name, "visit_label": payload.get("visit_label")},
        prediction,
        input_sources={feature: entered for feature in features},
        attach_patient=False,
    )
    return {
        "request_id": request_id,
        "result_id": result_id,
        "patient_case_id": None,
        "patient_reference_id": None,
        "model_name": model_name,
        "prediction": prediction,
        "model_agreement": agreement,
        "inputs": None,
    }


async def link_assessment(result_id: str, clinician_id: str, patient_case_id: str) -> dict[str, Any]:
    assessment = get_assessment(result_id, clinician_id)
    if assessment.get("patient_case_id"):
        raise ConflictError("This assessment already belongs to a patient.")
    get_patient(patient_case_id, clinician_id)

    if database_enabled():
        storage._update_database("prediction_requests", "request_id", assessment["request_id"], {"patient_case_id": patient_case_id})
    else:
        request = next(row for row in storage._requests if row["request_id"] == assessment["request_id"])
        request["patient_case_id"] = patient_case_id

    await storage.log_activity(clinician_id, "LINK_ASSESSMENT_TO_PATIENT", "prediction_requests", assessment["request_id"])
    return get_assessment(result_id, clinician_id)


async def assessment_agreement(result_id: str, clinician_id: str) -> dict[str, Any]:
    """Every model's risk for a saved assessment, so the agreement strip can be shown on any visit."""
    assessment = get_assessment(result_id, clinician_id)
    baseline = assessment.get("input_features") or {}
    if assessment.get("outcome") != "cvd_10y" or not is_complete(baseline):
        return {"available": False, "scores": [], "spread": None, "agrees": None, "message": None}
    return await _model_agreement(coerce_features(baseline), assessment["model_name"])


async def assessment_context(result_id: str, clinician_id: str) -> dict[str, Any]:
    """Puts a saved estimate in context (docs/clinician-result-page.md). Worked out on request; nothing is stored."""
    def left_out(reason: str) -> dict[str, Any]:
        return {"available": False, "reason": reason, "peers": None, "model_range": None, "track_record": None}

    assessment = get_assessment(result_id, clinician_id)
    baseline = assessment.get("input_features") or {}
    if (
        assessment.get("outcome") != "cvd_10y"
        or not is_complete(baseline)
        or assessment["model_name"] not in CLINICAL_MODELS
        or not assessment["safety"]["score_applies"]
    ):
        return left_out("not_applicable")
    try:
        context = await ml_client.predict_context({**coerce_features(baseline), "model_name": assessment["model_name"]})
    except httpx.HTTPError:
        return left_out("unavailable")
    # Scores are stored to four decimals. A different one means the model was retrained since this assessment.
    if abs(context["risk_score"] - float(assessment["risk_score"])) > 0.00005:
        return left_out("model_changed")
    return context


async def explain_with_model(result_id: str, clinician_id: str, model_name: str) -> dict[str, Any]:
    """Score and explain a saved assessment with another model, for side-by-side comparison. Nothing is stored."""
    assessment = get_assessment(result_id, clinician_id)
    baseline = assessment.get("input_features") or {}
    if assessment.get("outcome") != "cvd_10y" or not is_complete(baseline):
        raise ValidationFailedError(["Model comparison is only available for confirmed 10-year CVD assessments."])
    if model_name == TEHRAN_MODEL and not set(ADDED_INPUTS) <= set(baseline):
        raise ValidationFailedError(["The Tehran model needs HDL cholesterol and earlier heart disease, which this assessment does not have."])
    prediction = await ml_client.predict({**coerce_features(baseline), "model_name": model_name})
    return prediction.model_dump(mode="json")


# =========================
# REVIEW + SIGN-OFF
# =========================
async def review_assessment(result_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    clinician_id = payload["clinician_id"]
    if get_assessment(result_id, clinician_id).get("entered_in_error_at"):
        raise ConflictError("This assessment was marked as entered in error and can no longer be reviewed.")

    unknown = [feature for feature in payload.get("flagged_features", []) if feature not in FEATURE_COLUMNS]
    if unknown:
        raise ValidationFailedError([f"Unknown flagged feature: {feature}" for feature in unknown])
    if payload.get("sign_off") and not payload.get("clinical_action"):
        raise ValidationFailedError(["Choose the clinical action taken before signing off."])

    existing = next(
        (review for review in storage.feedback_for_result(result_id) if review.get("expert_id") == clinician_id),
        None,
    )
    if existing and existing.get("review_status") == "signed_off":
        raise ConflictError("This assessment is already signed off and can no longer be edited.")

    now = storage._now()
    record = {
        "clinician_risk_level": payload.get("clinician_risk_level"),
        "agreement_level": payload.get("agreement_level"),
        "is_clinically_acceptable": payload.get("is_clinically_acceptable"),
        "confidence_level": payload.get("confidence_level"),
        "flagged_features": payload.get("flagged_features", []),
        "clinical_action": payload.get("clinical_action"),
        "feedback_comment": payload.get("feedback_comment"),
        "use_for_future_retraining": payload.get("use_for_future_retraining", False),
        "follow_up_on": payload.get("follow_up_on"),
        "review_status": "signed_off" if payload.get("sign_off") else "draft",
        "signed_off_at": now if payload.get("sign_off") else None,
        "updated_at": now,
    }

    if existing:
        if database_enabled():
            storage._update_database("domain_expert_feedback", "feedback_id", existing["feedback_id"], record)
        else:
            existing.update(record)
        review = {**existing, **record}
    else:
        await storage.ensure_user_profile(clinician_id)
        review = {"result_id": result_id, "expert_id": clinician_id, **record, "created_at": now}
        if database_enabled():
            review = await storage._insert("domain_expert_feedback", review)
        else:
            review = {"feedback_id": str(uuid4()), **review}
            storage._feedback.append(review)

    action = "SIGN_OFF_ASSESSMENT" if payload.get("sign_off") else "SAVE_ASSESSMENT_REVIEW"
    await storage.log_activity(clinician_id, action, "prediction_results", result_id)
    return review


async def mark_entered_in_error(result_id: str, clinician_id: str, reason: str) -> dict[str, Any]:
    """Flag a wrong assessment instead of deleting it: it stays in the record, struck through,
    and leaves the worklist, overview and risk trend."""
    assessment = get_assessment(result_id, clinician_id)
    if assessment.get("entered_in_error_at"):
        raise ConflictError("This assessment is already marked as entered in error.")
    await storage.ensure_user_profile(clinician_id)
    changes = {"entered_in_error_at": storage._now(), "entered_in_error_by": clinician_id, "entered_in_error_reason": reason}
    measurement_id = assessment.get("measurement_id")  # set only when this assessment recorded new readings
    if database_enabled():
        storage._update_database("prediction_results", "result_id", result_id, changes)
        if measurement_id:
            storage._update_database("patient_measurements", "measurement_id", measurement_id, changes)
    else:
        next(result for result in storage._results if result["result_id"] == result_id).update(changes)
        for measurement in _measurements:
            if measurement["measurement_id"] == measurement_id:
                measurement.update(changes)
    await storage.log_activity(clinician_id, "MARK_ASSESSMENT_ENTERED_IN_ERROR", "prediction_results", result_id)
    return get_assessment(result_id, clinician_id)


# =========================
# TIMELINE + WORKLIST
# =========================
_ASSESSMENT_LIST_COLUMNS = """
  pr.result_id, pr.model_name, pr.outcome, pr.risk_score, pr.risk_level, pr.created_at as assessed_at,
  req.patient_case_id, req.visit_label, req.input_features,
  pc.patient_reference_id, pc.display_name,
  coalesce(def.review_status, 'unreviewed') as review_status,
  def.clinical_action, def.clinician_risk_level, def.signed_off_at, def.follow_up_on,
  pr.entered_in_error_at, pr.entered_in_error_reason, pc.case_status
"""


def _with_safety(row: dict[str, Any]) -> dict[str, Any]:
    """Add the guideline rules to an assessment row. They cover the 10-year CVD score only."""
    applies = row.get("outcome") == "cvd_10y"
    return {**row, "safety": clinical_safety.assess(row.get("input_features"), row["risk_level"]) if applies else None}


def _risk_category(row: dict[str, Any]) -> str | None:
    """The category to act on: a guideline rule wins over the model's band. None: not enough data to put them in a band."""
    return row["safety"]["risk_category"] if row.get("safety") else row["risk_level"]


def _review_priority(row: dict[str, Any]) -> int:
    """Order for review lists: urgent findings, then high risk, then the rest."""
    if row.get("safety") and any(alert["severity"] == "urgent" for alert in row["safety"]["alerts"]):
        return 0
    return 1 if _risk_category(row) == "high" else 2


def patient_timeline(patient_case_id: str, clinician_id: str | None = None) -> list[dict[str, Any]]:
    get_patient(patient_case_id, clinician_id)
    if database_enabled():
        rows = storage._query_database(
            f"""
            select {_ASSESSMENT_LIST_COLUMNS}
            from public.prediction_requests req
            join public.prediction_results pr on pr.request_id = req.request_id
            join public.patient_cases pc on pc.patient_case_id = req.patient_case_id
            left join lateral (
              select * from public.domain_expert_feedback d
              where d.result_id = pr.result_id
              order by d.created_at desc limit 1
            ) def on true
            where req.patient_case_id = %(id)s
            order by pr.created_at desc
            """,
            {"id": patient_case_id},
        )
    else:
        rows = _memory_assessments(patient_case_id)
    return [_with_safety(row) for row in rows]


def worklist(clinician_id: str) -> dict[str, Any]:
    if database_enabled():
        base = f"""
            select {_ASSESSMENT_LIST_COLUMNS}
            from public.prediction_results pr
            join public.prediction_requests req on req.request_id = pr.request_id
            join public.patient_cases pc on pc.patient_case_id = req.patient_case_id
            left join lateral (
              select * from public.domain_expert_feedback d
              where d.result_id = pr.result_id and d.expert_id = %(clinician_id)s
              order by d.created_at desc limit 1
            ) def on true
            where req.feature_set = 'framingham'
              and (pc.assigned_clinician_id = %(clinician_id)s or pc.created_by = %(clinician_id)s)
              and pr.entered_in_error_at is null
              and pc.case_status = 'active'
        """
        params = {"clinician_id": clinician_id}
        needs_review = storage._query_database(
            base + " and def.feedback_id is null order by pr.risk_score desc, pr.created_at desc", params
        )
        drafts = storage._query_database(
            base + " and def.review_status = 'draft' order by def.updated_at desc limit 50", params
        )
        signed_off = storage._query_database(
            base + " and def.review_status = 'signed_off' order by def.signed_off_at desc limit 10", params
        )
    else:
        rows = [
            row
            for row in _memory_assessment_rows(clinician_id)
            if _owns_assessment(row, clinician_id) and _is_current(row)
        ]
        needs_review = sorted(
            [row for row in rows if row["review_status"] == "unreviewed"],
            key=lambda row: (row["risk_score"], row["assessed_at"]),
            reverse=True,
        )
        drafts = [row for row in rows if row["review_status"] == "draft"]
        signed_off = sorted(
            [row for row in rows if row["review_status"] == "signed_off"],
            key=lambda row: row.get("signed_off_at") or "",
            reverse=True,
        )[:10]

    drafts, signed_off = [_with_safety(row) for row in drafts], [_with_safety(row) for row in signed_off]
    # Sorted before the list is cut, so a high-risk patient with a low model score is never left out.
    needs_review = sorted(map(_with_safety, needs_review), key=_review_priority)[:50]
    return {
        "counts": {
            "needs_review": len(needs_review),
            "high_risk_unreviewed": sum(1 for row in needs_review if _risk_category(row) == "high"),
            "drafts": len(drafts),
        },
        "needs_review": needs_review,
        "drafts": drafts,
        "recently_signed_off": signed_off,
    }


def _memory_assessment_rows(clinician_id: str | None = None) -> list[dict[str, Any]]:
    patients = {case["patient_case_id"]: case for case in storage._patient_cases}
    requests = {request["request_id"]: request for request in storage._requests}
    rows = []
    for result in storage._results:
        request = requests.get(result["request_id"])
        if not request:
            continue
        patient = patients.get(request.get("patient_case_id"), {})
        reviews = [item for item in storage._feedback if item["result_id"] == result["result_id"]]
        if clinician_id:
            reviews = [item for item in reviews if item.get("expert_id") == clinician_id]
        review = max(reviews, key=lambda item: item.get("created_at") or "", default={})
        rows.append(
            {
                "result_id": result["result_id"],
                "request_id": result["request_id"],
                "model_name": result["model_name"],
                "model_version": result.get("model_version"),
                "outcome": result.get("outcome", "unknown"),
                "risk_score": result["risk_score"],
                "predicted_class": result.get("predicted_class"),
                "risk_level": result["risk_level"],
                "explanation": result.get("explanation"),
                "xai": result.get("xai"),
                "assessed_at": result["created_at"],
                "user_id": result.get("user_id"),
                "patient_case_id": request.get("patient_case_id"),
                "visit_label": request.get("visit_label"),
                "feature_set": request.get("feature_set"),
                "input_features": request.get("input_features"),
                "input_sources": request.get("input_sources"),
                "measurement_id": request.get("measurement_id"),
                "patient_reference_id": patient.get("patient_reference_id"),
                "display_name": patient.get("display_name"),
                "assigned_clinician_id": patient.get("assigned_clinician_id"),
                "created_by": patient.get("created_by"),
                "review_status": review.get("review_status", "unreviewed"),
                "clinical_action": review.get("clinical_action"),
                "clinician_risk_level": review.get("clinician_risk_level"),
                "signed_off_at": review.get("signed_off_at"),
                "follow_up_on": review.get("follow_up_on"),
                "entered_in_error_at": result.get("entered_in_error_at"),
                "entered_in_error_by": result.get("entered_in_error_by"),
                "entered_in_error_reason": result.get("entered_in_error_reason"),
                "case_status": patient.get("case_status"),
            }
        )
    return rows


def _owns_assessment(row: dict, clinician_id: str) -> bool:
    if row.get("patient_case_id"):
        return clinician_id in (row.get("assigned_clinician_id"), row.get("created_by"))
    return row.get("user_id") == clinician_id


def _is_current(row: dict[str, Any]) -> bool:
    """Counts towards worklists and overviews: not entered in error, and not for an archived patient."""
    return not row.get("entered_in_error_at") and row.get("case_status") != "archived"


def _memory_assessments(patient_case_id: str) -> list[dict[str, Any]]:
    rows = [row for row in _memory_assessment_rows() if row["patient_case_id"] == patient_case_id]
    return sorted(rows, key=lambda row: row["assessed_at"], reverse=True)



# =========================
# ASSESSMENT HISTORY + OVERVIEW
# =========================
RISK_BAND_ORDER = {"low": 0, "moderate": 1, "high": 2}
RISING_RISK_CHANGE = 0.05  # 5 percentage points between visits counts as rising risk
FOLLOW_UP_WINDOW_DAYS = 14  # follow-ups due within two weeks are shown on the overview


def _clinician_assessments(clinician_id: str, filters: dict | None = None, limit: int | None = None, offset: int = 0) -> list[dict[str, Any]]:
    """Return matching history in stable order. Overview needs the full population."""
    filters = dict(filters or {})
    risk_level = filters.pop("risk_level", None)
    if risk_level:
        # The category depends on the safety rules, so filter here first and cut the page afterwards.
        rows = [row for row in _clinician_assessments(clinician_id, filters) if _risk_category(row) == risk_level]
        return rows[offset:offset + limit] if limit is not None else rows[offset:]
    clauses = []
    params = {"clinician_id": clinician_id, "limit": limit, "offset": offset, **filters}
    if filters.get("status"):
        clauses.append("coalesce(def.review_status, 'unreviewed') = %(status)s")
    if filters.get("patient_case_id"):
        clauses.append("req.patient_case_id = %(patient_case_id)s")
    if filters.get("unlinked"):
        clauses.append("req.patient_case_id is null")
    if filters.get("query"):
        clauses.append("""(strpos(lower(pc.display_name), %(query)s) > 0
                        or strpos(lower(pc.patient_reference_id), %(query)s) > 0
                        or strpos(lower(req.visit_label), %(query)s) > 0)""")
    conditions = "".join(" and " + clause for clause in clauses)
    if database_enabled():
        rows = storage._query_database(
            f"""
            select {_ASSESSMENT_LIST_COLUMNS}
            from public.prediction_results pr
            join public.prediction_requests req on req.request_id = pr.request_id
            left join public.patient_cases pc on pc.patient_case_id = req.patient_case_id
            left join lateral (
              select * from public.domain_expert_feedback d
              where d.result_id = pr.result_id and d.expert_id = %(clinician_id)s
              order by d.created_at desc limit 1
            ) def on true
            where (pc.created_by = %(clinician_id)s or pc.assigned_clinician_id = %(clinician_id)s
                   or (req.patient_case_id is null and pr.user_id = %(clinician_id)s))
              {conditions}
            order by pr.created_at desc, pr.result_id desc
            limit %(limit)s offset %(offset)s
            """,
            params,
        )
        return [_with_safety(row) for row in rows]
    rows = [
        row
        for row in _memory_assessment_rows(clinician_id)
        if _owns_assessment(row, clinician_id)
    ]
    rows.sort(key=lambda row: (row["assessed_at"], row["result_id"]), reverse=True)
    status = filters.get("status")
    patient_case_id, unlinked, query = filters.get("patient_case_id"), filters.get("unlinked"), filters.get("query")

    if status:
        rows = [row for row in rows if row["review_status"] == status]
    if patient_case_id:
        rows = [row for row in rows if row.get("patient_case_id") == patient_case_id]
    if unlinked:
        rows = [row for row in rows if not row.get("patient_case_id")]
    if query:
        needle = query.strip().lower()
        rows = [
            row
            for row in rows
            if any(needle in (row.get(field) or "").lower() for field in ("display_name", "patient_reference_id", "visit_label"))
        ]
    rows = [_with_safety(row) for row in rows]
    return rows[offset:offset + limit] if limit is not None else rows[offset:]


def list_assessments(
    clinician_id: str,
    status: str | None = None,
    risk_level: str | None = None,
    patient_case_id: str | None = None,
    unlinked: bool = False,
    query: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[dict[str, Any]]:
    return _clinician_assessments(clinician_id, {
        "status": status, "risk_level": risk_level, "patient_case_id": patient_case_id,
        "unlinked": unlinked, "query": query.strip().lower() if query else None,
    }, limit, offset)


def overview(clinician_id: str, today: date | None = None) -> dict[str, Any]:
    today = today or datetime.now(UTC).date()
    rows = [row for row in _clinician_assessments(clinician_id) if _is_current(row)]
    month_start = today.replace(day=1)
    last_month_start = (month_start - timedelta(days=1)).replace(day=1)

    def assessed_on(row: dict[str, Any]) -> date:
        return datetime.fromisoformat(str(row["assessed_at"]).replace("Z", "+00:00")).date()

    this_month = [row for row in rows if assessed_on(row) >= month_start]
    last_month = [row for row in rows if last_month_start <= assessed_on(row) < month_start]
    awaiting = [row for row in rows if row["review_status"] != "signed_off"]

    by_patient: dict[str, list[dict[str, Any]]] = {}
    for row in rows:  # rows are newest first, so each patient's list is too
        if row.get("patient_case_id"):
            by_patient.setdefault(row["patient_case_id"], []).append(row)

    rising_risk = []
    for visits in by_patient.values():
        visits = [visit for visit in visits if visit["outcome"] == "cvd_10y"]
        if len(visits) < 2:
            continue
        latest, previous = visits[0], visits[1]
        # Two models can place the same patient differently, so a new model alone is never a rise. A new warning still is.
        same_model = latest["model_name"] == previous["model_name"]
        comparable = same_model and latest["safety"]["score_applies"] and previous["safety"]["score_applies"]
        change = float(latest["risk_score"]) - float(previous["risk_score"]) if comparable else 0.0
        bands = [_risk_category(previous), _risk_category(latest)]
        moved_up_a_band = (
            None not in bands
            and (same_model or bool(latest["safety"]["alerts"]))
            and RISK_BAND_ORDER[bands[1]] > RISK_BAND_ORDER[bands[0]]
        )
        if moved_up_a_band or change >= RISING_RISK_CHANGE:
            rising_risk.append(
                {**latest, "previous_risk_score": previous["risk_score"], "previous_risk_level": _risk_category(previous), "change": round(change, 4)}
            )

    follow_ups = []
    for visits in by_patient.values():
        # A follow-up is pending while no newer assessment exists after the one that set it.
        latest = visits[0]
        if not latest.get("follow_up_on"):
            continue
        follow_up_on = date.fromisoformat(str(latest["follow_up_on"])[:10])
        days_until = (follow_up_on - today).days
        if days_until <= FOLLOW_UP_WINDOW_DAYS:
            follow_ups.append({**latest, "days_until": days_until, "overdue": days_until < 0})

    risk_mix = Counter(_risk_category(visits[0]) for visits in by_patient.values() if visits[0]["outcome"] == "cvd_10y")
    return {
        "counts": {
            "assessments_this_month": len(this_month),
            "assessments_last_month": len(last_month),
            "active_patients": len(list_patients(clinician_id)),
            "awaiting_sign_off": len(awaiting),
            "high_risk_this_month": sum(1 for row in this_month if row["outcome"] == "cvd_10y" and _risk_category(row) == "high"),
            "without_patient": sum(1 for row in rows if not row.get("patient_case_id")),
        },
        "needs_review": sorted(awaiting, key=lambda row: (row["review_status"] == "draft", _review_priority(row), -float(row["risk_score"])))[:8],
        "rising_risk": sorted(rising_risk, key=lambda row: -row["change"]),
        "follow_ups": sorted(follow_ups, key=lambda row: row["days_until"]),
        "risk_mix": {level: risk_mix.get(level, 0) for level in RISK_BAND_ORDER},
        "recent": rows[:5],
    }
