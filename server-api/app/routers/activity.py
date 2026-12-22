from typing import Literal

from fastapi import APIRouter

from app.services import storage
from app.services.auth import Session


router = APIRouter(prefix="/api/activity", tags=["activity"])


@router.post("/{event}")
async def record_sign_in_event(event: Literal["login", "logout"], actor: Session) -> dict:
    """Supabase handles sign-in, so the browser reports it here. The user comes from the token, never the request."""
    await storage.ensure_user_profile(actor.id, default_role=actor.role)
    await storage.log_activity(actor.id, f"USER_{event.upper()}")
    return {"success": True}
