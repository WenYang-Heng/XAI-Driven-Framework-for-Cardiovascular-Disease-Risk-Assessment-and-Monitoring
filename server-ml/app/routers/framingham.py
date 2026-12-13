from fastapi import APIRouter, HTTPException

from app.schemas import (
    FraminghamRiskRequest,
    FraminghamRiskResponse,
    FraminghamScenarioResult,
    FraminghamScoreCardResponse,
    FraminghamSimulationRequest,
    FraminghamSimulationResponse,
)
from app.services.framingham_score import get_score_card, predict_framingham_risk


router = APIRouter(prefix="/framingham", tags=["framingham"])


@router.get("/score-card", response_model=FraminghamScoreCardResponse)
def score_card() -> FraminghamScoreCardResponse:
    return get_score_card()


@router.post("/predict", response_model=FraminghamRiskResponse)
def predict(request: FraminghamRiskRequest) -> FraminghamRiskResponse:
    try:
        return predict_framingham_risk(request)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/simulate", response_model=FraminghamSimulationResponse)
def simulate(request: FraminghamSimulationRequest) -> FraminghamSimulationResponse:
    """Score each named input set with the card (baseline, scenario, best achievable, single changes...)."""
    results = []
    for scenario in request.scenarios:
        try:
            result = predict_framingham_risk(scenario.inputs)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=f"{scenario.name}: {error}") from error
        results.append(FraminghamScenarioResult(name=scenario.name, **result.model_dump()))
    return FraminghamSimulationResponse(results=results)
