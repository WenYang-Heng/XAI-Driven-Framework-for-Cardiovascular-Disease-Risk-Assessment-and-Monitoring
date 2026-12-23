"""The patient's doctor reviews and edits action plans (docs/action-plan-clinician-review.md, phase 2).

Every function takes the signed-in doctor's id and checks they are the patient's assigned doctor
(doctor_patient_assignments, shared with appointments). Doctor-written items are stored with source "doctor" and
locked. Their text gets only structural checks (non-empty text, a known factor, no exercise item while the reading
is 180/110 or higher): the AI checks (figures, heart-rate targets, medicine names, wording) are for AI text, and
the doctor's clinical judgement is not second-guessed. Every change is logged in action_item_feedback.
"""

from typing import Any

from app.models import DoctorItemCreate, DoctorItemUpdate, PlanReviewRequest
from app.services import action_plan_directives, action_plan_goals, action_plan_quality, appointments, storage
from app.services.action_plan_constraints import PlanConstraints
from app.services.action_plan_directives import CareDirective
from app.services.action_plan_factors import ordered_factors, shap_drivers
from app.services.action_plan_pillars import FACTOR_PILLARS
from app.services.action_plan_service import (
    ActionPlanConflict,
    ActionPlanNotFound,
    _decorate,
    _item_meta,
)

MAX_ITEMS = 10
PRIORITY_ORDER = {"urgent": 0, "high_risk": 1, "routine": 2}
TEXT_FIELDS = ("title", "reason", "next_step", "barrier_plan", "measure", "timeframe", "priority", "difficulty")
FEEDBACK_FIELDS = (*TEXT_FIELDS, "specific_examples", "pillar", "factor_key", "goal", "source", "guideline_sources")
NEW_ITEM_DEFAULTS = {
    "reason": "",
    "barrier_plan": "",
    "measure": "",
    "timeframe": "This week",
    "priority": "medium",
    "difficulty": "easy",
    "specific_examples": [],
    "factor_key": "general",
}
INPUT_HIDDEN = {"assessment_id", "assessment_input_id", "user_id", "created_at", "updated_at"}


# Review outcomes that mean "the doctor looked at these items": untouched items are logged as approved ("ok").
# please_book_visit is not: the doctor wants to see the patient, which says nothing about each item.
APPROVING_STATUSES = ("reviewed", "reviewed_with_changes")


class DoctorItemRejected(ValueError):
    """The doctor's item failed a structural or acute-safety check."""

    def __init__(self, issues: list[str]):
        super().__init__("This action breaks a safety rule: " + "; ".join(issues))
        self.issues = issues


# ---------- Access ----------


def _plan_for(doctor_id: str, action_plan_id: str) -> dict[str, Any]:
    """404 when the plan doesn't exist, 403 when the doctor isn't the patient's assigned doctor."""
    plan = storage.get_action_plan_by_id(action_plan_id)
    if not plan:
        raise ActionPlanNotFound("Action plan not found")
    action_plan_directives.ensure_assigned_doctor(doctor_id, str(plan["user_id"]))
    return plan


# ---------- Queue and detail ----------


def review_queue(doctor_id: str, status: str = "not_reviewed") -> list[dict[str, Any]]:
    """The doctor's patients' latest plans in this review state.

    Urgent first (very high BP, or the doctor's exercise clearance suspended), then high estimated risk, then the
    longest-waiting request.
    """
    patient_ids = appointments.patient_ids_for_doctor(doctor_id)
    plans = storage.plans_for_review(patient_ids, status)
    names = appointments.patient_summaries([str(plan["user_id"]) for plan in plans])
    entries = [_queue_entry(plan, names.get(str(plan["user_id"])) or {}) for plan in plans]
    entries.sort(key=lambda entry: (PRIORITY_ORDER[entry["priority"]], str(entry["requested_at"] or entry["created_at"] or "")))
    return entries


def _queue_entry(plan: dict[str, Any], patient: dict[str, Any]) -> dict[str, Any]:
    metadata = plan.get("generation_metadata") if isinstance(plan.get("generation_metadata"), dict) else {}
    limits = metadata.get("constraints") or {}
    flags = list(plan.get("review_flags") or [])
    urgent = (
        "very_high_blood_pressure" in flags
        or (limits.get("exercise") or {}).get("restricted_reason") == "very_high_blood_pressure"
        or bool((limits.get("doctor") or {}).get("clearance_suspended"))
    )
    priority = "urgent" if urgent else "high_risk" if plan.get("risk_category") == "high" else "routine"
    return {
        "action_plan_id": str(plan["action_plan_id"]),
        "patient_id": str(plan["user_id"]),
        "patient_name": patient.get("full_name") or "Patient",
        "assessment_id": plan.get("assessment_id"),
        "title": plan.get("title"),
        "risk_category": plan.get("risk_category"),
        "priority": priority,
        "review_status": plan.get("review_status") or "not_reviewed",
        "review_flags": flags,
        "modified_since_review": bool(plan.get("modified_since_review")),
        "requested_at": plan.get("review_requested_at"),
        "created_at": plan.get("created_at"),
    }


def plan_detail(doctor_id: str, action_plan_id: str) -> dict[str, Any]:
    plan = _plan_for(doctor_id, action_plan_id)
    return _detail(plan)


def _detail(plan: dict[str, Any]) -> dict[str, Any]:
    patient_id = str(plan["user_id"])
    bundle = storage.get_patient_assessment_with_input(plan["assessment_id"], patient_id) if plan.get("assessment_id") else None
    assessment, assessment_input = bundle or ({}, {})
    drivers = shap_drivers(assessment)
    factors = ordered_factors(assessment, assessment_input) if bundle else []
    patient = appointments.patient_summaries([patient_id]).get(patient_id) or {}
    return {
        "action_plan": _decorate(plan),
        "patient": {"patient_id": patient_id, "full_name": patient.get("full_name") or "Patient"},
        "assessment": {
            key: assessment.get(key)
            for key in ("assessment_id", "risk_score", "risk_category", "confidence_level", "missing_inputs", "assessed_at", "created_at")
        },
        "assessment_input": {key: value for key, value in assessment_input.items() if key not in INPUT_HIDDEN},
        # Flagged factors in plan order, with the model's driver rank where it raised the estimate.
        "risk_factors": [
            {
                "key": factor.key,
                "label": factor.label,
                "detail": factor.detail,
                "driver_rank": drivers[factor.key].rank if factor.key in drivers else None,
            }
            for factor in factors
        ],
        "care_directive": storage.get_care_directive(patient_id),
        "latest_review": storage.latest_plan_review(str(plan["action_plan_id"])),
        "feedback": storage.item_feedback_for_plan(str(plan["action_plan_id"])),
    }


# ---------- Review ----------


def submit_review(doctor_id: str, action_plan_id: str, request: PlanReviewRequest) -> dict[str, Any]:
    """Record the review with a snapshot of the items as approved.

    With an approving status, items the doctor left alone count as "ok". An item that already has feedback on
    this plan (edited, added, or "ok" from an earlier review) is not logged again, so re-reviews don't double-count.
    """
    plan = _plan_for(doctor_id, action_plan_id)
    items = _decorate(plan, with_review=False)["items"]
    touched = {str(row.get("action_item_id")) for row in storage.item_feedback_for_plan(action_plan_id)}
    for item in items if request.status in APPROVING_STATUSES else []:
        if str(item["action_item_id"]) not in touched:
            storage.insert_item_feedback(
                {
                    "action_item_id": item["action_item_id"],
                    "action_plan_id": action_plan_id,
                    "doctor_id": doctor_id,
                    "verdict": "ok",
                    "before_json": _view(item),
                }
            )
    snapshot = [{"action_item_id": str(item["action_item_id"]), "locked": bool(item.get("locked")), **_view(item)} for item in items]
    note = (request.note_to_patient or "").strip() or None
    storage.insert_plan_review(action_plan_id, doctor_id, request.status, note, snapshot)
    storage.set_plan_review_state(action_plan_id, {"review_status": request.status, "modified_since_review": False})
    return _detail(storage.get_action_plan_by_id(action_plan_id) or plan)


# ---------- Item edits ----------


def add_item(doctor_id: str, action_plan_id: str, request: DoctorItemCreate) -> dict[str, Any]:
    plan = _plan_for(doctor_id, action_plan_id)
    if len(plan["items"]) >= MAX_ITEMS:
        raise ActionPlanConflict(f"A plan can have at most {MAX_ITEMS} actions. Remove one first.")
    fields = {**NEW_ITEM_DEFAULTS, **request.model_dump(exclude_unset=True, exclude={"reason_codes", "comment"})}
    after = _doctor_item(fields, helps_with=[])
    _check(after, plan)
    saved = storage.create_action_item(
        action_plan_id, {**{field: after[field] for field in TEXT_FIELDS}, "specific_examples": after["specific_examples"],
                         "status": "not_started", "source": "doctor", "locked": True}
    )
    _save_meta(plan, str(saved["action_item_id"]), after)
    _log(doctor_id, plan, str(saved["action_item_id"]), "added", None, after, request)
    return _detail(storage.get_action_plan_by_id(action_plan_id) or plan)


def edit_item(doctor_id: str, action_plan_id: str, action_item_id: str, request: DoctorItemUpdate) -> dict[str, Any]:
    plan = _plan_for(doctor_id, action_plan_id)
    before = _find(plan, action_item_id)
    changes = request.model_dump(exclude_unset=True, exclude={"reason_codes", "comment"})
    merged = {**{field: before.get(field) for field in (*TEXT_FIELDS, "specific_examples", "pillar", "factor_key")}, **changes}
    if "goal" not in changes:
        merged["goal"] = before.get("goal") or {"target": merged["title"], "sessions_per_week": 1, "suggested_days": []}
    after = _doctor_item(merged, helps_with=list(before.get("helps_with") or []))
    _check(after, plan)
    storage.update_action_item(
        action_plan_id, action_item_id,
        {**{field: after[field] for field in TEXT_FIELDS}, "specific_examples": after["specific_examples"], "source": "doctor", "locked": True},
    )
    _save_meta(plan, action_item_id, after)
    _log(doctor_id, plan, action_item_id, "edited", before, after, request)
    return _detail(storage.get_action_plan_by_id(action_plan_id) or plan)


def remove_item(doctor_id: str, action_plan_id: str, action_item_id: str, reason_codes: list[str], comment: str | None) -> dict[str, Any]:
    plan = _plan_for(doctor_id, action_plan_id)
    before = _find(plan, action_item_id)
    if len(plan["items"]) <= 1:
        raise ActionPlanConflict("A plan needs at least one action. Edit it instead.")
    storage.delete_action_item(action_plan_id, action_item_id)
    metadata = dict(plan.get("generation_metadata") or {})
    item_meta = dict(_item_meta(plan))
    item_meta.pop(action_item_id, None)
    metadata["item_meta"] = item_meta
    metadata.pop("item_sources", None)
    storage.update_action_plan_metadata(action_plan_id, metadata)
    storage.insert_item_feedback(
        {
            "action_item_id": action_item_id,
            "action_plan_id": action_plan_id,
            "doctor_id": doctor_id,
            "verdict": "removed",
            "reason_codes": reason_codes,
            "comment": (comment or "").strip() or None,
            "before_json": _view(before),
        }
    )
    return _detail(storage.get_action_plan_by_id(action_plan_id) or plan)


def _find(plan: dict[str, Any], action_item_id: str) -> dict[str, Any]:
    item = next((item for item in _decorate(plan, with_review=False)["items"] if str(item["action_item_id"]) == action_item_id), None)
    if item is None:
        raise ActionPlanNotFound("Action not found in this plan")
    return item


def _doctor_item(fields: dict[str, Any], helps_with: list[str]) -> dict[str, Any]:
    """The doctor's item: citations cleared (the doctor wrote it), goal tidied, pillar kept as chosen."""
    factor_key = fields.get("factor_key") or "general"
    if factor_key not in FACTOR_PILLARS:
        raise DoctorItemRejected([f'unknown factor_key "{factor_key}"'])
    goal = fields.get("goal") or {"target": fields["title"], "sessions_per_week": 1, "suggested_days": []}
    goal = action_plan_goals.tidy_goal(goal["target"], int(goal.get("sessions_per_week") or 1), list(goal.get("suggested_days") or []))
    item = {field: fields.get(field) if fields.get(field) is not None else NEW_ITEM_DEFAULTS.get(field, "") for field in TEXT_FIELDS}
    item.update(
        specific_examples=[example.strip() for example in fields.get("specific_examples") or [] if example and example.strip()][:4],
        pillar=fields.get("pillar") or "habits",
        factor_key=factor_key,
        goal=goal,
        helps_with=helps_with,
        source="doctor",
        locked=True,
        guideline_sources=[],
    )
    return item


def _check(item: dict[str, Any], plan: dict[str, Any]) -> None:
    """Structural and acute-safety checks only (the AI text checks don't apply to a doctor's own words).

    Rejects empty text and an exercise action (or an activity instruction) while the plan's reading is 180/110 or
    higher. A "Helps with" tag the new text no longer supports is dropped, not an error.
    """
    issues = [f"{label} is empty" for field, label in (("title", "the title"), ("next_step", "the first step"))
              if not str(item.get(field) or "").strip()]
    if not str((item.get("goal") or {}).get("target") or "").strip():
        issues.append("the goal is empty")
    metadata = plan.get("generation_metadata") if isinstance(plan.get("generation_metadata"), dict) else {}
    raw = metadata.get("constraints")
    constraints = PlanConstraints(**raw) if raw else None
    if constraints is not None:
        goal = item["goal"]
        candidate = {**item, "target": goal["target"], "sessions_per_week": goal["sessions_per_week"]}
        checked = action_plan_quality.review_item(candidate, set(), constraints)
        if any(issue.fixable for issue in checked):
            item["helps_with"] = []
        if constraints.exercise.restricted_reason == "very_high_blood_pressure":
            issues += action_plan_quality.describe([issue for issue in checked if issue.code == "exercise_not_allowed"])
    if issues:
        raise DoctorItemRejected(issues)


def _save_meta(plan: dict[str, Any], action_item_id: str, item: dict[str, Any]) -> None:
    metadata = dict(plan.get("generation_metadata") or {})
    item_meta = dict(_item_meta(plan))
    item_meta[action_item_id] = {
        "guideline_sources": [],  # the AI's citations described the old text
        "factor_key": item["factor_key"],
        "pillar": item["pillar"],
        "goal": item["goal"],
        "template_id": None,
        "helps_with": item["helps_with"],
    }
    metadata["item_meta"] = item_meta
    storage.update_action_plan_metadata(str(plan["action_plan_id"]), metadata)


def _log(doctor_id: str, plan: dict[str, Any], action_item_id: str, verdict: str, before: dict[str, Any] | None,
         after: dict[str, Any], request: Any) -> None:
    storage.insert_item_feedback(
        {
            "action_item_id": action_item_id,
            "action_plan_id": str(plan["action_plan_id"]),
            "doctor_id": doctor_id,
            "verdict": verdict,
            "reason_codes": list(request.reason_codes),
            "comment": (request.comment or "").strip() or None,
            "before_json": _view(before) if before else None,
            "after_json": _view(after),
        }
    )


def _view(item: dict[str, Any]) -> dict[str, Any]:
    """The parts of an item a review is about (what the patient sees)."""
    return {field: item.get(field) for field in FEEDBACK_FIELDS}


# ---------- Standing instructions ----------


def get_directive(doctor_id: str, patient_id: str) -> dict[str, Any] | None:
    action_plan_directives.ensure_assigned_doctor(doctor_id, patient_id)
    return storage.get_care_directive(patient_id)


def put_directive(doctor_id: str, patient_id: str, directive: CareDirective) -> dict[str, Any]:
    """Save the patient's instructions as sent. `acknowledged_safety_flags` is exactly the "yes" answers the
    doctor ticked as seen; any other "yes" answer still suspends an exercise clearance."""
    return action_plan_directives.save_directive(doctor_id, patient_id, directive)
