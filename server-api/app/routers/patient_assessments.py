"""A patient's own assessments. Identity comes from the bearer token (services/auth.py), as for action plans.

Clients still send `user_id`; it is accepted only when it matches the signed-in user (403 otherwise). `/simulate` needs
no sign-in: it scores the values it is sent, reads no saved record and stores nothing.
"""

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, Query
from pydantic import Discriminator, Tag

from app.models import PatientAssessmentRequest, PatientCheckInRequest, PatientSimulationRequest, PatientSimulationResponse
from app.services import ml_client, patient_model, patient_risk, score_card, simulation_safety, simulator, storage
from app.services.auth import Session


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/patient-assessments", tags=["patient assessments"])

# No fallback formula: a number from a different model would not match the Risk Explorer.
SCORING_UNAVAILABLE = {
    "code": "SCORING_UNAVAILABLE",
    "message": "Your risk estimate can't be worked out right now. Please try again in a few minutes.",
}
NOT_SAVED = {
    "code": "NOT_SAVED",
    "message": "Your check-in couldn't be saved, so there is no new result. Your answers are still here: please try again in a few minutes.",
}
HISTORY_UNAVAILABLE = {
    "code": "HISTORY_UNAVAILABLE",
    "message": "Your saved results can't be loaded right now. Please try again in a few minutes.",
}
OLDER_SCORE = {
    "code": "OLDER_SCORE",
    "message": "This check-in was scored by a model that is no longer used. Please take the risk assessment again.",
}
NO_PERCENTAGE = {
    "code": "NO_PERCENTAGE",
    "message": "This check-in has no percentage, so changes can't be tried on it.",
}
SCENARIO_REJECTED = {
    "code": "INVALID_INPUT",
    "message": "This scenario can't be scored. Please check the values and try again.",
}
OTHER_FORM = {
    "code": "FORM_CHANGED",
    "message": "The questions have changed. Please refresh the page and answer them again.",
}


def _form_of(body: Any) -> str:
    named = body.get("risk_model") if isinstance(body, dict) else getattr(body, "risk_model", None)
    return "tehran" if named else "score_card"


CheckIn = Annotated[
    Annotated[PatientCheckInRequest, Tag("tehran")] | Annotated[PatientAssessmentRequest, Tag("score_card")], Discriminator(_form_of)
]


@router.get("/form")
def get_form() -> dict:
    """Which questions the assessment asks: the ones of the model in use."""
    return {"risk_model": patient_model.in_use()}


@router.post("")
async def create_patient_assessment(request: Annotated[CheckIn, Body()], actor: Session) -> dict:
    actor.own_id(request.user_id)
    tehran = isinstance(request, PatientCheckInRequest)
    if tehran != patient_model.uses_tehran():
        raise HTTPException(status_code=409, detail=OTHER_FORM)
    try:
        prediction = await (patient_risk.predict(request) if tehran else ml_client.predict_score_card_patient_risk(request))
    except Exception as error:
        await storage.log_failed_prediction(actor.id, error, role="GENERAL_USER")
        raise HTTPException(status_code=503, detail=SCORING_UNAVAILABLE) from error
    try:
        assessment_id, assessment_input_id = await storage.save_patient_assessment(
            patient_risk.to_save(request) if tehran else request.model_dump(),
            prediction.model_dump(),
        )
    except Exception as error:  # nothing was saved: a result shown now would be gone after a reload
        logger.error("Patient check-in not saved: %s", type(error).__name__)
        raise HTTPException(status_code=503, detail=NOT_SAVED) from error

    return {
        "success": True,
        "assessment_id": assessment_id,
        "assessment_input_id": assessment_input_id,
        "prediction": prediction.model_dump(),
    }


@router.get("/history/{user_id}")
def list_patient_assessment_history(user_id: str, actor: Session) -> dict:
    actor.own_id(user_id)
    try:
        items = storage.patient_assessment_history(user_id)
    except Exception as error:  # a failed read must not look like an empty history
        raise HTTPException(status_code=503, detail=HISTORY_UNAVAILABLE) from error
    return {"success": True, "items": [score_card.tag_card_version(item) for item in items]}


@router.delete("/{assessment_id}")
async def delete_patient_assessment(assessment_id: str, actor: Session, user_id: str | None = Query(None)) -> dict:
    deleted = await storage.delete_patient_assessment(assessment_id, actor.own_id(user_id))
    if not deleted:
        raise HTTPException(status_code=404, detail="Assessment not found.")
    return {"success": True}


@router.post("/simulate", response_model=PatientSimulationResponse)
async def simulate_patient_assessment(request: PatientSimulationRequest) -> PatientSimulationResponse:
    """Score a what-if scenario against the patient's current inputs. Nothing is saved."""
    if bool(request.baseline.risk_model) != patient_model.uses_tehran():
        raise HTTPException(status_code=409, detail=OLDER_SCORE)
    try:
        result = await simulator.simulate(request)
    except simulator.NoPercentage as error:
        raise HTTPException(status_code=422, detail=NO_PERCENTAGE) from error
    except simulator.ScoringRejected as error:
        raise HTTPException(status_code=422, detail=SCENARIO_REJECTED) from error
    except simulator.ScoringUnavailable as error:
        raise HTTPException(status_code=503, detail=SCORING_UNAVAILABLE) from error
    result.safety_warnings = simulation_safety.assess_scenario(request.baseline, request.scenario, result)
    return result
