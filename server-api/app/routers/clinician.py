from collections.abc import Awaitable, Callable
from typing import Any, Literal

import httpx
from fastapi import APIRouter, HTTPException, Query

from app.models import (
    ArchivePatientRequest,
    AssessmentCreate,
    ClinicalReviewRequest,
    EnteredInErrorRequest,
    ExplainRequest,
    LinkAssessmentRequest,
    MeasurementCreate,
    PatientProfileCreate,
    PatientProfileUpdate,
    QuickAssessmentCreate,
    RestorePatientRequest,
    ReviewStatus,
    RiskLevel,
)
from app.services.auth import Clinician, ClinicianID
from app.services import clinical


router = APIRouter(prefix="/api/clinician", tags=["clinician"])


async def _handle(action: Callable[[], Awaitable[Any] | Any]) -> Any:
    try:
        result = action()
        if isinstance(result, Awaitable):
            result = await result
        return result
    except clinical.NotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except clinical.ConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except clinical.ValidationFailedError as error:
        raise HTTPException(status_code=422, detail=error.errors) from error
    except httpx.HTTPError as error:
        raise HTTPException(status_code=502, detail=f"server-ml request failed: {error}") from error


@router.get("/overview")
async def get_overview(clinician_id: ClinicianID) -> dict:
    return {"success": True, **await _handle(lambda: clinical.overview(clinician_id))}


@router.get("/worklist")
async def get_worklist(clinician_id: ClinicianID) -> dict:
    return {"success": True, **await _handle(lambda: clinical.worklist(clinician_id))}


@router.get("/patients")
async def list_patients(
    clinician_id: ClinicianID,
    q: str | None = Query(None, max_length=100),
    archived: bool = False,
) -> dict:
    return {"success": True, "items": await _handle(lambda: clinical.list_patients(clinician_id, q, archived))}


@router.post("/patients", status_code=201)
async def create_patient(request: PatientProfileCreate, actor: Clinician) -> dict:
    actor.own_id(request.clinician_id)
    patient = await _handle(lambda: clinical.create_patient(request.model_dump(mode="json")))
    return {"success": True, "patient": patient}


@router.get("/patients/{patient_case_id}")
async def get_patient(patient_case_id: str, clinician_id: ClinicianID) -> dict:
    def load() -> dict:
        return {
            "patient": clinical.get_patient(patient_case_id, clinician_id),
            "measurements": clinical.list_measurements(patient_case_id),
            "assessments": clinical.patient_timeline(patient_case_id, clinician_id),
        }

    return {"success": True, **await _handle(load)}


@router.patch("/patients/{patient_case_id}")
async def update_patient(patient_case_id: str, request: PatientProfileUpdate, actor: Clinician) -> dict:
    actor.own_id(request.clinician_id)
    patient = await _handle(lambda: clinical.update_patient(patient_case_id, request.model_dump(mode="json")))
    return {"success": True, "patient": patient}


@router.post("/patients/{patient_case_id}/archive")
async def archive_patient(patient_case_id: str, request: ArchivePatientRequest, actor: Clinician) -> dict:
    actor.own_id(request.clinician_id)
    patient = await _handle(lambda: clinical.archive_patient(patient_case_id, str(request.clinician_id), request.reason))
    return {"success": True, "patient": patient}


@router.post("/patients/{patient_case_id}/restore")
async def restore_patient(patient_case_id: str, request: RestorePatientRequest, actor: Clinician) -> dict:
    actor.own_id(request.clinician_id)
    patient = await _handle(lambda: clinical.restore_patient(patient_case_id, str(request.clinician_id)))
    return {"success": True, "patient": patient}


@router.post("/patients/{patient_case_id}/measurements", status_code=201)
async def add_measurement(patient_case_id: str, request: MeasurementCreate, clinician_id: ClinicianID) -> dict:
    async def save() -> dict | None:
        clinical.get_patient(patient_case_id, clinician_id)
        payload = request.model_dump(mode="json")
        payload["recorded_by"] = clinician_id
        return await clinical.add_measurement(patient_case_id, payload)

    measurement = await _handle(save)
    if measurement is None:
        raise HTTPException(status_code=422, detail=["Enter at least one reading."])
    return {"success": True, "measurement": measurement}


@router.get("/patients/{patient_case_id}/prefill")
async def get_prefill(patient_case_id: str, clinician_id: ClinicianID) -> dict:
    return {"success": True, **await _handle(lambda: clinical.prefill(patient_case_id, clinician_id))}


@router.post("/patients/{patient_case_id}/assessments", status_code=201)
async def create_assessment(patient_case_id: str, request: AssessmentCreate, actor: Clinician) -> dict:
    actor.own_id(request.clinician_id)
    payload = request.model_dump(mode="json", exclude_none=True)
    return {"success": True, **await _handle(lambda: clinical.run_assessment(patient_case_id, payload))}


@router.get("/assessments")
async def list_assessments(
    clinician_id: ClinicianID,
    status: ReviewStatus | Literal["unreviewed"] | None = None,
    risk_level: RiskLevel | None = None,
    patient_case_id: str | None = None,
    unlinked: bool = False,
    limit: int | None = Query(None, ge=1, le=500),
    offset: int = Query(0, ge=0),
    q: str | None = Query(None, max_length=100),
) -> dict:
    items = await _handle(lambda: clinical.list_assessments(clinician_id, status, risk_level, patient_case_id, unlinked, q, limit, offset))
    return {"success": True, "items": items}


@router.post("/assessments", status_code=201)
async def create_quick_assessment(request: QuickAssessmentCreate, actor: Clinician) -> dict:
    actor.own_id(request.clinician_id)
    payload = request.model_dump(mode="json", exclude_none=True)
    return {"success": True, **await _handle(lambda: clinical.run_quick_assessment(payload))}


@router.get("/assessments/{result_id}")
async def get_assessment(result_id: str, clinician_id: ClinicianID) -> dict:
    return {"success": True, "assessment": await _handle(lambda: clinical.get_assessment(result_id, clinician_id))}


@router.put("/assessments/{result_id}/review")
async def review_assessment(result_id: str, request: ClinicalReviewRequest, actor: Clinician) -> dict:
    actor.own_id(request.clinician_id)
    review = await _handle(lambda: clinical.review_assessment(result_id, request.model_dump(mode="json")))
    return {"success": True, "review": review}


@router.post("/assessments/{result_id}/entered-in-error")
async def mark_entered_in_error(result_id: str, request: EnteredInErrorRequest, actor: Clinician) -> dict:
    actor.own_id(request.clinician_id)
    assessment = await _handle(
        lambda: clinical.mark_entered_in_error(result_id, str(request.clinician_id), request.reason)
    )
    return {"success": True, "assessment": assessment}


@router.post("/assessments/{result_id}/link")
async def link_assessment(result_id: str, request: LinkAssessmentRequest, actor: Clinician) -> dict:
    actor.own_id(request.clinician_id)
    assessment = await _handle(
        lambda: clinical.link_assessment(result_id, str(request.clinician_id), str(request.patient_case_id))
    )
    return {"success": True, "assessment": assessment}


@router.get("/assessments/{result_id}/agreement")
async def get_agreement(result_id: str, clinician_id: ClinicianID) -> dict:
    return {"success": True, "agreement": await _handle(lambda: clinical.assessment_agreement(result_id, clinician_id))}


@router.get("/assessments/{result_id}/context")
async def get_context(result_id: str, clinician_id: ClinicianID) -> dict:
    return {"success": True, "context": await _handle(lambda: clinical.assessment_context(result_id, clinician_id))}


@router.post("/assessments/{result_id}/explain")
async def explain_assessment(result_id: str, request: ExplainRequest, actor: Clinician) -> dict:
    actor.own_id(request.clinician_id)
    prediction = await _handle(
        lambda: clinical.explain_with_model(result_id, str(request.clinician_id), request.model_name)
    )
    return {"success": True, "prediction": prediction}

