import asyncio
import os
from typing import Any, get_args

import httpx
from fastapi import HTTPException, UploadFile

from app.features import TEHRAN_MODEL
from app.models import (
    BatchPredictionResponse,
    ClinicalModelName,
    ModelMetricsListResponse,
    ModelMetricsResponse,
    PatientAssessmentPrediction,
    PatientAssessmentRequest,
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


async def get_reference_score() -> dict[str, Any]:
    """The published Framingham score, measured on the same test patients as our models."""
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.get(f"{SERVER_ML_BASE_URL}/models/fasterrisk/score-card")
        response.raise_for_status()
        return response.json()["reference"]


async def get_fairness(model_name: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=120) as client:
        response = await client.get(f"{SERVER_ML_BASE_URL}/monitoring/fairness/{model_name}")
        response.raise_for_status()
        return response.json()


async def compute_drift(records: list[dict[str, Any]], model_name: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(f"{SERVER_ML_BASE_URL}/monitoring/drift", json={"model_name": model_name, "records": records})
        response.raise_for_status()
        return response.json()


async def predict(payload: dict[str, Any]) -> PredictionResponse:
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(f"{SERVER_ML_BASE_URL}/predict", json=payload)
        if response.status_code == 503:
            raise HTTPException(503, "Verified prediction explanations are unavailable. Please retry.")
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


async def score_card_scenarios(scenarios: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Score several named card-input sets in one call (server-ml /framingham/simulate)."""
    body = {"scenarios": [{"name": name, "inputs": inputs} for name, inputs in scenarios.items()]}
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(f"{SERVER_ML_BASE_URL}/framingham/simulate", json=body)
        response.raise_for_status()
        return {result["name"]: result for result in response.json()["results"]}


async def tehran_scenarios(scenarios: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Several named people scored by the Tehran model in one call, without the explanations a single prediction works out."""
    body = {"scenarios": [{"name": name, "inputs": {**inputs, "model_name": TEHRAN_MODEL}} for name, inputs in scenarios.items()]}
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(f"{SERVER_ML_BASE_URL}/predict/scenarios", json=body)
        response.raise_for_status()
        return {result["name"]: result for result in response.json()["results"]}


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


async def predict_context(payload: dict[str, Any]) -> dict[str, Any]:
    """How the estimate compares with a typical person of the same age and sex, its model range and track record."""
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(f"{SERVER_ML_BASE_URL}/predict/context", json=payload)
        response.raise_for_status()
        return response.json()
