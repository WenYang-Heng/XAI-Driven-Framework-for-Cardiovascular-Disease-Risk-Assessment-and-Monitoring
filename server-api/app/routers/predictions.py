import httpx
from fastapi import APIRouter, HTTPException

from app.features import coerce_features
from app.models import DomainExpertFeedbackRequest, PredictionRequest
from app.services.auth import Clinician
from app.services import clinical, ml_client, storage


router = APIRouter(prefix="/api/predictions", tags=["predictions"])


@router.post("")
async def create_prediction(request: PredictionRequest, actor: Clinician) -> dict:
    features = coerce_features(request.model_dump(mode="json"), request.model_name)
    ml_payload = {**features, "model_name": request.model_name}
    request_payload = {
        **ml_payload,
        **request.model_dump(mode="json", include={"patient_reference_id", "assessment_date", "visit_label"}),
        "user_id": actor.own_id(request.user_id),
    }

    try:
        try:
            prediction = await ml_client.predict(ml_payload)
        except (httpx.HTTPError, HTTPException) as error:
            await storage.log_failed_prediction(actor.id, error)
            raise
        prediction_payload = prediction.model_dump(mode="json")
        request_id, result_id, patient_case_id, patient_reference_id = await storage.save_prediction(request_payload, prediction_payload)
    except httpx.HTTPError as error:
        raise HTTPException(status_code=502, detail=f"server-ml request failed: {error}") from error

    return {
        "success": True,
        "request_id": request_id,
        "result_id": result_id,
        "patient_case_id": patient_case_id,
        "patient_reference_id": patient_reference_id,
        "prediction": prediction.model_dump(mode="json"),
    }


@router.post("/{result_id}/feedback")
async def create_feedback(result_id: str, request: DomainExpertFeedbackRequest, actor: Clinician) -> dict:
    actor.own_id(request.expert_id)
    clinical.get_assessment(result_id, actor.id)
    feedback = await storage.save_feedback(result_id, request.model_dump(mode="json"))
    return {"success": True, "feedback": feedback}


@router.get("/{result_id}/feedback")
def get_feedback(result_id: str, actor: Clinician) -> dict:
    clinical.get_assessment(result_id, actor.id)
    return {"success": True, "items": storage.feedback_for_result(result_id)}


