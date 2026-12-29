from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


ModelName = Literal["tehran_network", "xgboost", "random_forest", "neural_network", "logistic_regression", "fasterrisk"]


# Every model reads the other inputs. An assessment may leave out what its own model does not read.
ONLY_TEHRAN = ("hdl", "prevalent_chd")
ONLY_FRAMINGHAM = ("cigs_per_day", "prevalent_hyp", "bmi", "heart_rate")


def own_inputs(model_name: ModelName) -> tuple[str, ...]:
    return ONLY_TEHRAN if model_name == "tehran_network" else ONLY_FRAMINGHAM


class RiskPredictionRequest(BaseModel):
    model_name: ModelName = Field("logistic_regression", description="ML model to use for prediction")
    sex: Literal[0, 1] = Field(..., description="1 = male; 0 = female", examples=[1])
    age: int = Field(..., ge=18, le=100, examples=[55])
    current_smoker: Literal[0, 1] = Field(..., description="1 = currently smokes", examples=[1])
    bp_meds: Literal[0, 1] = Field(..., description="1 = on blood pressure medication", examples=[0])
    prevalent_stroke: Literal[0, 1] = Field(..., description="1 = previous stroke", examples=[0])
    diabetes: Literal[0, 1] = Field(..., description="1 = diabetic", examples=[0])
    tot_chol: float = Field(..., ge=80, le=700, description="Total cholesterol in mg/dL", examples=[240])
    sys_bp: float = Field(..., ge=70, le=300, description="Systolic blood pressure in mmHg", examples=[145])
    dia_bp: float = Field(..., ge=40, le=160, description="Diastolic blood pressure in mmHg", examples=[90])
    glucose: float = Field(..., ge=40, le=500, description="Glucose in mg/dL", examples=[85])
    # ONLY_FRAMINGHAM
    cigs_per_day: float | None = Field(None, ge=0, le=100, description="Cigarettes smoked per day", examples=[10])
    prevalent_hyp: Literal[0, 1] | None = Field(None, description="1 = diagnosed hypertension", examples=[1])
    bmi: float | None = Field(None, ge=12, le=70, description="Body mass index in kg/m2", examples=[27.5])
    heart_rate: float | None = Field(None, ge=30, le=200, description="Resting heart rate in bpm", examples=[75])
    # ONLY_TEHRAN
    hdl: float | None = Field(None, ge=10, le=200, description="HDL cholesterol in mg/dL", examples=[45])
    prevalent_chd: Literal[0, 1] | None = Field(None, description="1 = has had heart disease before", examples=[0])

    @model_validator(mode="after")
    def model_has_its_own_inputs(self) -> "RiskPredictionRequest":
        missing = [name for name in own_inputs(self.model_name) if getattr(self, name) is None]
        if missing:
            raise ValueError(f"{self.model_name} also needs: {', '.join(missing)}")
        return self


class FeatureContribution(BaseModel):
    feature: str
    value: float


class ShapExplanation(BaseModel):
    base_value: float
    final_value: float
    contributions: list[FeatureContribution]


class LimeExplanation(BaseModel):
    contributions: list[FeatureContribution]


class ScoreCardItem(BaseModel):
    feature: str
    threshold: float
    label: str
    points: int


class ScoreCardLine(ScoreCardItem):
    applies: bool = Field(..., description="Whether the patient meets this rule and gets its points")


RiskBand = Literal["low", "moderate", "high"]


class ScoreCardResult(BaseModel):
    """The FasterRisk card for one patient: its score, band, and how often patients with that score had a CVD event."""

    total_points: int
    lines: list[ScoreCardLine]
    band: RiskBand | None = None
    group_label: str | None = Field(None, description="Score group the patient falls in, e.g. '11–13'")
    observed_risk: float | None = Field(None, description="Share of training patients in this group who had a CVD event within 10 years")
    observed_ci_low: float | None = None
    observed_ci_high: float | None = None
    group_patients: int | None = None


class XaiExplanation(BaseModel):
    shap: ShapExplanation
    lime: LimeExplanation
    summary: list[str]
    score_card: ScoreCardResult | None = None


class ScoreToRisk(BaseModel):
    total_points: int
    risk: float


class ScoreBand(BaseModel):
    level: RiskBand
    min_points: int
    max_points: int | None


class ScoreGroupStats(BaseModel):
    patients: int
    events: int
    rate: float
    ci_low: float
    ci_high: float


class ScoreGroup(BaseModel):
    label: str
    min_points: int
    max_points: int | None
    band: RiskBand
    training: ScoreGroupStats
    test: ScoreGroupStats


class ReferenceScore(BaseModel):
    name: str
    citation: str
    test_auc: float
    card_test_auc: float


class ScoreCardResponse(BaseModel):
    """The whole FasterRisk card: rules, points, bands, the validated score table and a published reference."""

    model_name: ModelName
    intercept: float
    multiplier: float
    items: list[ScoreCardItem]
    score_to_risk: list[ScoreToRisk]
    bands: list[ScoreBand]
    score_table: list[ScoreGroup]
    reference: ReferenceScore


class GlobalShapRequest(BaseModel):
    model_name: ModelName


class GlobalShapFeatureImportance(BaseModel):
    feature: str
    display_name: str
    mean_abs_shap: float
    rank: int


class GlobalShapResponse(BaseModel):
    model_name: ModelName
    dataset_name: str
    samples_explained: int
    explainer_type: str | None
    feature_importance: list[GlobalShapFeatureImportance]
    beeswarm_data: Any | None = None
    dependence_data: Any | None = None
    summary_text: str | None = None
    generation_status: Literal["completed", "failed", "unavailable"]
    error_message: str | None = None


class RiskPredictionResponse(BaseModel):
    model_name: ModelName
    risk_score: float = Field(..., ge=0, le=1, examples=[0.68])
    predicted_class: Literal[0, 1] = Field(..., description="1 = high 10-year CVD risk (score >= 0.20)")
    risk_level: Literal["low", "moderate", "high"] = Field(..., examples=["high"])
    explanation: list[str] = Field(..., examples=[["Exercise induced angina increased the risk estimate."]])
    model_version: str = Field(..., examples=["framingham-cvd10-logistic_regression"])
    xai: XaiExplanation


class FactorEffect(BaseModel):
    factor: Literal["blood_pressure", "smoking", "cholesterol", "hdl", "glucose", "bmi", "heart_rate"]
    value: float = Field(..., description="Probability this factor adds to (or takes off) the typical person's estimate")


class PeerComparison(BaseModel):
    """From a typical study participant of the same age and sex to this patient."""

    count: int
    typical_risk: float
    effects: list[FactorEffect]


class ModelRange(BaseModel):
    """Middle 95% of the estimates from models refitted on resampled patients."""

    low: float
    high: float
    refits: int


class TrackRecord(BaseModel):
    """What happened to study participants whose held-out estimate was close to this one."""

    low: float
    high: float
    people: int
    events: int


class EstimateContext(BaseModel):
    available: bool
    reason: Literal["age_outside_study"] | None = None
    model_name: ModelName
    model_version: str
    risk_score: float
    risk_level: RiskBand
    peers: PeerComparison | None = None
    model_range: ModelRange | None = Field(None, description="Logistic regression only")
    track_record: TrackRecord | None = Field(None, description="Left out when too few people had a similar estimate")


class ScenarioInputs(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    inputs: RiskPredictionRequest


class ScenariosRequest(BaseModel):
    scenarios: list[ScenarioInputs] = Field(..., min_length=1, max_length=20)


class ScenarioScore(BaseModel):
    name: str
    risk_score: float
    risk_level: RiskBand
    model_version: str


class ScenariosResponse(BaseModel):
    results: list[ScenarioScore]


class BatchPredictionRowResult(BaseModel):
    row_number: int
    risk_score: float | None = None
    predicted_class: int | None = None
    risk_level: str | None = None
    explanation: list[str] | None = None
    xai: XaiExplanation | None = None
    model_version: str | None = None
    status: Literal["success", "failed"]
    error_message: str | None = None


class BatchPredictionSummary(BaseModel):
    total_rows: int
    successful_rows: int
    failed_rows: int


class BatchPredictionResponse(BaseModel):
    model_name: ModelName
    summary: BatchPredictionSummary
    results: list[BatchPredictionRowResult]


class ModelInfo(BaseModel):
    name: ModelName
    display_name: str
    description: str


class ModelListResponse(BaseModel):
    models: list[ModelInfo]


class ConfusionMatrix(BaseModel):
    true_negative: int
    false_positive: int
    false_negative: int
    true_positive: int


class CrossValidationMetrics(BaseModel):
    folds: int
    auc_roc_mean: float
    auc_roc_std: float
    brier_score_mean: float
    brier_score_std: float


class CalibrationMetrics(BaseModel):
    mean_predicted_risk: float
    observed_rate: float


class CutoffMetrics(BaseModel):
    decision_threshold: float
    sensitivity_recall: float
    specificity: float


class ModelMetricsResponse(BaseModel):
    model_name: ModelName
    evaluated_on: str = Field(..., description="Who the metrics are about. The studies differ, so models from two studies are not ranked.")
    accuracy: float
    precision: float
    sensitivity_recall: float
    specificity: float
    f1_score: float
    auc_roc: float
    brier_score: float
    decision_threshold: float
    cross_validation: CrossValidationMetrics | None = None
    calibration_metrics: CalibrationMetrics | None = None
    moderate_cutoff: CutoffMetrics | None = None
    confusion_matrix: ConfusionMatrix


class ModelMetricsListResponse(BaseModel):
    metrics: list[ModelMetricsResponse]


class DatasetSummary(BaseModel):
    dataset_name: str
    input_features: list[str]
    target: str
    rows: int
    positive_rate: float
    missing_values: dict[str, int]


# --- Admin monitoring ---


class FairnessGroup(BaseModel):
    group: str
    sample_size: int
    events: int
    observed_rate: float
    predicted_rate: float
    calibration_status: Literal["in_line", "underestimates", "overestimates", "not_enough_data"]
    sensitivity: float | None = Field(..., description="Share of people with an event who were flagged high risk")
    false_positive_rate: float | None
    sensitivity_gap: float | None = Field(..., description="Compared with the group where most events were found")
    sensitivity_status: Literal["in_line", "misses_more", "not_enough_data"]


class FairnessAttribute(BaseModel):
    attribute: str
    label: str
    groups: list[FairnessGroup]


class FairnessResponse(BaseModel):
    model_name: ModelName
    sample_size: int
    folds: int
    decision_threshold: float
    min_group_events: int
    sensitivity_gap_limit: float
    attributes: list[FairnessAttribute]


class DriftRecord(BaseModel):
    """One assessment's inputs, with no patient identifiers. What its model did not read may be missing."""

    day: date
    sex: float
    age: float
    current_smoker: float
    bp_meds: float
    prevalent_stroke: float
    diabetes: float
    tot_chol: float
    sys_bp: float
    dia_bp: float
    glucose: float
    cigs_per_day: float | None = None
    prevalent_hyp: float | None = None
    bmi: float | None = None
    heart_rate: float | None = None
    hdl: float | None = None
    prevalent_chd: float | None = None


class DriftRequest(BaseModel):
    model_name: ModelName = "logistic_regression"
    records: list[DriftRecord]


class DriftBin(BaseModel):
    label: str
    training: float
    current: float


class DriftFeature(BaseModel):
    feature: str
    label: str
    kind: Literal["numeric", "binary"]
    training_mean: float
    training_min: float
    training_max: float
    current_mean: float | None
    outside_training: int
    psi: float | None
    status: Literal["stable", "moderate", "significant", "not_enough_data"]
    distribution: list[DriftBin]


class DriftWeek(BaseModel):
    week: date
    records: int
    means: dict[str, float]


class DriftResponse(BaseModel):
    model_name: ModelName
    training_size: int
    current_size: int
    left_out: int = Field(..., description="Assessments saved before one of this model's inputs was asked for")
    min_records: int
    ready: bool
    psi_moderate: float
    psi_significant: float
    records_outside_training: int
    features: list[DriftFeature]
    trend: list[DriftWeek]


# --- Framingham FasterRisk score card (from feature/framingham-fasterrisk) ---


class FraminghamRiskRequest(BaseModel):
    """Patient inputs for the Framingham score card. Only fields used by the card are required."""

    male: Literal[0, 1] | None = Field(None, description="1 = male; 0 = female", examples=[1])
    age: float | None = Field(None, ge=0, le=120, examples=[52])
    currentSmoker: Literal[0, 1] | None = Field(None, examples=[1])
    cigsPerDay: float | None = Field(None, ge=0, description="Cigarettes smoked per day", examples=[15])
    BPMeds: Literal[0, 1] | None = Field(None, description="Takes blood pressure medication", examples=[0])
    prevalentStroke: Literal[0, 1] | None = Field(None, description="Has had a stroke", examples=[0])
    prevalentHyp: Literal[0, 1] | None = Field(None, description="Diagnosed with hypertension", examples=[1])
    diabetes: Literal[0, 1] | None = Field(None, examples=[0])
    totChol: float | None = Field(None, gt=0, description="Total cholesterol in mg/dL", examples=[230])
    sysBP: float | None = Field(None, gt=0, description="Systolic blood pressure in mmHg", examples=[145])
    diaBP: float | None = Field(None, gt=0, description="Diastolic blood pressure in mmHg", examples=[90])
    BMI: float | None = Field(None, gt=0, examples=[27.5])
    heartRate: float | None = Field(None, gt=0, description="Resting heart rate in bpm", examples=[75])
    glucose: float | None = Field(None, gt=0, description="Glucose in mg/dL", examples=[85])


class FraminghamCardItem(BaseModel):
    label: str
    field: str
    threshold: float
    points: int


class FraminghamCardLine(FraminghamCardItem):
    applies: bool = Field(..., description="Whether the patient meets this rule and gets its points")
    risk_if_not_applied: float | None = Field(
        None, ge=0, le=1, description="Estimated risk if only this line did not apply (None when it does not apply)"
    )


class FraminghamScoreToRisk(BaseModel):
    total_points: int
    risk: float


class FraminghamScoreBand(BaseModel):
    level: Literal["low", "moderate", "high"]
    min_points: int
    max_points: int | None = Field(None, description="None for the open-ended top band")


class FraminghamGroupStats(BaseModel):
    patients: int
    events: int
    rate: float
    ci_low: float
    ci_high: float


class FraminghamScoreGroup(BaseModel):
    """Observed 10-year event rate for a range of totals, on training and test patients."""

    label: str
    min_points: int
    max_points: int | None = None
    band: Literal["low", "moderate", "high"]
    training: FraminghamGroupStats
    test: FraminghamGroupStats


class FraminghamScoreCardResponse(BaseModel):
    name: str
    description: str
    dataset: str
    outcome: str
    intercept: float
    multiplier: float
    items: list[FraminghamCardItem]
    score_to_risk: list[FraminghamScoreToRisk]
    bands: list[FraminghamScoreBand] = Field(default_factory=list)
    score_groups: list[FraminghamScoreGroup] = Field(default_factory=list)
    metrics: dict[str, float]


class FraminghamRiskResponse(BaseModel):
    total_points: int
    risk: float = Field(..., ge=0, le=1, description="Estimated 10-year risk (the card's outcome)")
    risk_level: Literal["low", "moderate", "high"]
    breakdown: list[FraminghamCardLine]


MAX_SIMULATION_SCENARIOS = 20


class FraminghamScenario(BaseModel):
    name: str = Field(..., min_length=1, max_length=64, examples=["baseline"])
    inputs: FraminghamRiskRequest


class FraminghamSimulationRequest(BaseModel):
    """Several named input sets scored by the same card in one call (what-if simulation)."""

    scenarios: list[FraminghamScenario] = Field(..., min_length=1, max_length=MAX_SIMULATION_SCENARIOS)

    @model_validator(mode="after")
    def unique_names(self) -> "FraminghamSimulationRequest":
        names = [scenario.name for scenario in self.scenarios]
        if len(names) != len(set(names)):
            raise ValueError("scenario names must be unique")
        return self


class FraminghamScenarioResult(FraminghamRiskResponse):
    name: str


class FraminghamSimulationResponse(BaseModel):
    results: list[FraminghamScenarioResult]
