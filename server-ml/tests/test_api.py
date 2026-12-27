import io

import pandas as pd
from fastapi.testclient import TestClient

from app.main import app
from app.schemas import (
    BatchPredictionResponse,
    BatchPredictionRowResult,
    BatchPredictionSummary,
    DatasetSummary,
    FeatureContribution,
    GlobalShapFeatureImportance,
    GlobalShapResponse,
    LimeExplanation,
    ModelInfo,
    ModelListResponse,
    ModelMetricsResponse,
    RiskPredictionResponse,
    ShapExplanation,
    XaiExplanation,
)


client = TestClient(app)


def test_health_returns_ok():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "server-ml"}


def test_dataset_summary_returns_metadata(monkeypatch):
    from app.routers import dataset

    monkeypatch.setattr(
        dataset,
        "get_dataset_summary",
        lambda: DatasetSummary(
            dataset_name="Framingham Heart Study",
            input_features=["age"],
            target="ten_year_cvd",
            rows=4240,
            positive_rate=0.152,
            missing_values={"glucose": 388},
        ),
    )

    response = client.get("/dataset/summary")

    assert response.status_code == 200
    assert response.json()["rows"] == 4240


def test_models_returns_four_models(monkeypatch):
    from app.routers import predict

    monkeypatch.setattr(
        predict,
        "list_models",
        lambda: ModelListResponse(
            models=[
                ModelInfo(name="xgboost", display_name="XGBoost", description=""),
                ModelInfo(name="random_forest", display_name="Random Forest", description=""),
                ModelInfo(name="neural_network", display_name="Neural Network", description=""),
                ModelInfo(name="logistic_regression", display_name="Logistic Regression", description=""),
            ]
        ),
    )

    response = client.get("/models")

    assert response.status_code == 200
    assert len(response.json()["models"]) == 4


def test_predict_returns_risk_score(monkeypatch):
    from app.routers import predict

    monkeypatch.setattr(
        predict,
        "predict_risk",
        lambda request: RiskPredictionResponse(
            model_name=request.model_name,
            risk_score=0.68,
            predicted_class=1,
            risk_level="moderate",
            explanation=["Rule-based explanation."],
            model_version="uci-heart-logistic_regression",
            xai=_xai_payload(0.68),
        ),
    )

    response = client.post("/predict", json=_prediction_payload())

    assert response.status_code == 200
    assert response.json()["risk_score"] == 0.68
    assert response.json()["predicted_class"] == 1
    assert len(response.json()["xai"]["shap"]["contributions"]) == 14
    assert len(response.json()["xai"]["lime"]["contributions"]) == 14
    assert response.json()["xai"]["summary"]


def test_model_metrics_returns_metrics(monkeypatch):
    from app.routers import predict

    monkeypatch.setattr(
        predict,
        "get_model_metrics",
        lambda model_name: ModelMetricsResponse(
            model_name=model_name,
            evaluated_on="100 made-up people",
            accuracy=0.85,
            precision=0.84,
            sensitivity_recall=0.83,
            specificity=0.86,
            f1_score=0.835,
            auc_roc=0.88,
            brier_score=0.12,
            decision_threshold=0.2,
            confusion_matrix={
                "true_negative": 20,
                "false_positive": 5,
                "false_negative": 4,
                "true_positive": 25,
            },
        ),
    )

    response = client.get("/models/logistic_regression/metrics")

    assert response.status_code == 200
    assert response.json()["accuracy"] == 0.85


def test_global_shap_returns_ranked_feature_importance(monkeypatch):
    from app.routers import predict

    monkeypatch.setattr(
        predict,
        "compute_global_shap",
        lambda model_name: GlobalShapResponse(
            model_name=model_name,
            dataset_name="Framingham Heart Study",
            samples_explained=297,
            explainer_type="TreeExplainer",
            feature_importance=[
                GlobalShapFeatureImportance(
                    feature="sys_bp",
                    display_name="Systolic Blood Pressure",
                    mean_abs_shap=0.21,
                    rank=1,
                ),
                GlobalShapFeatureImportance(
                    feature="age",
                    display_name="Age",
                    mean_abs_shap=0.11,
                    rank=2,
                ),
                *[
                    GlobalShapFeatureImportance(
                        feature=f"feature_{index}",
                        display_name=f"Feature {index}",
                        mean_abs_shap=round(0.1 - index * 0.001, 6),
                        rank=index + 3,
                    )
                    for index in range(11)
                ],
            ],
            beeswarm_data=None,
            dependence_data=None,
            summary_text="The model is most influenced by ST Depression.",
            generation_status="completed",
            error_message=None,
        ),
    )

    response = client.post("/explanations/global-shap", json={"model_name": "random_forest"})

    assert response.status_code == 200
    payload = response.json()
    values = [item["mean_abs_shap"] for item in payload["feature_importance"]]
    ranks = [item["rank"] for item in payload["feature_importance"]]

    assert payload["generation_status"] == "completed"
    assert payload["samples_explained"] == 297
    assert payload["beeswarm_data"] is None
    assert payload["dependence_data"] is None
    assert len(payload["feature_importance"]) == 13
    assert values == sorted(values, reverse=True)
    assert ranks == list(range(1, 14))


def test_global_shap_supports_neural_network_kernel_explainer(monkeypatch):
    from app.routers import predict

    monkeypatch.setattr(
        predict,
        "compute_global_shap",
        lambda model_name: GlobalShapResponse(
            model_name=model_name,
            dataset_name="Framingham Heart Study",
            samples_explained=297,
            explainer_type="KernelExplainer",
            feature_importance=[
                GlobalShapFeatureImportance(
                    feature="sys_bp",
                    display_name="Systolic Blood Pressure",
                    mean_abs_shap=0.21,
                    rank=1,
                )
            ],
            beeswarm_data=None,
            dependence_data=None,
            summary_text="The model is most influenced by ST Depression.",
            generation_status="completed",
            error_message=None,
        ),
    )

    response = client.post("/explanations/global-shap", json={"model_name": "neural_network"})

    assert response.status_code == 200
    assert response.json()["generation_status"] == "completed"
    assert response.json()["explainer_type"] == "KernelExplainer"
    assert response.json()["feature_importance"][0]["rank"] == 1


def test_batch_rejects_unsupported_file_type():
    response = client.post(
        "/predict/batch",
        data={"model_name": "random_forest"},
        files={"file": ("upload.txt", b"bad", "text/plain")},
    )

    assert response.status_code == 400


def test_batch_handles_valid_csv(monkeypatch):
    from app.routers import batch

    monkeypatch.setattr(
        batch,
        "predict_batch",
        lambda df, model_name: BatchPredictionResponse(
            model_name=model_name,
            summary=BatchPredictionSummary(total_rows=1, successful_rows=1, failed_rows=0),
            results=[
                BatchPredictionRowResult(
                    row_number=1,
                    risk_score=0.72,
                    predicted_class=1,
                    risk_level="high",
                    explanation=["Rule-based explanation."],
                    xai=_xai_payload(0.72),
                    model_version="uci-heart-random_forest",
                    status="success",
                )
            ],
        ),
    )

    response = client.post(
        "/predict/batch",
        data={"model_name": "random_forest"},
        files={"file": ("upload.csv", _csv_bytes(), "text/csv")},
    )

    assert response.status_code == 200
    assert response.json()["summary"]["successful_rows"] == 1
    assert len(response.json()["results"][0]["xai"]["shap"]["contributions"]) == 14


def test_batch_returns_failed_row_for_invalid_values(monkeypatch):
    from app.routers import batch

    monkeypatch.setattr(
        batch,
        "predict_batch",
        lambda df, model_name: BatchPredictionResponse(
            model_name=model_name,
            summary=BatchPredictionSummary(total_rows=1, successful_rows=0, failed_rows=1),
            results=[
                BatchPredictionRowResult(
                    row_number=1,
                    status="failed",
                    error_message="age must be greater than or equal to 18",
                )
            ],
        ),
    )

    response = client.post(
        "/predict/batch",
        data={"model_name": "random_forest"},
        files={"file": ("upload.csv", _csv_bytes(age=-1), "text/csv")},
    )

    assert response.status_code == 200
    assert response.json()["results"][0]["status"] == "failed"


def _prediction_payload() -> dict:
    return {
        "model_name": "logistic_regression",
        "sex": 1,
        "age": 55,
        "current_smoker": 1,
        "cigs_per_day": 10,
        "bp_meds": 0,
        "prevalent_stroke": 0,
        "prevalent_hyp": 1,
        "diabetes": 0,
        "tot_chol": 240,
        "sys_bp": 145,
        "dia_bp": 90,
        "bmi": 27.5,
        "heart_rate": 75,
        "glucose": 85,
    }


def _csv_bytes(age: int = 55) -> bytes:
    data = pd.DataFrame([{**_prediction_payload(), "age": age}]).drop(columns=["model_name"])
    buffer = io.StringIO()
    data.to_csv(buffer, index=False)
    return buffer.getvalue().encode()


def _xai_payload(final_value: float) -> XaiExplanation:
    contributions = [
        FeatureContribution(feature=feature, value=0.0)
        for feature in [
            "sex",
            "age",
            "current_smoker",
            "cigs_per_day",
            "bp_meds",
            "prevalent_stroke",
            "prevalent_hyp",
            "diabetes",
            "tot_chol",
            "sys_bp",
            "dia_bp",
            "bmi",
            "heart_rate",
            "glucose",
        ]
    ]
    return XaiExplanation(
        shap=ShapExplanation(base_value=0.5, final_value=final_value, contributions=contributions),
        lime=LimeExplanation(contributions=contributions),
        summary=["Rule-based XAI summary."],
    )


def test_framingham_dataset_loads_expected_shape():
    from app.services.dataset import FEATURE_COLUMNS, load_heart_disease_data

    X, y = load_heart_disease_data()

    assert list(X.columns) == FEATURE_COLUMNS
    assert len(X) == 3730  # 4,240 rows minus missing values (489) and previous strokes (21 more)
    assert not X.isna().any().any()
    assert set(y.unique()) == {0, 1}
    assert int(y.sum()) == 334  # first CVD events within 10 years
    assert not X["prevalent_stroke"].any()  # people with a previous stroke are not in the training data


def test_score_bands_match_the_cards_risk_table():
    """Low < 10%, moderate 10-20%, high >= 20%: the point ranges must follow the trained card."""
    from app.services.risk_model import MODERATE_RISK_THRESHOLD, HIGH_RISK_THRESHOLD, get_model
    from app.services.score_card import score_band

    card = get_model("fasterrisk")
    for points in card.score_range():
        risk = float(card.points_to_risk(points))
        expected = "high" if risk >= HIGH_RISK_THRESHOLD else "moderate" if risk >= MODERATE_RISK_THRESHOLD else "low"
        assert score_band(points) == expected, f"{points} points = {risk:.1%}"


def test_explanation_says_the_estimate_does_not_apply_after_a_stroke():
    from app.schemas import RiskPredictionRequest
    from app.services.risk_model import _build_explanation

    explanation = _build_explanation(RiskPredictionRequest(**{**_prediction_payload(), "prevalent_stroke": 1}))

    assert any("does not apply" in line for line in explanation)


def test_risk_bands_use_ten_year_thresholds():
    from app.services.risk_model import _risk_level

    assert _risk_level(0.05) == "low"
    assert _risk_level(0.10) == "moderate"
    assert _risk_level(0.19) == "moderate"
    assert _risk_level(0.20) == "high"


def test_explanation_flags_age_outside_training_range():
    from app.schemas import RiskPredictionRequest
    from app.services.risk_model import _build_explanation

    payload = {**_prediction_payload(), "age": 80}
    explanation = _build_explanation(RiskPredictionRequest(**payload))

    assert any("extrapolation" in line for line in explanation)


def test_predict_scores_returns_every_model():
    payload = _prediction_payload()
    payload.pop("model_name")

    response = client.post("/predict/scores", json=payload)

    assert response.status_code == 200
    scores = response.json()["scores"]
    assert {score["model_name"] for score in scores} == {
        "xgboost",
        "random_forest",
        "neural_network",
        "logistic_regression",
        "fasterrisk",
    }
    assert all(0 <= score["risk_score"] <= 1 for score in scores)


def test_fasterrisk_prediction_includes_its_score_card():
    response = client.post("/predict", json={**_prediction_payload(), "model_name": "fasterrisk"})

    assert response.status_code == 200
    body = response.json()
    card = body["xai"]["score_card"]
    assert card["lines"]
    assert card["total_points"] == sum(line["points"] for line in card["lines"] if line["applies"])
    assert body["xai"]["shap"]["contributions"]  # SHAP and LIME still run on the card


def test_other_models_have_no_score_card():
    response = client.post("/predict", json={**_prediction_payload(), "model_name": "logistic_regression"})

    assert response.json()["xai"]["score_card"] is None


def test_score_card_points_and_risk_table_match_predictions():
    from app.services.risk_model import get_model

    body = client.get("/models/fasterrisk/score-card").json()

    assert all(-5 <= item["points"] <= 5 for item in body["items"])
    risks = [row["risk"] for row in body["score_to_risk"]]
    assert risks == sorted(risks)

    # The risk a patient gets is the table's risk for their total points.
    prediction = client.post("/predict", json={**_prediction_payload(), "model_name": "fasterrisk"}).json()
    table = {row["total_points"]: row["risk"] for row in body["score_to_risk"]}
    assert prediction["risk_score"] == table[prediction["xai"]["score_card"]["total_points"]]
    assert get_model("fasterrisk").rules


def test_score_card_band_comes_from_points_and_reports_observed_rate():
    response = client.post("/predict", json={**_prediction_payload(), "model_name": "fasterrisk"})

    body = response.json()
    card = body["xai"]["score_card"]
    from app.services.score_card import score_band

    assert body["risk_level"] == card["band"] == score_band(card["total_points"])
    assert body["predicted_class"] == int(card["band"] == "high")
    assert card["observed_ci_low"] <= card["observed_risk"] <= card["observed_ci_high"]
    assert card["group_patients"] > 0


def test_score_table_covers_every_patient_and_cites_a_published_reference():
    from app.services.risk_model import get_evaluation_split

    body = client.get("/models/fasterrisk/score-card").json()
    X_train, X_test, _, _ = get_evaluation_split()

    assert sum(group["training"]["patients"] for group in body["score_table"]) == len(X_train)
    assert sum(group["test"]["patients"] for group in body["score_table"]) == len(X_test)
    assert [band["level"] for band in body["bands"]] == ["low", "moderate", "high"]
    assert "Circulation 2008" in body["reference"]["citation"]
    assert 0.5 < body["reference"]["test_auc"] < 1


def test_wilson_interval_contains_the_rate():
    from app.services.score_card import wilson_interval

    low, high = wilson_interval(40, 100)

    assert low < 0.40 < high
    assert wilson_interval(0, 0) == (0.0, 0.0)
