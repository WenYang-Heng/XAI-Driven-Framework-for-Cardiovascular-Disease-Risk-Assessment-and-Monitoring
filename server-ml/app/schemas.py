from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


ModelName = Literal["xgboost", "random_forest", "neural_network", "logistic_regression", "fasterrisk"]


class RiskPredictionRequest(BaseModel):
    model_name: ModelName = Field("logistic_regression", description="ML model to use for prediction")
    sex: Literal[0, 1] = Field(..., description="1 = male; 0 = female", examples=[1])
    age: int = Field(..., ge=18, le=100, examples=[55])
    current_smoker: Literal[0, 1] = Field(..., description="1 = currently smokes", examples=[1])
    cigs_per_day: float = Field(..., ge=0, le=100, description="Cigarettes smoked per day", examples=[10])
    bp_meds: Literal[0, 1] = Field(..., description="1 = on blood pressure medication", examples=[0])
    prevalent_stroke: Literal[0, 1] = Field(..., description="1 = previous stroke", examples=[0])
    prevalent_hyp: Literal[0, 1] = Field(..., description="1 = diagnosed hypertension", examples=[1])
    diabetes: Literal[0, 1] = Field(..., description="1 = diabetic", examples=[0])
    tot_chol: float = Field(..., ge=80, le=700, description="Total cholesterol in mg/dL", examples=[240])
    sys_bp: float = Field(..., ge=70, le=300, description="Systolic blood pressure in mmHg", examples=[145])
    dia_bp: float = Field(..., ge=40, le=160, description="Diastolic blood pressure in mmHg", examples=[90])
    bmi: float = Field(..., ge=12, le=70, description="Body mass index in kg/m2", examples=[27.5])
    heart_rate: float = Field(..., ge=30, le=200, description="Resting heart rate in bpm", examples=[75])
    glucose: float = Field(..., ge=40, le=500, description="Glucose in mg/dL", examples=[85])


class ModelScore(BaseModel):
    model_name: ModelName
    risk_score: float = Field(..., ge=0, le=1)
    risk_level: Literal["low", "moderate", "high"]
    total_points: int | None = None


class ModelScoresResponse(BaseModel):
    scores: list[ModelScore]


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


NonDomainCategory = Literal["normal", "above_normal", "well_above_normal", "unknown"]
YesNo = Literal["yes", "no"]


class NonDomainPredictionRequest(BaseModel):
    age: int = Field(..., ge=18, le=120, examples=[45])
    sex: Literal["female", "male"] = Field(..., examples=["male"])
    height_cm: float = Field(..., ge=120, le=220, examples=[170])
    weight_kg: float = Field(..., ge=30, le=200, examples=[75])
    systolic_bp: float = Field(..., ge=80, le=220, examples=[130])
    diastolic_bp: float = Field(..., ge=40, le=140, examples=[85])
    cholesterol_category: NonDomainCategory = Field("unknown", examples=["normal"])
    glucose_category: NonDomainCategory = Field("unknown", examples=["normal"])
    smoking_status: YesNo = Field("no", examples=["no"])
    physical_activity: YesNo = Field("yes", examples=["yes"])
    alcohol_intake: YesNo = Field("no", examples=["no"])

    @model_validator(mode="after")
    def validate_blood_pressure(self) -> "NonDomainPredictionRequest":
        if self.diastolic_bp >= self.systolic_bp:
            raise ValueError("diastolic_bp must be lower than systolic_bp")
        return self


class NonDomainTopFactor(BaseModel):
    feature: str
    user_friendly_label: str
    direction: Literal["increased_risk", "decreased_risk"]
    importance: float
    importance_percentage: float | None = None
    plain_language: str
    input_value: float


class NonDomainExplanation(BaseModel):
    method: str
    top_factors: list[NonDomainTopFactor]
    supporting_method: str | None = None
    lime_top_factors: list[NonDomainTopFactor] | None = None
    consistency_note: str | None = None
    fallback_reason: str | None = None
    lime_fallback_reason: str | None = None


class NonDomainPredictionResponse(BaseModel):
    risk_score: float = Field(..., ge=0, le=1)
    risk_percentage: float = Field(..., ge=0, le=100)
    risk_category: Literal["low", "moderate", "high"]
    confidence_level: Literal["low", "medium", "high"]
    estimated_inputs: dict[str, float | int]
    missing_inputs: list[str]
    explanation: NonDomainExplanation
    model_used: str
    disclaimer: str


class NonDomainSimulationRequest(BaseModel):
    baseline: NonDomainPredictionRequest
    scenario: NonDomainPredictionRequest

    @model_validator(mode="after")
    def validate_fixed_inputs(self) -> "NonDomainSimulationRequest":
        for field in ("age", "sex", "height_cm"):
            if getattr(self.baseline, field) != getattr(self.scenario, field):
                raise ValueError(f"{field} cannot change between baseline and scenario")
        return self


class NonDomainSimulationPoint(BaseModel):
    risk_score: float = Field(..., ge=0, le=1)
    risk_percentage: float = Field(..., ge=0, le=100)
    risk_category: Literal["low", "moderate", "high"]


class NonDomainSimulationChange(BaseModel):
    lever: str
    label: str
    from_value: str
    to_value: str
    risk_score_alone: float = Field(..., ge=0, le=1)
    risk_change_alone: float


class NonDomainPathwayStep(BaseModel):
    """Risk after applying this change on top of all earlier steps (best-first order)."""

    lever: str
    label: str
    risk_score: float = Field(..., ge=0, le=1)
    risk_percentage: float = Field(..., ge=0, le=100)
    risk_change: float


class NonDomainContribution(BaseModel):
    """Signed contribution of one factor group to the model output.

    Units follow the explainer (probability for random forests, log-odds for boosted and
    linear models), so compare values within one response, not across models.
    """

    label: str
    baseline: float
    scenario: float


class NonDomainSimulationResponse(BaseModel):
    baseline: NonDomainSimulationPoint
    scenario: NonDomainSimulationPoint
    risk_change: float
    changes: list[NonDomainSimulationChange]
    pathway: list[NonDomainPathwayStep] = Field(default_factory=list)
    contributions: list[NonDomainContribution] = Field(default_factory=list)
    contribution_method: str | None = None
    risk_thresholds: dict[str, float] = Field(default_factory=dict)
    model_name: str | None = None
    scenario_explanation: NonDomainExplanation
    confidence_level: Literal["low", "medium", "high"]
    missing_inputs: list[str]
    model_used: str
    disclaimer: str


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


class ModelMetricsResponse(BaseModel):
    model_name: ModelName
    accuracy: float
    precision: float
    sensitivity_recall: float
    specificity: float
    f1_score: float
    auc_roc: float
    brier_score: float
    decision_threshold: float
    cross_validation: CrossValidationMetrics | None = None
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
