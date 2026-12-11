import asyncio
import os
from typing import Any, get_args

import httpx
from fastapi import UploadFile

from app.models import (
    BatchPredictionResponse,
    ClinicalModelName,
    ModelMetricsListResponse,
    ModelMetricsResponse,
    PatientAssessmentPrediction,
    PatientAssessmentRequest,
    PatientSimulationRequest,
    PatientSimulationResponse,
    PredictionResponse,
)
from app.services import score_card


SERVER_ML_BASE_URL = os.getenv("SERVER_ML_BASE_URL", "http://localhost:8001").rstrip("/")


async def list_models() -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(f"{SERVER_ML_BASE_URL}/models")
        response.raise_for_status()
        data = response.json()
        return data.get("models", [])


async def get_model_metrics(model_name: str) -> ModelMetricsResponse:
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.get(f"{SERVER_ML_BASE_URL}/models/{model_name}/metrics")
        response.raise_for_status()
        return ModelMetricsResponse(**response.json())


async def get_all_model_metrics() -> ModelMetricsListResponse:
    # Only the models the app runs: server-ml's own list also has the retired score card, kept there as a benchmark.
    metrics = await asyncio.gather(*(get_model_metrics(name) for name in get_args(ClinicalModelName)))
    return ModelMetricsListResponse(metrics=list(metrics))


async def predict(payload: dict[str, Any]) -> PredictionResponse:
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(f"{SERVER_ML_BASE_URL}/predict", json=payload)
        response.raise_for_status()
        return PredictionResponse(**response.json())


async def predict_score_card_patient_risk(request: PatientAssessmentRequest) -> PatientAssessmentPrediction:
    """Score a patient assessment with the Framingham FasterRisk card."""
    payload, missing = score_card.card_inputs(request)
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(f"{SERVER_ML_BASE_URL}/framingham/predict", json=payload)
        response.raise_for_status()
        card_result = response.json()
    return score_card.build_prediction(request, card_result, missing)


async def simulate_non_domain_patient_risk(request: PatientSimulationRequest) -> PatientSimulationResponse:
    baseline_payload, _, _ = _non_domain_payload(request.baseline)
    scenario_payload, _, locally_missing = _non_domain_payload(request.scenario)
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            f"{SERVER_ML_BASE_URL}/predict/non-domain/simulate",
            json={"baseline": baseline_payload, "scenario": scenario_payload},
        )
        response.raise_for_status()
        data = response.json()

    missing_inputs = sorted(set(data.get("missing_inputs", []) + locally_missing))
    confidence_level = data.get("confidence_level", "medium")
    if len(missing_inputs) >= 3:
        confidence_level = "low"
    elif missing_inputs and confidence_level == "high":
        confidence_level = "medium"

    return PatientSimulationResponse(
        prediction_source="ml_model",
        baseline=data["baseline"],
        scenario=data["scenario"],
        risk_change=data["risk_change"],
        changes=data.get("changes", []),
        pathway=data.get("pathway", []),
        contributions=data.get("contributions", []),
        contribution_method=data.get("contribution_method"),
        risk_thresholds=data.get("risk_thresholds", {}),
        model_name=data.get("model_name"),
        scenario_top_factors=(data.get("scenario_explanation") or {}).get("top_factors", []),
        confidence_level=confidence_level,
        missing_inputs=missing_inputs,
        disclaimer=data.get("disclaimer", "Projected scenarios are estimates, not a medical diagnosis."),
    )


def _non_domain_payload(request: PatientAssessmentRequest) -> tuple[dict[str, Any], dict[str, float | None], list[str]]:
    estimated: dict[str, float | None] = {}
    missing: list[str] = []
    if request.height_cm is None:
        raise ValueError("height_cm is required for the non-domain ML model")
    if request.weight is None:
        raise ValueError("weight is required for the non-domain ML model")

    systolic_bp = request.systolic_bp
    if systolic_bp is None and request.bp_category:
        systolic_bp = _bp_category_value(request.bp_category)
        estimated["systolic_bp"] = systolic_bp
        missing.append("blood_pressure")
    if systolic_bp is None:
        raise ValueError("blood pressure is required for the non-domain ML model")

    diastolic_bp = request.diastolic_bp
    if diastolic_bp is None:
        diastolic_bp = max(40.0, min(140.0, systolic_bp * 0.65))
        estimated["diastolic_bp"] = round(diastolic_bp, 1)
        missing.append("diastolic_bp")

    return (
        {
            "age": request.age,
            "sex": request.sex,
            "height_cm": request.height_cm,
            "weight_kg": request.weight,
            "systolic_bp": systolic_bp,
            "diastolic_bp": diastolic_bp,
            "cholesterol_category": _cholesterol_category(request),
            "glucose_category": _glucose_category(request),
            "smoking_status": "yes" if request.smoking_status == "yes" else "no",
            "physical_activity": "no" if request.activity_level == "low" else "yes",
            "alcohol_intake": request.alcohol_intake,
        },
        estimated,
        missing,
    )


def _bp_category_value(category: str) -> float:
    return {
        "normal": 115.0,
        "above_normal": 135.0,
        "well_above_normal": 155.0,
    }[category]


def _cholesterol_category(request: PatientAssessmentRequest) -> str:
    if request.cholesterol_input_type == "exact" and request.total_cholesterol is not None:
        if request.total_cholesterol >= 240:
            return "well_above_normal"
        if request.total_cholesterol >= 200:
            return "above_normal"
        return "normal"
    if request.cholesterol_input_type == "category" and request.cholesterol_category:
        return request.cholesterol_category
    return "unknown"


def _glucose_category(request: PatientAssessmentRequest) -> str:
    if request.glucose_category != "unknown":
        return request.glucose_category
    return {
        "no": "normal",
        "prediabetes": "above_normal",
        "yes": "well_above_normal",
        "unsure": "unknown",
    }[request.diabetes_history]


async def predict_batch(file: UploadFile, model_name: str) -> BatchPredictionResponse:
    content = await file.read()
    await file.seek(0)
    files = {"file": (file.filename or "upload.csv", content, file.content_type or "application/octet-stream")}
    data = {"model_name": model_name}

    async with httpx.AsyncClient(timeout=120) as client:
        response = await client.post(f"{SERVER_ML_BASE_URL}/predict/batch", data=data, files=files)
        response.raise_for_status()
        return BatchPredictionResponse(**response.json())


async def predict_batch_bytes(
    content: bytes,
    file_name: str,
    content_type: str,
    model_name: str,
) -> BatchPredictionResponse:
    files = {"file": (file_name or "upload.csv", content, content_type or "application/octet-stream")}
    data = {"model_name": model_name}

    async with httpx.AsyncClient(timeout=120) as client:
        response = await client.post(f"{SERVER_ML_BASE_URL}/predict/batch", data=data, files=files)
        response.raise_for_status()
        return BatchPredictionResponse(**response.json())


async def predict_scores(features: dict[str, Any]) -> list[dict[str, Any]]:
    """Risk score from every model (no XAI), used for the model-agreement signal."""
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(f"{SERVER_ML_BASE_URL}/predict/scores", json=features)
        response.raise_for_status()
        return response.json().get("scores", [])
