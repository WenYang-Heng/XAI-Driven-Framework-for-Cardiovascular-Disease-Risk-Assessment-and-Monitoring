"""Doctor-patient appointments. Identity always comes from the bearer token (services/auth.py), never the URL or body.

Errors use the codes in frontend/src/lib/appointments/errors.ts:
  {"success": false, "code": "SLOT_TAKEN", "message": "...", "detail": "..."}
  SLOT_TAKEN 409 · CANCEL_TOO_LATE 400 · NOT_FOUND 404 · NOT_ALLOWED 403 · INVALID_INPUT 422
Request-body validation errors and role checks on this router use the same shape.
"""

from collections.abc import Callable, Coroutine
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import AwareDatetime

from app.models import (
    AppointmentBookRequest,
    AppointmentCancelRequest,
    AppointmentRescheduleRequest,
    AppointmentUpdateRequest,
    AvailabilityExceptionInput,
    AvailabilityPreviewRequest,
    AvailabilitySaveRequest,
    DoctorProfileUpdateRequest,
)
from app.services import appointments
from app.services.appointments import AppointmentError
from app.services.auth import Clinician, Session

STATUS_CODES = {"SLOT_TAKEN": 409, "CANCEL_TOO_LATE": 400, "NOT_FOUND": 404, "NOT_ALLOWED": 403, "INVALID_INPUT": 422}


def _error(code: str, message: str, status: int | None = None) -> JSONResponse:
    return JSONResponse(
        {"success": False, "code": code, "message": message, "detail": message},
        status_code=status or STATUS_CODES[code],
    )


def _validation_message(error: RequestValidationError) -> str:
    first = error.errors()[0] if error.errors() else {}
    field = ".".join(str(part) for part in first.get("loc", ())[1:])
    message = str(first.get("msg", "Check the details and try again.")).removeprefix("Value error, ")
    return f"{field}: {message}" if field else message


class AppointmentRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def route(request: Request) -> Response:
            try:
                return await handler(request)
            except AppointmentError as error:
                return _error(error.code, error.message)
            except RequestValidationError as error:
                return _error("INVALID_INPUT", _validation_message(error))
            except HTTPException as error:
                if error.status_code == 403:  # wrong role, e.g. a patient calling a clinician endpoint
                    return _error("NOT_ALLOWED", str(error.detail))
                raise

        return route


router = APIRouter(prefix="/api/appointments", tags=["appointments"], route_class=AppointmentRoute)


# ---------- Patient ----------


@router.get("/me/doctor")
def get_my_doctor(actor: Session) -> dict:
    return {"success": True, **appointments.my_doctor(actor.id)}


@router.get("/me/doctors")
def list_doctors_to_choose(actor: Session) -> dict:
    return {"success": True, "items": appointments.doctors_to_choose(actor.id)}


@router.get("/me/availability")
def get_my_availability(
    actor: Session,
    range_from: AwareDatetime = Query(..., alias="from"),
    range_to: AwareDatetime = Query(..., alias="to"),
    tz: str | None = Query(None, max_length=64),
    doctor_id: UUID | None = Query(None),
) -> dict:
    chosen_id = str(doctor_id) if doctor_id else None
    return {"success": True, **appointments.availability(actor.id, range_from, range_to, tz, chosen_id)}


@router.get("/me/appointments")
def list_my_appointments(actor: Session, scope: Literal["upcoming", "past"] = Query("upcoming")) -> dict:
    return {"success": True, "items": appointments.list_my_appointments(actor.id, scope)}


@router.post("")
def book_appointment(request: AppointmentBookRequest, actor: Session) -> dict:
    return {"success": True, **appointments.book(actor.id, {**request.model_dump(), "doctor_id": str(request.doctor_id) if request.doctor_id else None})}


@router.post("/{appointment_id}/cancel")
def cancel_appointment(appointment_id: UUID, request: AppointmentCancelRequest, actor: Session) -> dict:
    return {"success": True, "appointment": appointments.cancel(actor.id, str(appointment_id), request.reason)}


@router.post("/{appointment_id}/reschedule")
def reschedule_appointment(appointment_id: UUID, request: AppointmentRescheduleRequest, actor: Session) -> dict:
    result = appointments.reschedule(actor.id, str(appointment_id), request.starts_at, request.timezone)
    return {"success": True, **result}


# ---------- Clinician ----------


@router.get("/doctor/schedule")
def get_doctor_schedule(
    actor: Clinician,
    range_from: AwareDatetime = Query(..., alias="from"),
    range_to: AwareDatetime = Query(..., alias="to"),
) -> dict:
    return {"success": True, **appointments.doctor_schedule(actor.id, range_from, range_to)}


@router.patch("/{appointment_id}")
def update_appointment(appointment_id: UUID, request: AppointmentUpdateRequest, actor: Clinician) -> dict:
    update = request.model_dump(exclude_unset=True)
    return {"success": True, "appointment": appointments.update_appointment(actor.id, str(appointment_id), update)}


@router.put("/doctor/profile")
def update_doctor_profile(request: DoctorProfileUpdateRequest, actor: Clinician) -> dict:
    return {"success": True, "doctor": appointments.update_doctor_profile(actor.id, request.model_dump())}


@router.put("/doctor/availability")
def save_availability(request: AvailabilitySaveRequest, actor: Clinician) -> dict:
    body = request.model_dump()
    return {"success": True, **appointments.save_availability(actor.id, body["settings"], body["rules"])}


@router.post("/doctor/availability/preview")
def preview_availability(request: AvailabilityPreviewRequest, actor: Clinician) -> dict:
    body = request.model_dump()
    return {"success": True, "items": appointments.preview_availability_change(actor.id, body["rules"], body["exceptions"])}


@router.post("/doctor/exceptions")
def add_exception(request: AvailabilityExceptionInput, actor: Clinician) -> dict:
    return {"success": True, "exception": appointments.add_exception(actor.id, request.model_dump())}


@router.delete("/doctor/exceptions/{exception_id}")
def remove_exception(exception_id: UUID, actor: Clinician) -> dict:
    appointments.remove_exception(actor.id, str(exception_id))
    return {"success": True}

