from fastapi import APIRouter

from app.services.auth import Clinician
from app.services import storage


router = APIRouter(prefix="/api/history", tags=["history"])


@router.get("/predictions/{user_id}")
def get_prediction_history(user_id: str, actor: Clinician) -> dict:
    return {"success": True, "items": storage.prediction_history(actor.own_id(user_id))}
