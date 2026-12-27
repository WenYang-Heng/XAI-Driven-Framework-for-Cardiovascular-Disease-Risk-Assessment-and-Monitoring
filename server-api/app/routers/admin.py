from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from app.models import ActivityLogResponse, ClinicalModelName, DefaultModelRequest, MonitoringReportRequest
from app.services import clinical, monitoring
from app.services.auth import Admin


router = APIRouter(prefix="/api/admin", tags=["admin"])

Days = Query(30, ge=1, le=365, description="Days to include, counting today")


async def _or_503(section):
    try:
        return {"success": True, **await section}
    except monitoring.Unavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@router.get("/overview")
def get_overview(actor: Admin, days: int = Days) -> dict:
    return {"success": True, **monitoring.overview(days)}


@router.get("/ai-assistant")
def get_ai_assistant(actor: Admin, days: int = Days) -> dict:
    return {"success": True, **monitoring.ai_assistant(days)}


@router.get("/performance")
async def get_performance(actor: Admin) -> dict:
    return await _or_503(monitoring.performance())


@router.get("/fairness")
async def get_fairness(actor: Admin, model_name: ClinicalModelName | None = None) -> dict:
    return await _or_503(monitoring.fairness(model_name))


@router.get("/drift")
async def get_drift(actor: Admin, days: int = Days) -> dict:
    return await _or_503(monitoring.drift(days))


@router.get("/activity-logs", response_model=ActivityLogResponse)
def get_activity_logs(
    actor: Admin,
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    search: str = Query("", max_length=100),
    sort_order: Literal["asc", "desc"] = "desc",
    category: Literal["sign_in", "assessment", "patient", "plan", "batch", "admin", "other"] | None = None,
    status: Literal["success", "failed"] | None = None,
    days: int | None = Query(None, ge=1, le=365),
) -> dict:
    return {"success": True, **monitoring.activity_logs(page, page_size, search, sort_order, category, status, days)}


@router.post("/reports")
async def create_report(request: MonitoringReportRequest, actor: Admin) -> dict:
    return {"success": True, **await monitoring.report(request.days, actor.id)}


@router.get("/models")
def get_models() -> dict:
    return {"success": True, "items": clinical.list_models(), "default_model": clinical.default_model_name()}


@router.put("/models/default")
async def set_default_model(request: DefaultModelRequest, actor: Admin) -> dict:
    admin_id = actor.own_id(request.admin_id)
    try:
        model = await clinical.set_default_model(request.model_name, admin_id)
    except clinical.NotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return {"success": True, "model": model}
