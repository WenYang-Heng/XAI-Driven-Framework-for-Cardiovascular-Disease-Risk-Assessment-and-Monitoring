from fastapi import APIRouter, HTTPException

from app.schemas import (
    EstimateContext,
    GlobalShapRequest,
    GlobalShapResponse,
    ModelListResponse,
    ModelMetricsListResponse,
    ModelMetricsResponse,
    ModelName,
    RiskPredictionRequest,
    RiskPredictionResponse,
    ScenariosRequest,
    ScenariosResponse,
    ScoreCardResponse,
)
from app.services.estimate_context import get_estimate_context
from app.services.risk_model import (
    ExplanationError,
    all_model_metrics,
    compute_global_shap,
    get_model_metrics,
    get_score_card,
    list_models,
    predict_risk,
    score_scenario,
)


router = APIRouter(tags=["prediction"])


@router.post("/predict", response_model=RiskPredictionResponse)
def predict(request: RiskPredictionRequest) -> RiskPredictionResponse:
    try:
        return predict_risk(request)
    except ExplanationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@router.post("/predict/context", response_model=EstimateContext)
def predict_context(request: RiskPredictionRequest) -> EstimateContext:
    return get_estimate_context(request)


@router.post("/predict/scenarios", response_model=ScenariosResponse)
def predict_scenarios(request: ScenariosRequest) -> ScenariosResponse:
    """The same estimate as /predict for several what-ifs, without the explanations."""
    return ScenariosResponse(results=[score_scenario(scenario.name, scenario.inputs) for scenario in request.scenarios])


@router.post("/explanations/global-shap", response_model=GlobalShapResponse)
def global_shap(request: GlobalShapRequest) -> GlobalShapResponse:
    return compute_global_shap(request.model_name)


@router.get("/models", response_model=ModelListResponse)
def models() -> ModelListResponse:
    return list_models()


@router.get("/models/fasterrisk/score-card", response_model=ScoreCardResponse)
def score_card() -> ScoreCardResponse:
    return get_score_card()


@router.get("/models/metrics", response_model=ModelMetricsListResponse)
def models_metrics() -> ModelMetricsListResponse:
    return all_model_metrics()


@router.get("/models/{model_name}/metrics", response_model=ModelMetricsResponse)
def model_metrics(model_name: ModelName) -> ModelMetricsResponse:
    return get_model_metrics(model_name)
