"""A patient's own action plans. Identity comes from the bearer token (services/auth.py), as for appointments.

Older clients still send `user_id` (query or body); it is accepted only when it matches the signed-in user (403
otherwise), so a client can never read or change another person's plan by sending their id.
"""

import sys

from fastapi import APIRouter, HTTPException, Query

from app.models import ActionPlanGenerateRequest, ActionPlanItemRequest, ActionPlanReviewRequest
from app.services import action_plan_service, ai_usage_limit
from app.services.action_plan_ai_service import plan_generator
from app.services.action_plan_allocation import UNBUILDABLE_MESSAGE, PlanUnbuildable
from app.services.action_plan_service import ActionPlanConflict, ActionPlanForbidden, ActionPlanNotFound
from app.services.auth import Session


router = APIRouter(prefix="/api/action-plans", tags=["action plans"])


@router.get("/assessment/{assessment_id}")
def get_action_plan(assessment_id: str, actor: Session, user_id: str | None = Query(None)) -> dict:
    action_plan = action_plan_service.get_action_plan_for_assessment(
        assessment_id=assessment_id,
        user_id=actor.own_id(user_id),
    )
    if not action_plan:
        raise HTTPException(status_code=404, detail="Action plan not found.")
    return {"action_plan": action_plan}


@router.post("/generate")
async def generate_action_plan(request: ActionPlanGenerateRequest, actor: Session) -> dict:
    user_id = actor.own_id(request.user_id)
    if plan_generator() != "rules":  # the ready-made cards cost nothing
        ai_usage_limit.count_use(user_id, "action_plan")
    try:
        action_plan = await action_plan_service.generate_action_plan(
            assessment_id=request.assessment_id,
            user_id=user_id,
            regenerate=request.regenerate,
            preferences=request.preferences.model_dump() if request.preferences else None,
        )
    except PlanUnbuildable as error:
        # Nothing was saved and the previous plan stays; the reason goes to the log, never to the patient.
        print(f"[action-plan] unbuildable: {error}", file=sys.stderr, flush=True)
        raise HTTPException(status_code=409, detail=UNBUILDABLE_MESSAGE) from error
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Unable to generate action plan: {error}") from error

    return {"action_plan": action_plan}


@router.post("/{action_plan_id}/items/{action_item_id}/swap")
async def swap_action_item(
    action_plan_id: str, action_item_id: str, actor: Session, request: ActionPlanItemRequest | None = None
) -> dict:
    """Replace one action with an AI-written alternative for the same risk factor."""
    user_id = actor.own_id(request.user_id if request else None)
    ai_usage_limit.count_use(user_id, "action_plan")
    try:
        action_plan = await action_plan_service.swap_action_item(action_plan_id, action_item_id, user_id)
    except ActionPlanNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ActionPlanForbidden as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ActionPlanConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    return {"action_plan": action_plan}


@router.delete("/{action_plan_id}/items/{action_item_id}")
def remove_action_item(action_plan_id: str, action_item_id: str, actor: Session, user_id: str | None = Query(None)) -> dict:
    try:
        action_plan = action_plan_service.remove_action_item(action_plan_id, action_item_id, actor.own_id(user_id))
    except ActionPlanNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ActionPlanForbidden as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ActionPlanConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return {"action_plan": action_plan}


@router.post("/{action_plan_id}/request-review")
def request_review(action_plan_id: str, actor: Session, request: ActionPlanReviewRequest | None = None) -> dict:
    """"Ask my doctor to review": queues the plan for the patient's doctor. Without one, `doctor_id` is their choice. Idempotent."""
    doctor_id = str(request.doctor_id) if request and request.doctor_id else None
    try:
        action_plan = action_plan_service.request_review(action_plan_id, actor.id, doctor_id)
    except ActionPlanNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ActionPlanConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return {"action_plan": action_plan}
