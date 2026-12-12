"""Clinician review of patients' action plans and per-patient standing instructions (stage 5).

Identity comes from the bearer token and must be a clinician (403 otherwise). Every endpoint also checks the
clinician is the patient's assigned doctor in doctor_patient_assignments (403), and 404s a missing plan or item.
"""

from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from app.models import DoctorItemCreate, DoctorItemUpdate, PlanReviewRequest, ReviewReasonCode
from app.services import action_plan_review_service as reviews
from app.services.action_plan_directives import CareDirective
from app.services.action_plan_review_service import DoctorItemRejected
from app.services.action_plan_service import ActionPlanConflict, ActionPlanNotFound
from app.services.auth import Clinician

router = APIRouter(prefix="/api/clinician", tags=["clinician action plans"])

QueueStatus = Literal["not_reviewed", "reviewed", "reviewed_with_changes", "please_book_visit"]


def _run(action):
    try:
        return action()
    except DoctorItemRejected as error:
        raise HTTPException(422, {"message": str(error), "issues": error.issues}) from error
    except ActionPlanNotFound as error:
        raise HTTPException(404, str(error)) from error
    except ActionPlanConflict as error:
        raise HTTPException(409, str(error)) from error


@router.get("/action-plans")
def review_queue(actor: Clinician, status: QueueStatus = "not_reviewed") -> dict:
    return {"plans": reviews.review_queue(actor.id, status)}


@router.get("/action-plans/{action_plan_id}")
def plan_detail(action_plan_id: str, actor: Clinician) -> dict:
    return _run(lambda: reviews.plan_detail(actor.id, action_plan_id))


@router.post("/action-plans/{action_plan_id}/review")
def submit_review(action_plan_id: str, request: PlanReviewRequest, actor: Clinician) -> dict:
    return _run(lambda: reviews.submit_review(actor.id, action_plan_id, request))


@router.post("/action-plans/{action_plan_id}/items", status_code=201)
def add_item(action_plan_id: str, request: DoctorItemCreate, actor: Clinician) -> dict:
    return _run(lambda: reviews.add_item(actor.id, action_plan_id, request))


@router.patch("/action-plans/{action_plan_id}/items/{action_item_id}")
def edit_item(action_plan_id: str, action_item_id: str, request: DoctorItemUpdate, actor: Clinician) -> dict:
    return _run(lambda: reviews.edit_item(actor.id, action_plan_id, action_item_id, request))


@router.delete("/action-plans/{action_plan_id}/items/{action_item_id}")
def remove_item(
    action_plan_id: str,
    action_item_id: str,
    actor: Clinician,
    reason_codes: list[ReviewReasonCode] = Query(default_factory=list),
    comment: str | None = Query(None, max_length=1000),
) -> dict:
    return _run(lambda: reviews.remove_item(actor.id, action_plan_id, action_item_id, list(reason_codes), comment))


@router.get("/patients/{patient_id}/care-directives")
def get_care_directive(patient_id: str, actor: Clinician) -> dict:
    return {"care_directive": reviews.get_directive(actor.id, patient_id)}


@router.put("/patients/{patient_id}/care-directives")
def put_care_directive(patient_id: str, directive: CareDirective, actor: Clinician) -> dict:
    return {"care_directive": reviews.put_directive(actor.id, patient_id, directive)}
