from fastapi import APIRouter

from app.schemas import (
    GlobalShapRequest,
    GlobalShapResponse,
    ModelListResponse,
    ModelMetricsListResponse,
    ModelMetricsResponse,
    ModelName,
    ModelScoresResponse,
    NonDomainPredictionRequest,
    NonDomainPredictionResponse,
    NonDomainSimulationRequest,
    NonDomainSimulationResponse,
    RiskPredictionRequest,
    RiskPredictionResponse,
    ScoreCardResponse,
)
from app.services.risk_model import (
    all_model_metrics,
    compute_global_shap,
    get_model_metrics,
    get_score_card,
    list_models,
    predict_risk,
    score_all_models,
)
from app.services.non_domain_model import comparison_table, predict_non_domain_risk, simulate_non_domain_risk


router = APIRouter(tags=["prediction"])


@router.post("/predict", response_model=RiskPredictionResponse)
def predict(request: RiskPredictionRequest) -> RiskPredictionResponse:
    return predict_risk(request)


@router.post("/predict/non-domain", response_model=NonDomainPredictionResponse)
def predict_non_domain(request: NonDomainPredictionRequest) -> NonDomainPredictionResponse:
    return predict_non_domain_risk(request)


@router.post("/predict/non-domain/simulate", response_model=NonDomainSimulationResponse)
def simulate_non_domain(request: NonDomainSimulationRequest) -> NonDomainSimulationResponse:
    return simulate_non_domain_risk(request)


@router.post("/predict/scores", response_model=ModelScoresResponse)
def predict_scores(request: RiskPredictionRequest) -> ModelScoresResponse:
    return score_all_models(request)


@router.post("/explanations/global-shap", response_model=GlobalShapResponse)
def global_shap(request: GlobalShapRequest) -> GlobalShapResponse:
    return compute_global_shap(request.model_name)


@router.get("/models", response_model=ModelListResponse)
def models() -> ModelListResponse:
    return list_models()


@router.get("/models/non-domain/comparison")
def non_domain_model_comparison() -> dict[str, str]:
    return {"table": comparison_table()}


@router.get("/models/fasterrisk/score-card", response_model=ScoreCardResponse)
def score_card() -> ScoreCardResponse:
    return get_score_card()


@router.get("/models/metrics", response_model=ModelMetricsListResponse)
def models_metrics() -> ModelMetricsListResponse:
    return all_model_metrics()


@router.get("/models/{model_name}/metrics", response_model=ModelMetricsResponse)
def model_metrics(model_name: ModelName) -> ModelMetricsResponse:
    return get_model_metrics(model_name)
