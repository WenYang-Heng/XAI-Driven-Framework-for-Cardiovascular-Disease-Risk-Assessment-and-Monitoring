"""What the admin pages show. Saved records and server-ml are the only sources: with no data, the answer is zero or
"unavailable", never a sample value.
"""

from collections import Counter
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from app.features import FEATURE_COLUMNS
from app.services import clinical, ml_client, storage


REPORTING_ZONE = ZoneInfo("Asia/Kuala_Lumpur")
RISK_LEVELS = ("low", "moderate", "high")

# NFR-02 in the project report, revised for the 10-year Framingham task: AUC at least 0.70, and average predicted risk
# within 2 percentage points of the observed event rate. Sensitivity and specificity are reported without a pass mark.
PERFORMANCE_TARGETS = {"auc_roc": 0.70, "calibration_gap": 0.02}
SNAPSHOT_COLUMNS = (
    "model_name", "model_version", *storage.SNAPSHOT_METRICS, "calibration_metrics",
    "true_negative", "false_positive", "false_negative", "true_positive", "created_at",
)

# First match wins, so an assessment linked to a patient counts as an assessment.
ACTIVITY_CATEGORIES = {
    "sign_in": ("USER_LOGIN", "USER_LOGOUT"),
    "admin": ("DEFAULT_MODEL", "DOMAIN EXPERT", "REPORT"),
    "batch": ("BATCH", "UPLOAD"),
    "assessment": ("PREDICTION", "ASSESSMENT", "FEEDBACK"),
    "plan": ("ACTION_PLAN", "REMINDER"),
    "patient": ("PATIENT", "MEASUREMENT"),
}
OTHER_CATEGORY = "other"
FAILED_MARK = "FAILED"


class Unavailable(RuntimeError):
    """server-ml cannot be reached and nothing saved can stand in for it."""


# --- Assessment activity ---


def overview(days: int) -> dict[str, Any]:
    start = _period_start(days)
    clinician, patient = _clinician_results(start), _patient_results(start)
    daily = {(start.date() + timedelta(days=offset)): Counter() for offset in range(days)}
    for source, rows in (("clinician", clinician), ("patient", patient)):
        for row in rows:
            daily[_local_day(row["created_at"])][source] += 1

    return {
        "days": days,
        "clinician": _risk_counts(clinician),
        "patient": _risk_counts(patient),
        "active_users": len({row["user_id"] for row in clinician + patient if row["user_id"]}),
        "failed_runs": _failed_runs(start),
        "daily": [
            {"day": day.isoformat(), "clinician": counts["clinician"], "patient": counts["patient"]}
            for day, counts in daily.items()
        ],
    }


def _risk_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts = Counter(row["risk_level"] for row in rows)
    return {"total": len(rows), **{level: counts[level] for level in RISK_LEVELS}}


def _clinician_results(start: datetime) -> list[dict[str, Any]]:
    if storage.database_enabled():
        return storage._query_database(
            """
            select user_id, risk_level, created_at from public.prediction_results
            where created_at >= %(start)s and entered_in_error_at is null and outcome = 'cvd_10y'
            """,
            {"start": start},
        )
    return [
        row for row in storage._results
        if _since(row["created_at"], start) and not row.get("entered_in_error_at") and row["outcome"] == "cvd_10y"
    ]


def _patient_results(start: datetime) -> list[dict[str, Any]]:
    if storage.database_enabled():
        return storage._query_database(
            """
            select user_id, risk_category as risk_level, assessed_at as created_at from public.assessments
            where assessed_at >= %(start)s and risk_category is not null
            """,
            {"start": start},
        )
    return [
        {"user_id": row["user_id"], "risk_level": row["risk_category"], "created_at": row["assessed_at"]}
        for row in storage._assessments if _since(row["assessed_at"], start)
    ]


def _failed_runs(start: datetime) -> int:
    if storage.database_enabled():
        rows = storage._query_database(
            "select count(*)::int as total from public.activity_logs where action = %(action)s and created_at >= %(start)s",
            {"action": storage.PREDICTION_FAILED, "start": start},
        )
        return rows[0]["total"]
    return sum(row["action"] == storage.PREDICTION_FAILED and _since(row["created_at"], start) for row in storage._activity_logs)


# --- Model performance ---


async def performance() -> dict[str, Any]:
    try:
        models = [metric.model_dump(mode="json") for metric in (await ml_client.get_all_model_metrics()).metrics]
        for model in models:
            await storage.save_model_metric_snapshot(model)
        source, measured_at = "live", storage._now()
    except httpx.HTTPError as error:
        models = [_snapshot_as_metrics(row) for row in _latest_snapshots()]
        if not models:
            raise Unavailable("Model performance can't be loaded: the model service is not responding.") from error
        source, measured_at = "saved", max(model["created_at"] for model in models)

    return {
        "source": source,
        "measured_at": measured_at,
        "default_model": clinical.default_model_name(),
        "targets": PERFORMANCE_TARGETS,
        "models": [{**model, "below_target": _missed_targets(model)} for model in models],
        "reference": await _reference_score(),
        "history": _metric_changes(),
    }


def _missed_targets(model: dict[str, Any]) -> list[str]:
    missed = ["auc_roc"] if model["auc_roc"] < PERFORMANCE_TARGETS["auc_roc"] else []
    calibration = model.get("calibration_metrics")  # older saved results do not have it
    if calibration:
        gap = abs(calibration["mean_predicted_risk"] - calibration["observed_rate"])
        if round(gap, 4) > PERFORMANCE_TARGETS["calibration_gap"]:
            missed.append("calibration_gap")
    return missed


async def _reference_score() -> dict[str, Any] | None:
    """The published Framingham score on the same test patients, for context."""
    try:
        return await ml_client.get_reference_score()
    except httpx.HTTPError:
        return None


def _snapshots() -> list[dict[str, Any]]:
    """Oldest first."""
    if storage.database_enabled():
        rows = storage._query_database(
            f"""
            select {", ".join(SNAPSHOT_COLUMNS)} from public.model_metric_snapshots
            where dataset_name in ('Framingham Heart Study', 'Tehran Lipid and Glucose Study') order by created_at desc limit 2000
            """
        )
        return rows[::-1]
    return sorted(storage._model_metric_snapshots, key=lambda row: row["created_at"])


def _latest_snapshots() -> list[dict[str, Any]]:
    return list({row["model_name"]: row for row in _snapshots()}.values())


def _metric_changes() -> list[dict[str, Any]]:
    """Newest first. Results only move when a model is retrained, so repeated snapshots are skipped."""
    changes: list[dict[str, Any]] = []
    latest: dict[str, dict[str, Any]] = {}
    for row in _snapshots():
        if not storage.same_metrics(latest.get(row["model_name"]), row):
            changes.append({key: row.get(key) for key in SNAPSHOT_COLUMNS})
            latest[row["model_name"]] = row
    return changes[::-1]


def _snapshot_as_metrics(row: dict[str, Any]) -> dict[str, Any]:
    counts = ("true_negative", "false_positive", "false_negative", "true_positive")
    return {
        **{key: row.get(key) for key in SNAPSHOT_COLUMNS if key not in counts},
        "confusion_matrix": {key: row.get(key) for key in counts},
    }


# --- Fairness and drift ---


async def fairness(model_name: str | None = None) -> dict[str, Any]:
    try:
        return await ml_client.get_fairness(model_name or clinical.default_model_name())
    except httpx.HTTPError as error:
        raise Unavailable("Fairness can't be checked: the model service is not responding.") from error


async def drift(days: int) -> dict[str, Any]:
    try:
        return {"days": days, **await ml_client.compute_drift(_clinician_inputs(_period_start(days)), clinical.default_model_name())}
    except httpx.HTTPError as error:
        raise Unavailable("Input drift can't be checked: the model service is not responding.") from error


def _clinician_inputs(start: datetime) -> list[dict[str, Any]]:
    """The model inputs and the day, with nothing that identifies a patient or clinician. Older assessments lack the added inputs."""
    if storage.database_enabled():
        rows = storage._query_database(
            """
            select req.input_features, req.created_at
            from public.prediction_requests req
            join public.prediction_results res on res.request_id = req.request_id
            where req.created_at >= %(start)s and req.feature_set = 'framingham' and res.entered_in_error_at is null
            """,
            {"start": start},
        )
    else:
        corrected = {row["request_id"] for row in storage._results if row.get("entered_in_error_at")}
        rows = [
            row for row in storage._requests
            if _since(row["created_at"], start) and row["request_id"] not in corrected
        ]
    return [
        {"day": _local_day(row["created_at"]).isoformat(), **{name: row["input_features"].get(name) for name in FEATURE_COLUMNS}}
        for row in rows
    ]


# --- Activity log ---


def activity_logs(
    page: int, page_size: int, search: str = "", sort_order: str = "desc",
    category: str | None = None, status: str | None = None, days: int | None = None,
) -> dict[str, Any]:
    start = _period_start(days) if days else None
    offset = (page - 1) * page_size
    search = search.strip().lower()
    if storage.database_enabled():
        items, total = _database_logs(page_size, offset, search, sort_order, category, status, start)
    else:
        items = _memory_logs(search, category, status, start)
        items.sort(key=lambda item: item["timestamp"], reverse=sort_order != "asc")
        items, total = items[offset:offset + page_size], len(items)
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def _database_logs(page_size, offset, search, sort_order, category, status, start) -> tuple[list[dict[str, Any]], int]:
    category_sql = "case " + " ".join(
        f"when {' or '.join(_contains(mark) for mark in marks)} then '{name}'" for name, marks in ACTIVITY_CATEGORIES.items()
    ) + f" else '{OTHER_CATEGORY}' end"
    conditions = ["true"]
    if search:
        conditions.append("""position(%(search)s in lower(concat_ws(' ', profile.full_name, profile.email, log.user_id::text,
                             log.action, log.entity_type, log.entity_id::text))) > 0""")
    if category:
        conditions.append(f"{category_sql} = %(category)s")
    if status:
        conditions.append(f"{'' if status == 'failed' else 'not '}{_contains(FAILED_MARK)}")
    if start:
        conditions.append("log.created_at >= %(start)s")
    source = f"""from public.activity_logs log
        left join public.user_profiles profile on profile.user_id = log.user_id
        where {" and ".join(conditions)}"""
    params = {"search": search, "category": category, "start": start, "limit": page_size, "offset": offset}
    rows = storage._query_database(
        f"""
        select log.log_id, log.created_at, log.user_id, log.action, log.entity_type, log.entity_id, log.metadata,
               profile.full_name, profile.email, profile.role
        {source}
        order by log.created_at {"asc" if sort_order == "asc" else "desc"}, log.log_id
        limit %(limit)s offset %(offset)s
        """,
        params,
    )
    total = storage._query_database(f"select count(*)::int as total {source}", params)[0]["total"]
    return [_log_item(row) for row in rows], total


def _contains(mark: str) -> str:
    return f"position('{mark}' in upper(log.action)) > 0"


def _memory_logs(search, category, status, start) -> list[dict[str, Any]]:
    profiles = {row["user_id"]: row for row in storage._profiles}
    items = []
    for row in storage._activity_logs:
        profile = profiles.get(row["user_id"], {})
        item = _log_item({**row, **{key: profile.get(key) for key in ("full_name", "email", "role")}})
        words = " ".join(str(item[key] or "") for key in ("actor_name", "actor_email", "actor", "action", "entity_type", "entity_id"))
        if (
            search in words.lower()
            and category in (None, item["category"])
            and status in (None, item["status"])
            and (start is None or _since(row["created_at"], start))
        ):
            items.append(item)
    return items


def _log_item(row: dict[str, Any]) -> dict[str, Any]:
    action = row["action"]
    return {
        "log_id": row["log_id"],
        "timestamp": row["created_at"],
        "actor": row["user_id"],
        "actor_name": row["full_name"],
        "actor_email": row["email"],
        "actor_role": row["role"],
        "category": _category(action),
        "action": action,
        "entity_type": row["entity_type"],
        "entity_id": row["entity_id"],
        "status": "failed" if FAILED_MARK in action.upper() else "success",
        "details": row["metadata"],
    }


def _category(action: str) -> str:
    return next(
        (name for name, marks in ACTIVITY_CATEGORIES.items() if any(mark in action.upper() for mark in marks)), OTHER_CATEGORY,
    )


# --- Report ---


async def report(days: int, admin_id: str) -> dict[str, Any]:
    sections: dict[str, Any] = {}
    unavailable = []
    for name, build in (("performance", performance), ("fairness", fairness), ("drift", lambda: drift(days))):
        try:
            sections[name] = await build()
        except Unavailable:
            sections[name] = None
            unavailable.append(name)
    result = {"generated_at": storage._now(), "days": days, "overview": overview(days), **sections, "unavailable": unavailable}
    await storage.ensure_user_profile(admin_id, default_role="ADMIN")
    await storage.log_activity(
        admin_id, "GENERATE_MONITORING_REPORT", metadata={"days": days, "unavailable": unavailable},
    )
    return result


# --- Dates: days start at midnight in Malaysia, and "7 days" includes today ---


def _period_start(days: int) -> datetime:
    today = datetime.now(REPORTING_ZONE).date()
    return datetime.combine(today - timedelta(days=days - 1), time.min, REPORTING_ZONE)


def _moment(value: str | datetime) -> datetime:
    moment = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _since(value: str | datetime, start: datetime) -> bool:
    return _moment(value) >= start


def _local_day(value: str | datetime) -> date:
    return _moment(value).astimezone(REPORTING_ZONE).date()
