"""A patient's own reminders. Identity comes from the bearer token (services/auth.py), as for action plans.

Clients still send `user_id`; it is accepted only when it matches the signed-in user (403 otherwise). `/process-due`
is for a scheduler, not a patient: it needs REMINDER_PROCESSOR_TOKEN and stays closed until one is configured.
"""

import os
import secrets

from fastapi import APIRouter, Header, HTTPException, Query

from app.models import ReminderRequest, ReminderTestEmailRequest, ReminderUpdateRequest
from app.services.email_service import EmailNotConfiguredError
from app.services import storage
from app.services.auth import Session


router = APIRouter(prefix="/api/reminders", tags=["reminders"])


REMINDER_PROCESSOR_TOKEN = os.getenv("REMINDER_PROCESSOR_TOKEN", "")


@router.post("/process-due")
async def process_due_reminder_emails(
    dry_run: bool = Query(False),
    limit: int = Query(25, ge=1, le=100),
    x_reminder_processor_token: str | None = Header(default=None),
) -> dict:
    if not REMINDER_PROCESSOR_TOKEN:
        raise HTTPException(status_code=503, detail="Reminder processing is not configured.")
    if not secrets.compare_digest((x_reminder_processor_token or "").encode(), REMINDER_PROCESSOR_TOKEN.encode()):
        raise HTTPException(status_code=403, detail="Invalid reminder processor token.")

    result = await storage.process_due_reminder_emails(limit=limit, dry_run=dry_run)
    return {"success": True, **result}


@router.get("/{user_id}")
def list_reminders(user_id: str, actor: Session) -> dict:
    return {"success": True, "items": storage.list_reminders(actor.own_id(user_id))}


@router.post("")
async def create_reminder(request: ReminderRequest, actor: Session) -> dict:
    actor.own_id(request.user_id)
    reminder = await storage.create_reminder(request.model_dump())
    return {"success": True, "reminder": reminder}


@router.post("/{reminder_id}/send-test-email")
async def send_test_reminder_email(
    reminder_id: str,
    request: ReminderTestEmailRequest,
    actor: Session,
    user_id: str | None = Query(None),
) -> dict:
    owner_id = actor.own_id(user_id)
    try:
        result = await storage.send_test_reminder_email(
            reminder_id,
            owner_id,
            to_email=request.to_email,
            recipient_name=request.recipient_name,
        )
    except EmailNotConfiguredError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=502, detail=f"Unable to send reminder email: {error}") from error

    if not result:
        raise HTTPException(status_code=404, detail="Reminder not found.")
    return {"success": True, **result}


@router.patch("/{reminder_id}")
async def update_reminder(
    reminder_id: str,
    request: ReminderUpdateRequest,
    actor: Session,
    user_id: str | None = Query(None),
) -> dict:
    reminder = await storage.update_reminder(reminder_id, actor.own_id(user_id), request.model_dump())
    if not reminder:
        raise HTTPException(status_code=404, detail="Reminder not found.")
    return {"success": True, "reminder": reminder}


@router.delete("/{reminder_id}")
async def delete_reminder(reminder_id: str, actor: Session, user_id: str | None = Query(None)) -> dict:
    deleted = await storage.delete_reminder(reminder_id, actor.own_id(user_id))
    if not deleted:
        raise HTTPException(status_code=404, detail="Reminder not found.")
    return {"success": True}
