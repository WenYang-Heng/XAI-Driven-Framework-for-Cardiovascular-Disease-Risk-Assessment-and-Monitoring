from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold, train_test_split
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from app.schemas import (
    CalibrationMetrics,
    CutoffMetrics,
    ConfusionMatrix,
    CrossValidationMetrics,
    FeatureContribution,
    GlobalShapFeatureImportance,
    GlobalShapResponse,
    LimeExplanation,
    ModelInfo,
    ModelListResponse,
    ModelMetricsListResponse,
    ModelMetricsResponse,
    ModelName,
    ModelScore,
    ModelScoresResponse,
    RiskPredictionRequest,
    RiskPredictionResponse,
    ReferenceScore,
    ScoreBand,
    ScoreCardItem,
    ScoreCardLine,
    ScoreCardResponse,
    ScoreCardResult,
    ScoreGroup,
    ScoreGroupStats,
    ScoreToRisk,
    ShapExplanation,
    XaiExplanation,
)
from app.services.dataset import DATASET_NAME, FEATURE_COLUMNS, load_heart_disease_data
from app.services import framingham_reference, tehran_model
from app.services.score_card import (
    SCORE_BANDS,
    SCORE_GROUPS,
    ScoreCardModel,
    current_label,
    group_for,
    group_label,
    observed_rates,
    score_band,
)


MODEL_VERSION_PREFIX = "framingham-cvd10"
# Changing this makes the service ignore saved .pkl artifacts and retrain.
MODEL_TRAINING_STRATEGY = "framingham-cvd10-complete-rows-v4"
# Changing an entry here retrains that one model and leaves the other saved files valid.
MODEL_SETTINGS_REVISION = {"neural_network": "mlp16-alpha3"}
CV_FOLDS = 5

# 10-year CVD risk bands. predicted_class and the classification metrics use the
# high-risk cut-off so that "positive" means "flag for clinical action".
MODERATE_RISK_THRESHOLD = 0.10
HIGH_RISK_THRESHOLD = 0.20

# Inputs and models are in mg/dL; comments for people are in mmol/L, the unit Malaysian labs report.
CHOLESTEROL_MG_PER_MMOL = 38.67

# Age range covered by the Framingham extract; predictions outside it are extrapolations. The Tehran model has its own.
TRAINING_AGE_RANGE = (32, 70)

BACKGROUND_SAMPLE_SIZE = 100
# "auto" considers up to 2 * n_features + 2048 coalitions. A smaller sample
# previously obscured several of the weaker contributions in these models.
LOCAL_SHAP_NSAMPLES = "auto"
_KERNEL_SAMPLING_LOCK = Lock()
# Keep the direction comparison consistent with the clinician table.
MIN_DIRECTION_MAGNITUDE = 0.005
MODEL_ARTIFACT_DIR = Path(__file__).resolve().parents[2] / "data" / "models"

# The order models are listed and compared in: the main clinician model first.
MODEL_INFOS = [
    ModelInfo(
        name="tehran_network",
        display_name="Tehran Model",
        description="Average of five small neural networks trained on the Tehran study, whose inputs can only act in their known direction.",
    ),
    ModelInfo(
        name="xgboost",
        display_name="XGBoost",
        description="Gradient boosted decision tree classifier using XGBoost.",
    ),
    ModelInfo(
        name="random_forest",
        display_name="Random Forest",
        description="Tree ensemble classifier using scikit-learn RandomForestClassifier.",
    ),
    ModelInfo(
        name="neural_network",
        display_name="Neural Network Classification",
        description="Feed-forward neural network classifier using scikit-learn MLPClassifier.",
    ),
    ModelInfo(
        name="logistic_regression",
        display_name="Logistic Regression",
        description="Linear baseline classifier using scikit-learn LogisticRegression.",
    ),
    ModelInfo(
        name="fasterrisk",
        display_name="FasterRisk Score Card",
        description="Points-based score card learned with FasterRisk: 6 yes/no rules with whole-number points.",
    ),
]
MODEL_CACHE_SIZE = len(MODEL_INFOS)
_MODEL_LOAD_LOCKS = {model.name: Lock() for model in MODEL_INFOS}

FEATURE_LABELS = {
    "sex": "Sex",
    "age": "Age",
    "current_smoker": "Current Smoker",
    "cigs_per_day": "Cigarettes per Day",
    "bp_meds": "On BP Medication",
    "prevalent_stroke": "Previous Stroke",
    "prevalent_hyp": "Hypertension",
    "diabetes": "Diabetes",
    "tot_chol": "Total Cholesterol",
    "sys_bp": "Systolic Blood Pressure",
    "dia_bp": "Diastolic Blood Pressure",
    "bmi": "BMI",
    "heart_rate": "Resting Heart Rate",
    "glucose": "Glucose",
    "hdl": "HDL Cholesterol",
    "earlier_disease": "Earlier Heart Disease or Stroke",
}

GLOBAL_FEATURE_DISPLAY_NAMES = FEATURE_LABELS


class ExplanationError(RuntimeError):
    """The prediction cannot be paired with a reliable local explanation."""


class XGBoostModel:
    def __init__(self) -> None:
        self.imputer = SimpleImputer(strategy="median")
        self.classifier = XGBClassifier(
            n_estimators=150,
            max_depth=3,
            learning_rate=0.05,
            subsample=0.9,
            colsample_bytree=0.9,
            eval_metric="logloss",
            random_state=42,
        )

    def fit(self, X: pd.DataFrame, y: pd.Series) -> "XGBoostModel":
        X_imputed = self.imputer.fit_transform(X)
        self.classifier.fit(X_imputed, y)
        return self

    def predict(self, X: pd.DataFrame) -> Any:
        X_imputed = self.imputer.transform(X)
        return self.classifier.predict(X_imputed)

    def predict_proba(self, X: pd.DataFrame) -> Any:
        X_imputed = self.imputer.transform(X)
        return self.classifier.predict_proba(X_imputed)


def model_inputs(model_name: ModelName) -> list[str]:
    return tehran_model.load_model().inputs if model_name == tehran_model.MODEL_NAME else FEATURE_COLUMNS


def model_version(model_name: ModelName) -> str:
    return tehran_model.MODEL_VERSION if model_name == tehran_model.MODEL_NAME else f"{MODEL_VERSION_PREFIX}-{model_name}"


def model_dataset(model_name: ModelName) -> str:
    return tehran_model.DATASET_NAME if model_name == tehran_model.MODEL_NAME else DATASET_NAME


def age_range(model_name: ModelName) -> tuple[int, int]:
    return tehran_model.AGE_RANGE if model_name == tehran_model.MODEL_NAME else TRAINING_AGE_RANGE


def input_frame(request: RiskPredictionRequest, model_name: ModelName | None = None) -> pd.DataFrame:
    """One patient as the model reads them. A model other than the requested one can be given, to compare them."""
    name = model_name or request.model_name
    values = request.model_dump()
    if name == tehran_model.MODEL_NAME:
        values = tehran_model.with_study_inputs(values)
    return pd.DataFrame([values], columns=model_inputs(name))


def study_inputs(model_name: ModelName) -> pd.DataFrame:
    """Everyone in the model's study: the people averages and charts are about."""
    if model_name == tehran_model.MODEL_NAME:
        return tehran_model.study_people()[model_inputs(model_name)]
    return load_heart_disease_data()[0]


def training_inputs(model_name: ModelName) -> pd.DataFrame:
    if model_name == tehran_model.MODEL_NAME:
        return tehran_model.training_people()[model_inputs(model_name)]
    return get_evaluation_split()[0]


def list_models() -> ModelListResponse:
    return ModelListResponse(models=MODEL_INFOS)


def all_model_metrics() -> ModelMetricsListResponse:
    return ModelMetricsListResponse(
        metrics=[get_model_metrics(model.name) for model in MODEL_INFOS]
    )


@lru_cache(maxsize=1)
def get_evaluation_split() -> tuple[pd.DataFrame, pd.DataFrame, pd.Series, pd.Series]:
    X, y = load_heart_disease_data()
    return train_test_split(X, y, test_size=0.2, stratify=y, random_state=42)


@lru_cache(maxsize=MODEL_CACHE_SIZE)
def get_model(model_name: ModelName) -> Any:
    if model_name == tehran_model.MODEL_NAME:
        return tehran_model.load_model()  # trained once, by scripts/save_tehran_model.py
    # lru_cache can invoke a cold loader concurrently for the same model.
    with _MODEL_LOAD_LOCKS[model_name]:
        stored_model = _load_model_artifact(model_name)
        if stored_model is not None:
            return stored_model
        return train_and_save_model(model_name)


def train_and_save_model(model_name: ModelName) -> Any:
    X, _, y, _ = get_evaluation_split()
    model = _build_model(model_name)
    model.fit(X, y)
    _save_model_artifact(model_name, model)
    return model


@lru_cache(maxsize=MODEL_CACHE_SIZE)
def get_model_metrics(model_name: ModelName) -> ModelMetricsResponse:
    model = get_model(model_name)
    if model_name == tehran_model.MODEL_NAME:
        X_test = tehran_model.test_people()
        y_test = X_test["cvd"]
        evaluated_on = (
            f"{len(y_test)} adults aged 30 or over in the Tehran study with high blood pressure, raised blood sugar or "
            "earlier heart disease, from families the model never saw"
        )
    else:
        _, X_test, _, y_test = get_evaluation_split()
        evaluated_on = f"{len(y_test)} Framingham participants the model never saw"

    probabilities = model.predict_proba(X_test)[:, 1]
    predicted = (probabilities >= HIGH_RISK_THRESHOLD).astype(int)
    flagged_moderate = (probabilities >= MODERATE_RISK_THRESHOLD).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_test, predicted, labels=[0, 1]).ravel()
    specificity = tn / (tn + fp) if (tn + fp) else 0.0

    return ModelMetricsResponse(
        model_name=model_name,
        evaluated_on=evaluated_on,
        accuracy=round(float(accuracy_score(y_test, predicted)), 4),
        precision=round(float(precision_score(y_test, predicted, zero_division=0)), 4),
        sensitivity_recall=round(float(recall_score(y_test, predicted, zero_division=0)), 4),
        specificity=round(float(specificity), 4),
        f1_score=round(float(f1_score(y_test, predicted, zero_division=0)), 4),
        auc_roc=round(float(roc_auc_score(y_test, probabilities)), 4),
        brier_score=round(float(brier_score_loss(y_test, probabilities)), 4),
        decision_threshold=HIGH_RISK_THRESHOLD,
        cross_validation=get_cross_validation_metrics(model_name),
        calibration_metrics=CalibrationMetrics(
            mean_predicted_risk=round(float(probabilities.mean()), 4), observed_rate=round(float(y_test.mean()), 4),
        ),
        moderate_cutoff=CutoffMetrics(
            decision_threshold=MODERATE_RISK_THRESHOLD,
            sensitivity_recall=round(float(recall_score(y_test, flagged_moderate)), 4),
            specificity=round(float(recall_score(y_test, flagged_moderate, pos_label=0)), 4),
        ),
        confusion_matrix=ConfusionMatrix(
            true_negative=int(tn),
            false_positive=int(fp),
            false_negative=int(fn),
            true_positive=int(tp),
        ),
    )


@lru_cache(maxsize=MODEL_CACHE_SIZE)
def _cross_validate(model_name: ModelName) -> tuple[np.ndarray, list[np.ndarray]]:
    """Each training patient's estimate from a model that never saw them, and the patients in each fold."""
    X_train, _, y_train, _ = get_evaluation_split()
    folds = StratifiedKFold(n_splits=CV_FOLDS, shuffle=True, random_state=42)
    estimates = np.empty(len(X_train))
    valid_indices = []
    for train_index, valid_index in folds.split(X_train, y_train):
        model = _build_model(model_name)
        model.fit(X_train.iloc[train_index], y_train.iloc[train_index])
        estimates[valid_index] = model.predict_proba(X_train.iloc[valid_index])[:, 1]
        valid_indices.append(valid_index)
    return estimates, valid_indices


def held_out_estimates(model_name: ModelName) -> np.ndarray:
    return _cross_validate(model_name)[0]


def held_out_results(model_name: ModelName) -> tuple[np.ndarray, np.ndarray]:
    """What happened to people, and the estimate each got from a model that never saw them."""
    if model_name == tehran_model.MODEL_NAME:
        people = tehran_model.without_earlier_disease()
        return people["cvd"].to_numpy(), people["unseen_risk"].to_numpy()
    return get_evaluation_split()[2].to_numpy(), held_out_estimates(model_name)


@lru_cache(maxsize=MODEL_CACHE_SIZE)
def get_cross_validation_metrics(model_name: ModelName) -> CrossValidationMetrics:
    """Stratified k-fold on the training split only, so the test set stays untouched.

    The Tehran folds were made when the model was saved. They cover the whole group it is meant for and keep relatives together.
    """
    if model_name == tehran_model.MODEL_NAME:
        people = tehran_model.at_risk_people()
        outcomes, estimates = people["cvd"].to_numpy(), people["unseen_risk"].to_numpy()
        valid_indices = list(people.groupby("fold").indices.values())
    else:
        outcomes = get_evaluation_split()[2].to_numpy()
        estimates, valid_indices = _cross_validate(model_name)
    aucs = [float(roc_auc_score(outcomes[index], estimates[index])) for index in valid_indices]
    briers = [float(brier_score_loss(outcomes[index], estimates[index])) for index in valid_indices]

    return CrossValidationMetrics(
        folds=len(valid_indices),
        auc_roc_mean=round(float(np.mean(aucs)), 4),
        auc_roc_std=round(float(np.std(aucs)), 4),
        brier_score_mean=round(float(np.mean(briers)), 4),
        brier_score_std=round(float(np.std(briers)), 4),
    )


def predict_risk(request: RiskPredictionRequest) -> RiskPredictionResponse:
    model = get_model(request.model_name)
    patient = input_frame(request)
    risk_score = round(float(model.predict_proba(patient)[0][1]), 4)
    risk_level = _model_risk_level(model, patient, risk_score)
    predicted_class = 1 if risk_level == "high" else 0
    explanation = _build_explanation(request)
    xai = _build_xai_explanation(request.model_name, model, patient, risk_score, risk_level)

    return RiskPredictionResponse(
        model_name=request.model_name,
        risk_score=risk_score,
        predicted_class=predicted_class,
        risk_level=risk_level,
        explanation=explanation,
        model_version=model_version(request.model_name),
        xai=xai,
    )


@lru_cache(maxsize=1)
def card_score_table() -> dict[str, dict]:
    """Observed 10-year CVD rate per score group: built on training patients, checked on test patients."""
    X_train, X_test, y_train, y_test = get_evaluation_split()
    card = get_model("fasterrisk")
    return {"training": observed_rates(card, X_train, y_train), "test": observed_rates(card, X_test, y_test)}


@lru_cache(maxsize=1)
def get_score_card() -> ScoreCardResponse:
    card = get_model("fasterrisk")
    _, X_test, _, y_test = get_evaluation_split()
    table = card_score_table()
    return ScoreCardResponse(
        model_name="fasterrisk",
        intercept=card.intercept,
        multiplier=card.multiplier,
        items=[ScoreCardItem(feature=rule.feature, threshold=rule.threshold, label=current_label(rule), points=points)
               for rule, points in card.rules],
        score_to_risk=[ScoreToRisk(total_points=total, risk=round(float(card.points_to_risk(total)), 4))
                       for total in card.score_range()],
        bands=[ScoreBand(level=level, min_points=low, max_points=high) for level, low, high in SCORE_BANDS],
        score_table=[
            ScoreGroup(
                label=group_label(low, high),
                min_points=low,
                max_points=high,
                band=score_band(low),
                training=ScoreGroupStats(**table["training"][(low, high)]),
                test=ScoreGroupStats(**table["test"][(low, high)]),
            )
            for low, high in SCORE_GROUPS
        ],
        reference=ReferenceScore(
            name="Framingham General CVD (BMI model)",
            citation=framingham_reference.CITATION,
            test_auc=round(float(roc_auc_score(y_test, framingham_reference.general_cvd_risk(X_test))), 4),
            card_test_auc=round(float(roc_auc_score(y_test, card.predict_proba(X_test)[:, 1])), 4),
        ),
    )


def score_all_models(request: RiskPredictionRequest) -> ModelScoresResponse:
    """Risk score from every model without XAI, used to show clinicians model agreement."""
    scores = []
    for info in MODEL_INFOS:
        if info.name == tehran_model.MODEL_NAME and request.missing_extra_inputs():
            continue  # an assessment saved before HDL and earlier heart disease were asked for
        model = get_model(info.name)
        patient = input_frame(request, info.name)
        risk_score = round(float(model.predict_proba(patient)[0][1]), 4)
        points = int(model.total_points(patient)[0]) if isinstance(model, ScoreCardModel) else None
        scores.append(
            ModelScore(
                model_name=info.name,
                risk_score=risk_score,
                risk_level=_model_risk_level(model, patient, risk_score),
                total_points=points,
            )
        )
    return ModelScoresResponse(scores=scores)


def compute_global_shap(model_name: ModelName) -> GlobalShapResponse:
    try:
        model = get_model(model_name)
        sample = _global_shap_sample(study_inputs(model_name))
        explainer, shap_input, explainer_type = _global_shap_explainer_and_input(model_name, model, sample)
        if explainer_type == "KernelExplainer":
            # Release the sampler between examples so a chart cannot monopolize predictions.
            raw_values = np.concatenate([
                _kernel_shap_values(explainer, row[None, :], seed=42 + index)
                for index, row in enumerate(shap_input)
            ])
        else:
            raw_values = explainer.shap_values(shap_input)
        shap_values = _class_one_matrix(raw_values, len(sample.columns))
        if len(shap_values) != len(sample) or not np.isfinite(shap_values).all():
            raise ValueError("Global SHAP returned incomplete or non-finite contributions.")
        feature_importance = _global_feature_importance(shap_values, list(sample.columns))

        return GlobalShapResponse(
            model_name=model_name,
            dataset_name=model_dataset(model_name),
            samples_explained=len(sample),
            explainer_type=explainer_type,
            feature_importance=feature_importance,
            beeswarm_data=None,
            dependence_data=None,
            summary_text=_global_shap_summary(feature_importance),
            generation_status="completed",
            error_message=None,
        )
    except Exception as error:
        return GlobalShapResponse(
            model_name=model_name,
            dataset_name=model_dataset(model_name),
            samples_explained=0,
            explainer_type=None,
            feature_importance=[],
            beeswarm_data=None,
            dependence_data=None,
            summary_text=None,
            generation_status="failed",
            error_message=str(error),
        )


def _build_model(model_name: ModelName) -> Any:
    if model_name == "xgboost":
        return XGBoostModel()

    if model_name == "random_forest":
        classifier = RandomForestClassifier(
            n_estimators=300,
            max_depth=6,
            min_samples_leaf=10,
            random_state=42,
        )
        return Pipeline(
            steps=[
                ("imputer", SimpleImputer(strategy="median")),
                ("classifier", classifier),
            ]
        )

    if model_name == "neural_network":
        classifier = MLPClassifier(
            # Chosen by repeated 5-fold CV on the training split (see README). Early stopping
            # ended training before the risk estimates were calibrated; alpha limits overfitting instead.
            hidden_layer_sizes=(16,),
            activation="relu",
            alpha=3,
            max_iter=1000,
            random_state=42,
        )
        return Pipeline(
            steps=[
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                ("classifier", classifier),
            ]
        )

    if model_name == "fasterrisk":
        return ScoreCardModel()

    return Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("classifier", LogisticRegression(max_iter=1000, random_state=42)),
        ]
    )


def _training_strategy(model_name: ModelName) -> str:
    revision = MODEL_SETTINGS_REVISION.get(model_name)
    return f"{MODEL_TRAINING_STRATEGY}-{revision}" if revision else MODEL_TRAINING_STRATEGY


def _model_artifact_path(model_name: ModelName) -> Path:
    return MODEL_ARTIFACT_DIR / f"{model_name}.pkl"


def _load_model_artifact(model_name: ModelName) -> Any | None:
    artifact_path = _model_artifact_path(model_name)
    if not artifact_path.exists():
        return None

    artifact = joblib.load(artifact_path)
    if isinstance(artifact, dict):
        # Older CHD artifacts can have the same training strategy and 14 inputs.
        if (
            artifact.get("model_name") != model_name
            or artifact.get("model_version") != f"{MODEL_VERSION_PREFIX}-{model_name}"
        ):
            return None
        if artifact.get("feature_columns") != FEATURE_COLUMNS:
            return None
        if artifact.get("training_strategy") != _training_strategy(model_name):
            return None
        return artifact["model"]

    # An unversioned artifact cannot establish which outcome it was trained on.
    return None


def _save_model_artifact(model_name: ModelName, model: Any) -> None:
    MODEL_ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    artifact = {
        "model_name": model_name,
        "model_version": f"{MODEL_VERSION_PREFIX}-{model_name}",
        "training_strategy": _training_strategy(model_name),
        "feature_columns": FEATURE_COLUMNS,
        "model": model,
    }
    # A second worker must never read a partially written model.
    with TemporaryDirectory(dir=MODEL_ARTIFACT_DIR) as directory:
        target = _model_artifact_path(model_name)
        temporary = Path(directory) / target.name
        joblib.dump(artifact, temporary)
        temporary.replace(target)


def _model_risk_level(model: Any, input_frame: pd.DataFrame, risk_score: float) -> str:
    """The score card's band comes from its points; the ML classifiers' from their probability."""
    if isinstance(model, ScoreCardModel):
        return score_band(int(model.total_points(input_frame)[0]))
    return _risk_level(risk_score)


def _risk_level(score: float) -> str:
    if score >= HIGH_RISK_THRESHOLD:
        return "high"
    if score >= MODERATE_RISK_THRESHOLD:
        return "moderate"
    return "low"


def _build_explanation(request: RiskPredictionRequest) -> list[str]:
    explanation: list[str] = []

    if request.current_smoker == 1:
        explanation.append(
            f"Current smoking ({request.cigs_per_day:g} cigarettes/day) is a modifiable factor that raises cardiovascular risk."
        )
    if request.sys_bp >= 140 or request.dia_bp >= 90:
        treated = " despite BP medication" if request.bp_meds == 1 else ""
        explanation.append(
            f"Blood pressure of {request.sys_bp:g}/{request.dia_bp:g} mmHg is in the hypertensive range{treated}."
        )
    cholesterol = round(request.tot_chol / CHOLESTEROL_MG_PER_MMOL, 1)
    if cholesterol >= 6.2:  # 240 mg/dL; compared as shown, so 6.2 is never both "high" and not
        explanation.append(f"Total cholesterol of {cholesterol:.1f} mmol/L is high (6.2 mmol/L or higher).")
    hdl = None if request.hdl is None else round(request.hdl / CHOLESTEROL_MG_PER_MMOL, 1)
    lowest_hdl, who = (1.0, "men") if request.sex == 1 else (1.2, "women")
    if hdl is not None and hdl < lowest_hdl:
        explanation.append(f"HDL cholesterol of {hdl:.1f} mmol/L is low (below {lowest_hdl:.1f} mmol/L for {who}).")
    if request.diabetes == 1 or request.glucose >= 126:
        explanation.append("Diabetes or elevated glucose contributes to cardiovascular risk.")
    if request.bmi >= 30:
        explanation.append(f"BMI of {request.bmi:g} is in the obese range.")
    if request.model_name == tehran_model.MODEL_NAME and (request.prevalent_stroke == 1 or request.prevalent_chd == 1):
        history = "Earlier heart disease" if request.prevalent_chd == 1 else "A previous stroke"
        explanation.append(
            f"{history} means this patient already has cardiovascular disease and is at high risk whatever the model estimates."
        )
    elif request.prevalent_stroke == 1:
        explanation.append(
            "A previous stroke means this patient already has cardiovascular disease. The models were trained "
            "on people who had not had one, so this first-event estimate does not apply."
        )

    if not explanation:
        explanation.append("No strongly elevated modifiable risk factors were found in the recorded values.")

    min_age, max_age = age_range(request.model_name)
    if request.model_name == tehran_model.MODEL_NAME and request.age < min_age:
        explanation.append(f"There isn't enough data to estimate 10-year risk under age {min_age}: nobody in the study was younger.")
    elif request.model_name == tehran_model.MODEL_NAME and request.age > max_age:
        explanation.append(f"Few people in the study were older than {max_age}, so this estimate is less certain.")
    elif not min_age <= request.age <= max_age:
        explanation.append(
            f"Age {request.age} is outside the {min_age}-{max_age} range of the training data, "
            "so this estimate is an extrapolation."
        )

    return explanation


@lru_cache(maxsize=MODEL_CACHE_SIZE)
def _background_sample(model_name: ModelName) -> pd.DataFrame:
    # Keep the reference population stable across assessments.
    complete = study_inputs(model_name).dropna()
    sample_size = min(BACKGROUND_SAMPLE_SIZE, len(complete))
    return complete.sample(n=sample_size, random_state=42).reset_index(drop=True)


# Only the trained models and reference data are shared. Kernel SHAP mutates its
# working arrays during a prediction, and LIME advances its random generator.
def _lime_explainer(background: pd.DataFrame) -> Any:
    from lime.lime_tabular import LimeTabularExplainer

    binary = {"sex", "current_smoker", "bp_meds", "prevalent_stroke", "prevalent_hyp", "diabetes", "earlier_disease"}
    return LimeTabularExplainer(
        training_data=background.to_numpy(dtype=float, copy=True),
        feature_names=list(background.columns),
        categorical_features=[i for i, name in enumerate(background.columns) if name in binary],
        class_names=["No CVD within 10 years", "CVD within 10 years"],
        mode="classification",
        discretize_continuous=True,
        random_state=42,
    )


def _tree_shap_explainer(model_name: ModelName, model: Any) -> Any:
    import shap

    background = _background_sample(model_name)

    if model_name == "xgboost":
        background_data = model.imputer.transform(background)
        estimator = model.classifier
    else:
        background_data = model.named_steps["imputer"].transform(background)
        estimator = model.named_steps["classifier"]

    return shap.TreeExplainer(
        estimator,
        data=background_data,
        feature_perturbation="interventional",
        model_output="probability",
    )


def _build_xai_explanation(
    model_name: ModelName,
    model: Any,
    input_frame: pd.DataFrame,
    risk_score: float,
    risk_level: str,
) -> XaiExplanation:
    try:
        shap_explanation = _build_shap_explanation(model_name, model, input_frame, risk_score)
        lime_explanation = _build_lime_explanation(model_name, model, input_frame)
    except Exception as error:
        # Batch predictions can mark this row failed. Never substitute a different
        # attribution method or save an incomplete explanation under either name.
        raise ExplanationError("Could not verify SHAP and LIME for this prediction. Please retry.") from error
    summary = _build_xai_summary(
        risk_level,
        shap_explanation.contributions,
        lime_explanation.contributions,
    )

    return XaiExplanation(
        shap=shap_explanation,
        lime=lime_explanation,
        summary=summary,
        score_card=_score_card_result(model, input_frame),
    )


def _score_card_result(model: Any, input_frame: pd.DataFrame) -> ScoreCardResult | None:
    """Only the FasterRisk model has a score card; it is its exact explanation."""
    if not isinstance(model, ScoreCardModel):
        return None
    lines = [ScoreCardLine(**line) for line in model.breakdown(input_frame)]
    points = sum(line.points for line in lines if line.applies)
    low, high = group_for(points)
    observed = card_score_table()["training"][(low, high)]
    return ScoreCardResult(
        total_points=points,
        lines=lines,
        band=score_band(points),
        group_label=group_label(low, high),
        observed_risk=observed["rate"],
        observed_ci_low=observed["ci_low"],
        observed_ci_high=observed["ci_high"],
        group_patients=observed["patients"],
    )


def _build_shap_explanation(
    model_name: ModelName,
    model: Any,
    input_frame: pd.DataFrame,
    risk_score: float,
) -> ShapExplanation:
    if model_name in ("random_forest", "xgboost"):
        explainer = _tree_shap_explainer(model_name, model)
        raw_values = explainer.shap_values(_tree_model_input(model_name, model, input_frame))
    else:
        explainer = _kernel_shap_explainer(model, _background_sample(model_name))
        raw_values = _kernel_shap_values(explainer, input_frame.to_numpy(dtype=float))

    values = _class_one_matrix(raw_values, len(input_frame.columns))
    base_value = _class_one_base_value(explainer.expected_value)
    # The public risk score is rounded to four decimals. Allow half a unit
    # at that precision plus a small margin for tree arithmetic.
    if len(values) != 1 or not np.isclose(base_value + values.sum(), risk_score, atol=6e-5, rtol=0):
        raise ValueError("SHAP contributions do not reconstruct this prediction.")
    return ShapExplanation(
        base_value=round(base_value, 6),
        final_value=risk_score,
        contributions=_contributions_from_values(values[0], list(input_frame.columns)),
    )


def _kernel_shap_values(explainer: Any, inputs: np.ndarray, *, seed: int = 42) -> np.ndarray:
    # SHAP 0.46 samples coalitions with np.random.choice and permutation.
    # It has no per-explainer generator. Protect that state across all models.
    with _KERNEL_SAMPLING_LOCK:
        previous = np.random.get_state()
        try:
            np.random.seed(seed)
            return explainer.shap_values(inputs, nsamples=LOCAL_SHAP_NSAMPLES, l1_reg=False, silent=True)
        finally:
            np.random.set_state(previous)


def _kernel_shap_explainer(model: Any, background: pd.DataFrame) -> Any:
    import shap

    def predict_positive(data: Any) -> np.ndarray:
        frame = pd.DataFrame(data, columns=background.columns)
        return model.predict_proba(frame)[:, 1]

    return shap.KernelExplainer(predict_positive, background.to_numpy(dtype=float, copy=True))


def _build_lime_explanation(model_name: ModelName, model: Any, input_frame: pd.DataFrame) -> LimeExplanation:
    explainer = _lime_explainer(_background_sample(model_name))
    features = list(input_frame.columns)

    def predict(data: Any) -> np.ndarray:
        frame = pd.DataFrame(data, columns=features)
        return model.predict_proba(frame)

    explanation = explainer.explain_instance(
        data_row=input_frame.iloc[0].to_numpy(dtype=float),
        predict_fn=predict,
        num_features=len(features),
        labels=(1,),
    )
    weights = explanation.local_exp[1]
    values_by_index = dict(weights)
    indices = range(len(features))
    if len(weights) != len(indices) or values_by_index.keys() != set(indices):
        raise ValueError("LIME must report exactly one weight per feature.")
    values = [values_by_index[index] for index in indices]
    return LimeExplanation(contributions=_contributions_from_values(values, features))


def _tree_model_input(model_name: ModelName, model: Any, input_frame: pd.DataFrame) -> np.ndarray:
    if model_name == "xgboost":
        return model.imputer.transform(input_frame)
    return model.named_steps["imputer"].transform(input_frame)


def _global_shap_sample(X: pd.DataFrame) -> pd.DataFrame:
    X = X.dropna()
    sample_size = min(300, len(X))
    if len(X) <= sample_size:
        return X.reset_index(drop=True)
    return X.sample(n=sample_size, random_state=42).reset_index(drop=True)


def _global_shap_explainer_and_input(model_name: ModelName, model: Any, sample: pd.DataFrame) -> tuple[Any, np.ndarray, str]:
    import shap

    if model_name == "xgboost":
        shap_input = model.imputer.transform(sample)
        explainer = shap.TreeExplainer(
            model.classifier,
            data=shap_input,
            feature_perturbation="interventional",
            model_output="probability",
        )
        return explainer, shap_input, "TreeExplainer"

    if model_name == "random_forest":
        shap_input = model.named_steps["imputer"].transform(sample)
        explainer = shap.TreeExplainer(
            model.named_steps["classifier"],
            data=shap_input,
            feature_perturbation="interventional",
            model_output="probability",
        )
        return explainer, shap_input, "TreeExplainer"

    # LinearExplainer would report logistic regression in log-odds; KernelExplainer keeps every
    # model's global SHAP in probability units, matching the per-patient explanations.
    if model_name in ("tehran_network", "logistic_regression", "neural_network", "fasterrisk"):
        return _kernel_shap_explainer(model, _background_sample(model_name)), sample.to_numpy(dtype=float), "KernelExplainer"

    raise ValueError(f"Global SHAP is not supported for model: {model_name}")


def _class_one_matrix(raw_values: Any, features: int) -> np.ndarray:
    if hasattr(raw_values, "values"):
        raw_values = raw_values.values

    if isinstance(raw_values, list):
        values = np.asarray(raw_values[1], dtype=float)
    else:
        values = np.asarray(raw_values, dtype=float)
        if values.ndim == 3:
            values = values[:, :, 1]

    if values.ndim != 2:
        raise ValueError(f"Expected SHAP values with 2 dimensions, received shape {values.shape}.")
    if values.shape[1] != features:
        raise ValueError(f"Expected {features} SHAP feature columns, received {values.shape[1]}.")

    return values


def _global_feature_importance(shap_values: np.ndarray, features: list[str]) -> list[GlobalShapFeatureImportance]:
    mean_abs_shap = np.abs(shap_values).mean(axis=0)
    ranked = sorted(
        zip(features, mean_abs_shap, strict=True),
        key=lambda item: float(item[1]),
        reverse=True,
    )
    return [
        GlobalShapFeatureImportance(
            feature=feature,
            display_name=GLOBAL_FEATURE_DISPLAY_NAMES.get(feature, feature),
            mean_abs_shap=round(float(value), 6),
            rank=index + 1,
        )
        for index, (feature, value) in enumerate(ranked)
    ]


def _global_shap_summary(feature_importance: list[GlobalShapFeatureImportance]) -> str | None:
    if not feature_importance:
        return None

    top_features = [item.display_name for item in feature_importance[:5]]
    if len(top_features) == 1:
        feature_text = top_features[0]
    else:
        feature_text = f"{', '.join(top_features[:-1])}, and {top_features[-1]}"

    return (
        f"The model is most influenced by {feature_text}. "
        "These features have the strongest average impact on the model's 10-year CVD risk prediction across the dataset."
    )


def _global_shap_unavailable(model_name: ModelName) -> GlobalShapResponse:
    return GlobalShapResponse(
        model_name=model_name,
        dataset_name=DATASET_NAME,
        samples_explained=0,
        explainer_type=None,
        feature_importance=[],
        beeswarm_data=None,
        dependence_data=None,
        summary_text=None,
        generation_status="unavailable",
        error_message=(
            "Global SHAP for neural_network is currently unavailable because "
            "KernelExplainer is computationally expensive."
        ),
    )


def _class_one_base_value(expected_value: Any) -> float:
    values = np.asarray(expected_value, dtype=float).reshape(-1)
    if len(values) not in (1, 2):
        raise ValueError("Expected one probability or two class probabilities for the SHAP baseline.")
    baseline = float(values[-1])
    if not 0 <= baseline <= 1:
        raise ValueError("SHAP baseline is not a probability.")
    return baseline


def _contributions_from_values(values: Any, features: list[str]) -> list[FeatureContribution]:
    values = np.asarray(values, dtype=float)
    if values.shape != (len(features),) or not np.isfinite(values).all():
        raise ValueError("Expected one finite contribution per input feature.")
    return [
        FeatureContribution(feature=feature, value=round(float(value), 6))
        for feature, value in zip(features, values, strict=True)
    ]


def _build_xai_summary(
    risk_level: str,
    shap_contributions: list[FeatureContribution],
    lime_contributions: list[FeatureContribution],
) -> list[str]:
    def ranked(items: list[FeatureContribution]) -> list[FeatureContribution]:
        return sorted((item for item in items if item.value != 0), key=lambda item: abs(item.value), reverse=True)

    def labels(names: list[str]) -> str:
        if len(names) < 3:
            return " and ".join(names)
        return f"{', '.join(names[:-1])}, and {names[-1]}"

    shap = ranked(shap_contributions)
    lime = {item.feature: item.value for item in ranked(lime_contributions)[:3]}
    positive = [_feature_label(item.feature) for item in shap if item.value > 0][:3]
    negative = [_feature_label(item.feature) for item in shap if item.value < 0][:3]
    summary = [f"The model classified this assessment as {risk_level} risk."]

    if positive:
        summary.append(f"SHAP shows that {labels(positive)} increased the estimate.")
    if negative:
        summary.append(f"SHAP shows that {labels(negative)} decreased the estimate.")
    if not shap:
        summary.append("No SHAP contribution differed from zero at the reported precision.")

    shared = [item for item in shap[:3] if item.feature in lime]
    comparable = [
        item for item in shared if min(abs(item.value), abs(lime[item.feature])) >= MIN_DIRECTION_MAGNITUDE
    ]
    agreement = [_feature_label(item.feature) for item in comparable if item.value * lime[item.feature] > 0]
    conflicts = [_feature_label(item.feature) for item in comparable if item.value * lime[item.feature] < 0]
    if agreement:
        summary.append(f"SHAP and LIME agree on the direction of {labels(agreement)}.")
    if conflicts:
        summary.append(f"SHAP and LIME indicate opposite directions for {labels(conflicts)}.")
    if shap and lime and not shared:
        summary.append("SHAP and LIME highlight different leading factors for this assessment.")
    summary.append("This explanation supports clinical review and should not be treated as a standalone diagnosis.")
    return summary


def _feature_label(feature: str) -> str:
    return FEATURE_LABELS.get(feature, feature)
