from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.features import required_inputs


# Models a stored result or a metrics report can name. "fasterrisk" (the FasterRisk score card) is kept in
# server-ml only as a benchmark, so older results and its metrics may still name it.
ModelName = Literal["tehran_network", "xgboost", "random_forest", "neural_network", "logistic_regression", "fasterrisk"]
# Models the app can run or set as the default.
ClinicalModelName = Literal["tehran_network", "xgboost", "random_forest", "neural_network", "logistic_regression"]
RiskLevel = Literal["low", "moderate", "high"]
UserRole = Literal["ADMIN", "DOMAIN_EXPERT", "GENERAL_USER"]
PatientCaseStatus = Literal["active", "archived"]
BatchRowStatus = Literal["success", "failed"]
PreviewRowStatus = Literal["valid", "invalid"]


class PatientSummary(BaseModel):
    id: str = Field(..., examples=["patient-001"])
    name: str = Field(..., examples=["Sample Patient"])
    age: int = Field(..., ge=0, examples=[52])
    risk_level: RiskLevel = Field(..., examples=["moderate"])


class ClinicalFeatures(BaseModel):
    sex: Literal[0, 1]
    age: int = Field(..., ge=18, le=100)
    current_smoker: Literal[0, 1]
    bp_meds: Literal[0, 1]
    prevalent_stroke: Literal[0, 1]
    prevalent_chd: Literal[0, 1]
    diabetes: Literal[0, 1]
    tot_chol: float = Field(..., ge=80, le=700)
    sys_bp: float = Field(..., ge=70, le=300)
    dia_bp: float = Field(..., ge=40, le=160)
    glucose: float = Field(..., ge=40, le=500)
    # Only some models read these. See features.required_inputs.
    hdl: float | None = Field(None, ge=10, le=200)
    cigs_per_day: float | None = Field(None, ge=0, le=100)
    prevalent_hyp: Literal[0, 1] | None = None
    bmi: float | None = Field(None, ge=12, le=70)
    heart_rate: float | None = Field(None, ge=30, le=200)


class PredictionRequest(ClinicalFeatures):
    user_id: UUID | None = None
    patient_reference_id: str | None = Field(None, max_length=64)
    assessment_date: date | None = None
    visit_label: str | None = Field(None, max_length=120)
    model_name: ClinicalModelName = Field("tehran_network")

    @model_validator(mode="after")
    def model_has_its_own_inputs(self) -> "PredictionRequest":
        missing = [name for name in required_inputs(self.model_name) if getattr(self, name) is None]
        if missing:
            raise ValueError(f"{self.model_name} also needs: {', '.join(missing)}")
        return self


class FeatureContribution(BaseModel):
    feature: str = Field(..., min_length=1)
    value: float


class ShapExplanation(BaseModel):
    base_value: float
    final_value: float
    contributions: list[FeatureContribution]


class LimeExplanation(BaseModel):
    contributions: list[FeatureContribution]


class XaiExplanation(BaseModel):
    shap: ShapExplanation
    lime: LimeExplanation
    summary: list[str] = Field(default_factory=list)


class PredictionResponse(BaseModel):
    model_name: ModelName
    risk_score: float = Field(..., ge=0, le=1)
    predicted_class: Literal[0, 1]
    risk_level: RiskLevel
    explanation: list[str] = Field(default_factory=list)
    model_version: str = Field(..., min_length=1)
    xai: XaiExplanation


class UserProfileRequest(BaseModel):
    user_id: UUID
    full_name: str | None = None
    email: str | None = None
    role: UserRole = "DOMAIN_EXPERT"


class UserProfileResponse(UserProfileRequest):
    created_at: datetime | None = None
    updated_at: datetime | None = None


class PatientCaseRequest(BaseModel):
    user_id: UUID
    patient_reference_id: str = Field(..., min_length=1, max_length=64)
    case_status: PatientCaseStatus = "active"


class PatientCaseResponse(BaseModel):
    patient_case_id: UUID
    patient_reference_id: str
    created_by: UUID | None = None
    case_status: PatientCaseStatus
    created_at: datetime | None = None
    updated_at: datetime | None = None


class DomainExpertFeedbackRequest(BaseModel):
    expert_id: UUID
    clinician_risk_level: RiskLevel | None = None
    agreement_level: int | None = Field(None, ge=1, le=5)
    is_clinically_acceptable: bool | None = None
    confidence_level: int | None = Field(None, ge=1, le=5)
    feedback_comment: str | None = Field(None, max_length=2000)
    use_for_future_retraining: bool = False


class DomainExpertFeedbackResponse(DomainExpertFeedbackRequest):
    feedback_id: UUID
    result_id: UUID
    created_at: datetime | None = None


class ModelInfo(BaseModel):
    name: ModelName
    display_name: str
    description: str


class ConfusionMatrix(BaseModel):
    true_negative: int = Field(..., ge=0)
    false_positive: int = Field(..., ge=0)
    false_negative: int = Field(..., ge=0)
    true_positive: int = Field(..., ge=0)


class CrossValidationMetrics(BaseModel):
    folds: int
    auc_roc_mean: float
    auc_roc_std: float
    brier_score_mean: float
    brier_score_std: float


class CalibrationMetrics(BaseModel):
    mean_predicted_risk: float = Field(..., ge=0, le=1)
    observed_rate: float = Field(..., ge=0, le=1)


class CutoffMetrics(BaseModel):
    decision_threshold: float = Field(..., ge=0, le=1)
    sensitivity_recall: float = Field(..., ge=0, le=1)
    specificity: float = Field(..., ge=0, le=1)


class ModelMetricsResponse(BaseModel):
    model_name: ModelName
    # Who the metrics are about: the Tehran and Framingham models were tested on different people.
    evaluated_on: str | None = None
    accuracy: float = Field(..., ge=0, le=1)
    precision: float = Field(..., ge=0, le=1)
    sensitivity_recall: float = Field(..., ge=0, le=1)
    specificity: float = Field(..., ge=0, le=1)
    f1_score: float = Field(..., ge=0, le=1)
    auc_roc: float = Field(..., ge=0, le=1)
    brier_score: float | None = Field(None, ge=0, le=1)
    decision_threshold: float | None = Field(None, ge=0, le=1)
    cross_validation: CrossValidationMetrics | None = None
    calibration_metrics: CalibrationMetrics | None = None
    moderate_cutoff: CutoffMetrics | None = None
    confusion_matrix: ConfusionMatrix


class ModelMetricsListResponse(BaseModel):
    metrics: list[ModelMetricsResponse] = Field(default_factory=list)


class GlobalShapFeatureImportance(BaseModel):
    rank: int = Field(..., ge=1)
    feature: str = Field(..., min_length=1)
    display_name: str | None = None
    mean_abs_shap: float = Field(..., ge=0, allow_inf_nan=False)


class GlobalShapModelInfo(BaseModel):
    model_name: ModelName
    display_name: str | None = None
    model_version: str | None = None


class GlobalShapExplanationResponse(BaseModel):
    global_explanation_id: UUID | str
    model_id: UUID | str
    dataset_name: str | None = None
    samples_explained: int | None = Field(None, ge=0)
    explainer_type: str | None = None
    explanation_scope: str | None = None
    feature_importance: list[GlobalShapFeatureImportance] = Field(default_factory=list)
    beeswarm_data: object | None = None
    dependence_data: object | None = None
    summary_text: str | None = None
    generation_status: str | None = None
    generated_at: datetime | None = None
    updated_at: datetime | None = None
    ml_models: GlobalShapModelInfo | None = None


class BatchPredictionRowResult(BaseModel):
    row_number: int = Field(..., ge=1)
    patient_reference_id: str | None = Field(None, max_length=64)
    risk_score: float | None = Field(None, ge=0, le=1)
    predicted_class: Literal[0, 1] | None = None
    risk_level: RiskLevel | None = None
    explanation: list[str] | None = None
    xai: XaiExplanation | None = None
    model_version: str | None = None
    status: BatchRowStatus
    error_message: str | None = None


class BatchPredictionSummary(BaseModel):
    total_rows: int = Field(..., ge=0)
    successful_rows: int = Field(..., ge=0)
    failed_rows: int = Field(..., ge=0)


class BatchPredictionResponse(BaseModel):
    model_name: ModelName
    summary: BatchPredictionSummary
    results: list[BatchPredictionRowResult]


PatientReferenceMode = Literal["csv_column", "auto_generate", "single_case"]


class BatchUploadResponse(BaseModel):
    success: bool
    upload_id: UUID


class BatchPreviewRequest(BaseModel):
    upload_id: UUID
    user_id: UUID | None = None
    model_name: ClinicalModelName
    patient_reference_mode: PatientReferenceMode = "csv_column"
    single_patient_reference_id: str | None = Field(None, max_length=64)


class BatchPreviewRow(BaseModel):
    row_number: int = Field(..., ge=1)
    patient_reference_id: str | None = Field(None, max_length=64)
    status: PreviewRowStatus
    errors: list[str] = Field(default_factory=list)
    will_create_patient_case: bool = False
    existing_patient_case_id: UUID | None = None


class BatchPreviewResponse(BaseModel):
    success: bool
    upload_id: UUID
    summary: dict[str, int]
    rows: list[BatchPreviewRow]


class BatchConfirmRequest(BaseModel):
    user_id: UUID | None = None
    model_name: ClinicalModelName
    patient_reference_mode: PatientReferenceMode = "csv_column"
    single_patient_reference_id: str | None = Field(None, max_length=64)


class ActivityLogEntry(BaseModel):
    log_id: UUID | str
    timestamp: datetime
    actor: UUID | str | None = None
    actor_name: str | None = None
    actor_email: str | None = None
    actor_role: str | None = None
    category: str
    action: str
    entity_type: str | None = None
    entity_id: UUID | str | None = None
    status: Literal["success", "failed"]
    details: dict | None = None


class ActivityLogResponse(BaseModel):
    success: bool
    items: list[ActivityLogEntry] = Field(default_factory=list)
    total: int = Field(..., ge=0)
    page: int = Field(..., ge=1)
    page_size: int = Field(..., ge=1, le=100)


class MonitoringReportRequest(BaseModel):
    days: int = Field(30, ge=1, le=365)


PatientSex = Literal["female", "male"]
PatientInputType = Literal["exact", "category", "unknown"]
BpCategory = Literal["normal", "above_normal", "well_above_normal"]
CholesterolCategory = Literal["normal", "above_normal", "well_above_normal"]
DiabetesHistory = Literal["no", "prediabetes", "yes", "unsure"]
SmokingStatus = Literal["no", "yes"]
ActivityLevel = Literal["low", "medium", "high"]
WeightCategory = Literal["healthy", "overweight", "obese", "unsure"]
PatientRiskLevel = Literal["low", "moderate", "high"]
PatientConfidenceLevel = Literal["low", "medium", "high"]
GlucoseCategory = Literal["normal", "above_normal", "well_above_normal", "unknown"]
YesNo = Literal["yes", "no"]
CigarettesPerDay = Literal["under_10", "10_or_more"]
HypertensionDiagnosis = Literal["yes", "no", "unsure"]


class PatientAssessmentRequest(BaseModel):
    user_id: str
    age: int = Field(..., ge=18, le=120)
    sex: PatientSex
    height_cm: float | None = Field(None, ge=120, le=220)
    bp_input_type: PatientInputType
    systolic_bp: float | None = Field(None, ge=70, le=300)
    diastolic_bp: float | None = Field(None, ge=40, le=160)
    bp_category: BpCategory | None = None
    cholesterol_input_type: PatientInputType
    total_cholesterol: float | None = Field(None, ge=80, le=700)
    cholesterol_category: CholesterolCategory | None = None
    glucose_category: GlucoseCategory = "unknown"
    diabetes_history: DiabetesHistory = "unsure"
    smoking_status: SmokingStatus = "no"
    activity_level: ActivityLevel = "medium"
    weight: float | None = Field(None, ge=20, le=350)
    weight_category: WeightCategory = "unsure"
    alcohol_intake: YesNo = "no"
    # Asked only when smoking_status is "yes"; cleared otherwise. Optional so older clients still work.
    cigarettes_per_day: CigarettesPerDay | None = None
    diagnosed_hypertension: HypertensionDiagnosis | None = None
    # A saved check-in for the Tehran model (PatientCheckInRequest), as the simulator and the chat start from it.
    risk_model: Literal["tehran_network"] | None = None
    hdl_cholesterol: float | None = Field(None, ge=10, le=200)
    fasting_glucose: float | None = Field(None, ge=40, le=500)
    bp_medication: YesNo | None = None
    earlier_heart_disease: YesNo | None = None
    earlier_stroke: YesNo | None = None

    @model_validator(mode="after")
    def tehran_answers_are_complete(self) -> "PatientAssessmentRequest":
        if self.risk_model is None:
            return self
        needed = ("systolic_bp", "diastolic_bp", "total_cholesterol", "hdl_cholesterol", "fasting_glucose", "bp_medication", "earlier_heart_disease", "earlier_stroke")
        if missing := [name for name in needed if getattr(self, name) is None]:
            raise ValueError(f"the Tehran model also needs: {', '.join(missing)}")
        if self.diabetes_history not in ("yes", "no"):
            raise ValueError("the Tehran model needs a yes or no for diabetes")
        if self.hdl_cholesterol >= self.total_cholesterol:
            raise ValueError("hdl_cholesterol must be lower than total_cholesterol")
        return self

    @model_validator(mode="after")
    def validate_input_modes(self) -> "PatientAssessmentRequest":
        if self.smoking_status != "yes":
            self.cigarettes_per_day = None
        if self.bp_input_type == "exact" and self.systolic_bp is None:
            raise ValueError("systolic_bp is required when bp_input_type is exact")
        if self.bp_input_type == "category" and self.bp_category is None:
            raise ValueError("bp_category is required when bp_input_type is category")
        if self.cholesterol_input_type == "exact" and self.total_cholesterol is None:
            raise ValueError("total_cholesterol is required when cholesterol_input_type is exact")
        if self.cholesterol_input_type == "category" and self.cholesterol_category is None:
            raise ValueError("cholesterol_category is required when cholesterol_input_type is category")
        if self.diastolic_bp is not None and self.systolic_bp is not None and self.diastolic_bp >= self.systolic_bp:
            raise ValueError("diastolic_bp must be lower than systolic_bp")
        return self


class PatientCheckInRequest(BaseModel):
    """A check-in for the clinicians' Tehran model. Every answer is needed and readings are exact (mg/dL), never a range or a guess.
    The limits are the clinician's (ClinicalFeatures)."""

    risk_model: Literal["tehran_network"]
    user_id: str
    age: int = Field(..., ge=18, le=100)
    sex: PatientSex
    height_cm: float = Field(..., ge=120, le=220)
    weight: float = Field(..., ge=20, le=350)
    systolic_bp: float = Field(..., ge=70, le=300)
    diastolic_bp: float = Field(..., ge=40, le=160)
    bp_medication: YesNo
    total_cholesterol: float = Field(..., ge=80, le=700)
    hdl_cholesterol: float = Field(..., ge=10, le=200)
    fasting_glucose: float = Field(..., ge=40, le=500)
    diabetes_history: YesNo
    earlier_heart_disease: YesNo
    earlier_stroke: YesNo
    smoking_status: SmokingStatus
    activity_level: ActivityLevel
    alcohol_intake: YesNo

    @model_validator(mode="after")
    def readings_fit_together(self) -> "PatientCheckInRequest":
        if self.diastolic_bp >= self.systolic_bp:
            raise ValueError("diastolic_bp must be lower than systolic_bp")
        if self.hdl_cholesterol >= self.total_cholesterol:
            raise ValueError("hdl_cholesterol must be lower than total_cholesterol")
        return self


class PatientSimulationRequest(BaseModel):
    """What-if simulation: the patient's current inputs and a modified scenario.

    Nothing is persisted; both are scored by the same model so the change is comparable.
    """

    baseline: PatientAssessmentRequest
    scenario: PatientAssessmentRequest

    @model_validator(mode="after")
    def validate_fixed_inputs(self) -> "PatientSimulationRequest":
        # Diagnoses are fixed too: the card counts a hypertension diagnosis, and a diabetes diagnosis
        # is managed with a doctor (it only counts as removable in the best achievable estimate).
        for field in (
            "user_id", "age", "sex", "height_cm", "diagnosed_hypertension", "diabetes_history",
            "risk_model", "hdl_cholesterol", "bp_medication", "earlier_heart_disease", "earlier_stroke",
        ):
            if getattr(self.baseline, field) != getattr(self.scenario, field):
                raise ValueError(f"{field} cannot change between baseline and scenario")
        return self


class PatientSimulationPoint(BaseModel):
    risk_score: float = Field(..., ge=0, le=1)
    risk_percentage: float = Field(..., ge=0, le=100)
    risk_category: PatientRiskLevel
    total_points: int | None = None


class PatientSimulationChange(BaseModel):
    lever: str
    label: str
    from_value: str
    to_value: str
    risk_score_alone: float = Field(..., ge=0, le=1)
    risk_change_alone: float
    points_removed: int = 0
    effect: Literal[-1, 0, 1] = Field(0, description="Which way this change moves the estimate on its own")
    rank: int = Field(1, ge=1, description="Where to start: most points removed first; ties by distance to the cut-off, then a fixed order")
    small_crossing: bool = False


class PatientSimulationCrossing(BaseModel):
    """A card line that flipped on a small change, e.g. BMI 25.1 -> 24.9."""

    lever: str
    field: str
    label: str
    threshold: float
    from_value: float
    to_value: float


class PatientSimulationBest(BaseModel):
    """Every changeable card line below its cut-off; sex, age and a hypertension diagnosis stay."""

    risk_score: float = Field(..., ge=0, le=1)
    risk_percentage: float = Field(..., ge=0, le=100)
    risk_category: PatientRiskLevel
    total_points: int
    with_your_doctor: list[str] = Field(default_factory=list, description="Factors that need a doctor to reach (diabetes, diastolic 100+)")


class PatientSimulationCardLine(BaseModel):
    factor: str
    field: str
    label: str
    threshold: float
    points: int
    modifiable: bool
    baseline_applies: bool
    scenario_applies: bool


class PatientSimulationPathwayStep(BaseModel):
    lever: str
    label: str
    risk_score: float = Field(..., ge=0, le=1)
    risk_percentage: float = Field(..., ge=0, le=100)
    risk_change: float


class PatientSimulationContribution(BaseModel):
    label: str
    baseline: float
    scenario: float


class PatientSimulationWarning(BaseModel):
    """Safety/realism flag on a what-if scenario. `lever` is None for whole-scenario warnings."""

    code: str
    lever: str | None = None
    severity: Literal["danger", "caution", "info"]
    title: str
    message: str


class PatientSimulationResponse(BaseModel):
    success: bool = True
    prediction_source: Literal["score_card", "tehran_network"] = "score_card"
    card_version: str | None = None
    baseline: PatientSimulationPoint
    scenario: PatientSimulationPoint
    risk_change: float
    baseline_risk: float = Field(..., ge=0, le=1)
    scenario_risk: float = Field(..., ge=0, le=1)
    # None for the Tehran model: there are no agreed targets to work a best estimate out from.
    best_achievable_risk: float | None = Field(..., ge=0, le=1)
    best_achievable: PatientSimulationBest | None
    delta_pp: float = Field(..., description="Scenario minus baseline, in percentage points")
    small_crossing: bool = False
    small_crossings: list[PatientSimulationCrossing] = Field(default_factory=list)
    card_lines: list[PatientSimulationCardLine] = Field(default_factory=list)
    unscored_changes: list[str] = Field(default_factory=list, description="Changed habits the card does not use")
    changes: list[PatientSimulationChange]
    pathway: list[PatientSimulationPathwayStep] = Field(default_factory=list)
    contributions: list[PatientSimulationContribution] = Field(default_factory=list)
    contribution_method: str | None = None
    risk_thresholds: dict[str, float] = Field(default_factory=dict)
    model_name: str | None = None
    safety_warnings: list[PatientSimulationWarning] = Field(default_factory=list)
    scenario_top_factors: list[dict[str, Any]] = Field(default_factory=list)
    confidence_level: PatientConfidenceLevel | None
    missing_inputs: list[str]
    disclaimer: str


class PatientAssessmentPrediction(BaseModel):
    # None when no percentage applies; the level is None too when there is not enough data for one.
    risk_score: float | None = Field(..., ge=0, le=1)
    risk_level: PatientRiskLevel | None
    # The score card's count of missing answers. None for the Tehran model: every answer is given, and nothing says how sure one estimate is.
    confidence_level: PatientConfidenceLevel | None
    prediction_method: str
    estimated_inputs: dict[str, float | None]
    missing_inputs: list[str]
    explanation: list[str] | dict[str, Any]


class PatientAssessmentResponse(BaseModel):
    success: bool
    assessment_id: str | None = None
    assessment_input_id: str | None = None
    prediction: PatientAssessmentPrediction


ActionPriority = Literal["low", "medium", "high"]
ActionDifficulty = Literal["easy", "moderate", "hard"]
ReminderRepeat = Literal[
    "once",
    "daily",
    "weekly",
    "custom",
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]
ReminderStatus = Literal["scheduled", "completed"]
ReminderNotificationChannel = Literal["email", "in_app", "none"]
ReminderCustomMode = Literal["interval", "selected_days"]
ReminderCustomUnit = Literal["minutes", "hours", "days", "weeks"]


ActionPlanBarrier = Literal["busy", "low_energy", "cost", "forgetful", "motivation"]
ActionPlanDiet = Literal["halal", "vegetarian"]


class ActionPlanScreening(BaseModel):
    """Pre-exercise safety questions (yes = True). Any "yes" keeps exercise light and shows a see-a-doctor banner."""

    chest_pain: bool = False  # chest pain or pressure on exertion
    fainting: bool = False  # fainting or near-fainting
    breathlessness: bool = False  # unexplained breathlessness
    palpitations: bool = False
    heart_disease_or_stroke: bool = False  # known heart disease or stroke
    advised_no_exercise: bool = False  # a doctor has advised avoiding exercise


class ActionPlanPreferences(BaseModel):
    """Answers from the 'Tailor your plan' questionnaire shown before generating.

    Barriers and diets are multi-select; an empty `diets` list means no dietary preference.
    """

    time_per_day: Literal["5-10", "15-20", "30+"] = "15-20"
    main_barriers: list[ActionPlanBarrier] = Field(default_factory=lambda: ["busy"], min_length=1, max_length=5)
    readiness: Literal["start_small", "somewhat_ready", "very_ready"] = "somewhat_ready"
    diets: list[ActionPlanDiet] = Field(default_factory=list, max_length=2)
    # None for plans saved before the safety questions were added.
    screening: ActionPlanScreening | None = None
    # Optional: "Do you take medicine your doctor prescribed for blood pressure, cholesterol or diabetes?"
    takes_prescribed_medicine: bool | None = None

    @model_validator(mode="before")
    @classmethod
    def accept_single_choice_answers(cls, data: Any) -> Any:
        """Older clients and saved plans sent one `main_barrier` and one `diet`."""
        if not isinstance(data, dict):
            return data
        data = dict(data)
        if "main_barriers" not in data and "main_barrier" in data:
            data["main_barriers"] = [data.pop("main_barrier")]
        if "diets" not in data and "diet" in data:
            diet = data.pop("diet")
            data["diets"] = [] if diet in (None, "no_preference") else [diet]
        for key in ("main_barriers", "diets"):
            if isinstance(data.get(key), list):
                data[key] = list(dict.fromkeys(data[key]))  # drop duplicates, keep order
        return data


class ActionPlanGenerateRequest(BaseModel):
    assessment_id: str
    # Identity comes from the bearer token; older clients still send user_id, which must match it.
    user_id: str | None = None
    regenerate: bool = False
    preferences: ActionPlanPreferences | None = None


class ActionPlanItemRequest(BaseModel):
    # Optional: must match the signed-in user when sent (older clients).
    user_id: str | None = None


class ActionPlanReviewRequest(BaseModel):
    # The clinician chosen by a patient who has no doctor yet.
    doctor_id: UUID | None = None


Weekday = Literal["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


class ActionPlanItemPayload(BaseModel):
    title: str
    priority: ActionPriority
    factor: str
    difficulty: ActionDifficulty
    reason: str
    timeframe: str
    specific_examples: list[str]
    next_step: str
    barrier_plan: str
    measure: str
    status: str = "not_started"
    # Which flagged risk factor the item addresses (e.g. "blood_pressure"), or "general". Used to order
    # items by the model's SHAP drivers and to swap an item for another one about the same factor.
    factor_key: str = "general"
    # Exercise / Diet / Habits. None means "derive from factor_key" (see action_plan_pillars).
    pillar: Literal["exercise", "diet", "habits"] | None = None
    # The action's one goal: what, how often and on which days (no days for a one-off task). Stored as `goal`
    # with the other per-item extras in generation_metadata; the user can step it up later.
    target: str = ""
    sessions_per_week: int = Field(3, ge=1, le=7)
    suggested_days: list[Weekday] = Field(default_factory=list, max_length=7)
    # Barriers from the questionnaire this action's barrier plan addresses ("Helps with" on the card).
    helps_with: list[ActionPlanBarrier] = Field(default_factory=list, max_length=5)
    # Other risk drivers this action also addresses (merged by the planner so every driver has an action without
    # going over the item cap). Stored with the other per-item extras in generation_metadata.item_meta.
    also_covers: list[str] = Field(default_factory=list, max_length=4)
    # Set only on fixed, hand-written templates the AI must never write (e.g. "medicine_adherence").
    template_id: str | None = None
    # Who wrote the text: the AI, a vetted template, or the patient's doctor (stored in action_items.source).
    source: Literal["ai", "template", "doctor"] = "ai"
    # Doctor items are locked: the patient can't swap or remove them and they carry over when the plan is regenerated.
    locked: bool = False
    # Guideline passages the item is based on: {source_name, page, section}. Kept in the plan's
    # generation_metadata (action_items has no column for it) and re-attached when the plan is read.
    guideline_sources: list[dict[str, Any]] = Field(default_factory=list)


class ActionPlanPayload(BaseModel):
    title: str
    summary: str
    # The AI writes at most 6 (its schema); locked doctor items carried over may add a few more.
    items: list[ActionPlanItemPayload] = Field(..., min_length=2, max_length=10)
    disclaimer: str


# ---------- Clinician review of action plans (stage 5) ----------

ReviewReasonCode = Literal["wrong_factor", "wrong_number", "unsafe", "doesnt_fit", "too_generic"]
ReviewStatus = Literal["reviewed", "reviewed_with_changes", "please_book_visit"]


class DoctorGoalInput(BaseModel):
    target: str = Field(..., min_length=1, max_length=80)
    sessions_per_week: int = Field(1, ge=1, le=7)
    suggested_days: list[Weekday] = Field(default_factory=list, max_length=7)


class DoctorItemFields(BaseModel):
    """An action's text and goal as a doctor writes it. On edit, fields left out keep their current value."""

    title: str | None = Field(None, min_length=1, max_length=120)
    reason: str | None = Field(None, max_length=600)
    next_step: str | None = Field(None, min_length=1, max_length=300)
    barrier_plan: str | None = Field(None, max_length=300)
    measure: str | None = Field(None, max_length=120)
    timeframe: str | None = Field(None, max_length=60)
    specific_examples: list[str] | None = Field(None, max_length=4)
    priority: ActionPriority | None = None
    difficulty: ActionDifficulty | None = None
    pillar: Literal["exercise", "diet", "habits"] | None = None
    factor_key: str | None = Field(None, max_length=40)
    goal: DoctorGoalInput | None = None


class DoctorFeedback(BaseModel):
    """Why the doctor changed the plan: the accuracy dataset (action_item_feedback)."""

    reason_codes: list[ReviewReasonCode] = Field(default_factory=list, max_length=5)
    comment: str | None = Field(None, max_length=1000)


class DoctorItemCreate(DoctorItemFields, DoctorFeedback):
    title: str = Field(..., min_length=1, max_length=120)
    next_step: str = Field(..., min_length=1, max_length=300)
    pillar: Literal["exercise", "diet", "habits"]


class DoctorItemUpdate(DoctorItemFields, DoctorFeedback):
    pass


class PlanReviewRequest(BaseModel):
    status: ReviewStatus
    note_to_patient: str | None = Field(None, max_length=1000)


class ActionPlanGenerateResponse(BaseModel):
    action_plan: dict


ChatRole = Literal["user", "assistant"]


class ChatbotHistoryMessage(BaseModel):
    role: ChatRole
    content: str = Field(..., min_length=1, max_length=500)
    # The reply showed a what-if card, so "why?" and "how do I get there?" are about that scenario.
    what_if_card: bool = False


class ChatbotMessageRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=500)
    page_context: dict[str, Any] = Field(default_factory=lambda: {"page": "unknown"})
    conversation_history: list[ChatbotHistoryMessage] = Field(default_factory=list, max_length=6)
    # The last what-if card's levers, sent back for follow-ups ("also", "instead", or a card chip).
    # Re-validated on the server; never trusted as patient data.
    what_if_levers: dict[str, Any] | None = None
    # True when the message comes from a what-if chip (merges with what_if_levers without "also").
    from_chip: bool = False


class ChatbotSource(BaseModel):
    """A guideline the reply cites (checked against the excerpts that were retrieved)."""

    name: str
    section: str = ""
    region: str = ""
    url: str = ""  # only for pages written for the public


class ChatbotChip(BaseModel):
    """A tappable suggestion. `from_chip` tells the client to send it with from_chip=true (a what-if chip)."""

    label: str
    message: str
    from_chip: bool = True


class ChatbotWhatIfChange(BaseModel):
    lever: str
    label: str
    from_value: str
    to_value: str
    change_text: str = Field(..., description="This change on its own, e.g. '9 percentage points lower'")
    rank: int
    small_crossing: bool = False
    effect: Literal[-1, 0, 1] = Field(0, description="Which way this change moves the estimate")
    worse: bool = Field(False, description="The change goes the unhealthy way (e.g. weight gain), whatever the score does")


class ChatbotWhatIf(BaseModel):
    """A scored what-if card. Every number comes from the simulator, shown as whole percentages."""

    method: Literal["score_card", "tehran_network"] = "score_card"
    assessment_id: str
    card_version: str | None = None
    levers: dict[str, dict[str, Any]] = Field(default_factory=dict)
    best_achievable_only: bool = False
    baseline_percentage: int
    scenario_percentage: int
    best_percentage: int | None
    baseline_label: str = Field(..., description="'85%', or '<1%' below half a percent")
    scenario_label: str
    best_label: str | None
    baseline_band: PatientRiskLevel
    scenario_band: PatientRiskLevel
    best_band: PatientRiskLevel | None
    change_text: str = Field(..., description="Change in percentage points, worked out from the shown whole percentages")
    change_direction: Literal[-1, 0, 1]
    natural_frequency: str
    changes: list[ChatbotWhatIfChange] = Field(default_factory=list)
    with_your_doctor: list[str] = Field(default_factory=list)
    small_crossings: list[PatientSimulationCrossing] = Field(default_factory=list)
    warnings: list[PatientSimulationWarning] = Field(default_factory=list)
    high_band_caveat: bool = False
    notes: list[str] = Field(default_factory=list)
    disclaimer: str
    # With two or more changes: which of them lowered or raised the estimate, in patient words.
    moved: list[str] = Field(default_factory=list)
    # Why a change did not move the score (cut-off not crossed, under 10 cigarettes, ...), in patient words.
    unchanged: list[str] = Field(default_factory=list)
    # When the check-in behind "now" was made.
    assessed_at: str | None = None


class ChatbotWhatIfTurn(BaseModel):
    """What happened to a what-if message, also when there is no card (unscored habits, clarification, errors)."""

    status: Literal["card", "unscored", "clarify", "no_assessment", "unavailable", "no_change"]
    assessment_id: str | None = None
    chips: list[ChatbotChip] = Field(default_factory=list)
    unscored: list[str] = Field(default_factory=list)
    salt_substitute: bool = False
    notes: list[str] = Field(default_factory=list)
    # Patient-facing sentences: what was left out of the estimate, and why (LDL, someone else, medicine, ...).
    explanations: list[str] = Field(default_factory=list)


class ChatbotMessageResponse(BaseModel):
    reply: str
    suggested_questions: list[str]
    sources: list[ChatbotSource] = Field(default_factory=list)
    what_if: ChatbotWhatIf | None = None
    what_if_turn: ChatbotWhatIfTurn | None = None
    # A possible medical emergency: fixed 999 guidance, with no suggestions, sources or what-if card.
    urgent: bool = False
    # False when links into the app (book, remind, open the plan) would have nothing to do with the reply.
    show_actions: bool = True
    # The links that fit the question, chosen by the server: book_appointment | new_reminder | open_action_plan.
    actions: list[str] = Field(default_factory=list)


class ReminderRequest(BaseModel):
    user_id: str
    title: str = Field(..., min_length=1, max_length=160)
    description: str | None = Field(None, max_length=500)
    reminder_time: str
    linked_item: str | None = Field(None, max_length=160)
    repeat_interval: ReminderRepeat = "once"
    custom_mode: ReminderCustomMode | None = None
    custom_interval: int | None = Field(None, gt=0)
    custom_unit: ReminderCustomUnit | None = None
    selected_days: list[ReminderRepeat] = Field(default_factory=list)
    email_enabled: bool = True
    notification_channel: ReminderNotificationChannel = "email"
    # IANA name from the patient's browser, e.g. "Asia/Kuala_Lumpur": daily and weekday repeats follow local days.
    timezone: str | None = Field(None, max_length=64)

    @model_validator(mode="after")
    def validate_repeat_settings(self) -> "ReminderRequest":
        _check_timezone(self.timezone)
        if _is_before_current_minute(_parse_reminder_datetime(self.reminder_time)):
            raise ValueError("reminder_time must not be earlier than the current time")
        if self.repeat_interval != "custom":
            return self
        if self.custom_mode == "interval":
            if self.custom_interval is None or self.custom_unit is None:
                raise ValueError("custom_interval and custom_unit are required for custom interval reminders")
        elif self.custom_mode == "selected_days":
            valid_days = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
            if not self.selected_days or any(day not in valid_days for day in self.selected_days):
                raise ValueError("selected_days must include at least one weekday")
        else:
            raise ValueError("custom_mode is required when repeat_interval is custom")
        return self


class ReminderUpdateRequest(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=160)
    description: str | None = Field(None, max_length=500)
    reminder_time: str | None = None
    linked_item: str | None = Field(None, max_length=160)
    repeat_interval: ReminderRepeat | None = None
    custom_mode: ReminderCustomMode | None = None
    custom_interval: int | None = Field(None, gt=0)
    custom_unit: ReminderCustomUnit | None = None
    selected_days: list[ReminderRepeat] | None = None
    status: ReminderStatus | None = None
    email_enabled: bool | None = None
    notification_channel: ReminderNotificationChannel | None = None
    timezone: str | None = Field(None, max_length=64)

    @model_validator(mode="after")
    def validate_reminder_time(self) -> "ReminderUpdateRequest":
        _check_timezone(self.timezone)
        if self.reminder_time and _is_before_current_minute(_parse_reminder_datetime(self.reminder_time)):
            raise ValueError("reminder_time must not be earlier than the current time")
        return self


class ReminderTestEmailRequest(BaseModel):
    to_email: str | None = Field(None, max_length=254)
    recipient_name: str | None = Field(None, max_length=120)

    @model_validator(mode="after")
    def validate_to_email(self) -> "ReminderTestEmailRequest":
        if self.to_email and ("@" not in self.to_email or "." not in self.to_email.split("@")[-1]):
            raise ValueError("to_email must be a valid email address")
        return self


class ReminderResponse(BaseModel):
    reminder: dict


def _parse_reminder_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _check_timezone(value: str | None) -> None:
    if value is None:
        return
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ValueError("timezone must be an IANA timezone name such as Asia/Kuala_Lumpur") from error


def _is_before_current_minute(value: datetime) -> bool:
    selected_minute = value.replace(second=0, microsecond=0)
    current_minute = datetime.now(UTC).replace(second=0, microsecond=0)
    return selected_minute < current_minute


# =========================
# CLINICIAN WORKFLOW
# =========================
BinaryFlag = Literal[0, 1]
DataSource = Literal["clinician", "clinician_verified", "lab", "self_reported", "imported"]
MeasurementSource = Literal["clinician", "lab", "self_reported", "imported"]
ClinicalAction = Literal["none", "lifestyle", "start_or_adjust_medication", "refer", "further_tests"]
ReviewStatus = Literal["draft", "signed_off"]


class PatientHistory(BaseModel):
    sex: BinaryFlag | None = None
    current_smoker: BinaryFlag | None = None
    cigs_per_day: float | None = Field(None, ge=0, le=100)
    bp_meds: BinaryFlag | None = None
    prevalent_stroke: BinaryFlag | None = None
    prevalent_chd: BinaryFlag | None = None
    prevalent_hyp: BinaryFlag | None = None
    diabetes: BinaryFlag | None = None


class PatientProfileCreate(PatientHistory):
    clinician_id: UUID
    patient_reference_id: str | None = Field(None, max_length=64)
    display_name: str | None = Field(None, max_length=120)
    date_of_birth: date | None = None
    history_source: DataSource = "clinician"


class PatientProfileUpdate(PatientHistory):
    clinician_id: UUID
    display_name: str | None = Field(None, max_length=120)
    date_of_birth: date | None = None
    history_source: DataSource = "clinician"


class MeasurementCreate(BaseModel):
    recorded_by: UUID | None = None
    measured_at: datetime | None = None
    sys_bp: float | None = Field(None, ge=70, le=300)
    dia_bp: float | None = Field(None, ge=40, le=160)
    heart_rate: float | None = Field(None, ge=30, le=200)
    height_cm: float | None = Field(None, ge=100, le=250)
    weight_kg: float | None = Field(None, ge=25, le=300)
    bmi: float | None = Field(None, ge=12, le=70)
    tot_chol: float | None = Field(None, ge=80, le=700)
    hdl: float | None = Field(None, ge=10, le=200)
    glucose: float | None = Field(None, ge=40, le=500)
    source: MeasurementSource = "clinician"
    notes: str | None = Field(None, max_length=1000)


class AssessmentCreate(BaseModel):
    submission_id: UUID | None = None
    clinician_id: UUID
    # Today's readings are committed with a successful prediction.
    measurement: MeasurementCreate | None = None
    # History values the clinician confirmed or corrected during the visit.
    history: PatientHistory | None = None
    # Research mode only: otherwise the admin-selected default model is used.
    model_name: ClinicalModelName | None = None
    visit_label: str | None = Field(None, max_length=120)


class ClinicalReviewRequest(BaseModel):
    clinician_id: UUID
    clinician_risk_level: RiskLevel | None = None
    agreement_level: int | None = Field(None, ge=1, le=5)
    is_clinically_acceptable: bool | None = None
    confidence_level: int | None = Field(None, ge=1, le=5)
    flagged_features: list[str] = Field(default_factory=list)
    clinical_action: ClinicalAction | None = None
    feedback_comment: str | None = Field(None, max_length=2000)
    use_for_future_retraining: bool = False
    follow_up_on: date | None = None
    sign_off: bool = False


class QuickAssessmentCreate(BaseModel):
    """An assessment that is not tied to a patient yet (every input entered by hand)."""

    clinician_id: UUID
    features: dict[str, float]
    visit_label: str | None = Field(None, max_length=120)


class LinkAssessmentRequest(BaseModel):
    clinician_id: UUID
    patient_case_id: UUID


# Records are corrected, never deleted, so every correction must say why.
CorrectionReason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class ArchivePatientRequest(BaseModel):
    clinician_id: UUID
    reason: CorrectionReason


class RestorePatientRequest(BaseModel):
    clinician_id: UUID


class EnteredInErrorRequest(BaseModel):
    clinician_id: UUID
    reason: CorrectionReason


class DefaultModelRequest(BaseModel):
    admin_id: UUID | None = None
    model_name: ClinicalModelName


# =========================
# APPOINTMENTS
# =========================
# Field names follow frontend/src/lib/appointments/types.ts. Bodies never carry a user id: the signed-in account
# comes from the bearer token, and unknown fields (e.g. user_id, patient_name) are rejected.

ClockTime = Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]
AppointmentReminderOffset = Literal["day", "hour"]
ClinicAppointmentStatus = Literal["completed", "cancelled", "no_show"]


class _AppointmentBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _check_time_range(start: str | None, end: str | None) -> None:
    if start is not None and end is not None and start >= end:
        raise ValueError("Each time range needs a start time before its end time.")


class AppointmentBookRequest(_AppointmentBody):
    # The clinician chosen for a first booking. A patient who already has a doctor can leave it out.
    doctor_id: UUID | None = None
    starts_at: AwareDatetime
    reason: str = Field(..., min_length=1, max_length=500)
    patient_notes: str | None = Field(None, max_length=2000)
    reminder_offsets: list[AppointmentReminderOffset] = Field(default_factory=list, max_length=2)
    email: bool = False
    # Browser IANA timezone: reminder text shows the patient's local time.
    timezone: str | None = Field(None, max_length=64)

    @model_validator(mode="after")
    def validate_timezone(self) -> "AppointmentBookRequest":
        _check_timezone(self.timezone)
        return self


class AppointmentRescheduleRequest(_AppointmentBody):
    starts_at: AwareDatetime
    timezone: str | None = Field(None, max_length=64)

    @model_validator(mode="after")
    def validate_timezone(self) -> "AppointmentRescheduleRequest":
        _check_timezone(self.timezone)
        return self


class AppointmentCancelRequest(_AppointmentBody):
    reason: str = Field("", max_length=300)


class AppointmentUpdateRequest(_AppointmentBody):
    status: ClinicAppointmentStatus | None = None
    doctor_notes: str | None = Field(None, max_length=2000)


class DoctorProfileUpdateRequest(_AppointmentBody):
    specialty: str = Field(..., max_length=120)
    clinic_name: str = Field(..., max_length=200)
    clinic_address: str = Field(..., max_length=400)
    timezone: str = Field(..., min_length=1, max_length=64)
    accepting_new_patients: bool

    @model_validator(mode="after")
    def validate_timezone(self) -> "DoctorProfileUpdateRequest":
        _check_timezone(self.timezone)
        return self


class ScheduleSettingsInput(_AppointmentBody):
    slot_minutes: int = Field(..., ge=10, le=120)
    buffer_minutes: int = Field(..., ge=0, le=60)
    min_notice_minutes: int = Field(..., ge=0, le=10_080)
    booking_window_days: int = Field(..., ge=1, le=365)
    cancel_cutoff_hours: int = Field(..., ge=0, le=168)


class AvailabilityRuleInput(_AppointmentBody):
    weekday: int = Field(..., ge=0, le=6)  # 0 = Sunday, as in JavaScript Date#getDay
    start_time: ClockTime
    end_time: ClockTime

    @model_validator(mode="after")
    def validate_range(self) -> "AvailabilityRuleInput":
        _check_time_range(self.start_time, self.end_time)
        return self


class AvailabilitySaveRequest(_AppointmentBody):
    settings: ScheduleSettingsInput
    rules: list[AvailabilityRuleInput] = Field(..., max_length=70)


class AvailabilityExceptionInput(_AppointmentBody):
    date: date
    kind: Literal["unavailable", "extra"]
    start_time: ClockTime | None = None
    end_time: ClockTime | None = None
    note: str | None = Field(None, max_length=300)

    @model_validator(mode="after")
    def validate_times(self) -> "AvailabilityExceptionInput":
        if (self.start_time is None) != (self.end_time is None):
            raise ValueError("Give both a start and an end time, or neither for a whole day.")
        if self.kind == "extra" and self.start_time is None:
            raise ValueError("Extra hours need a start and an end time.")
        _check_time_range(self.start_time, self.end_time)
        return self


class AvailabilityPreviewRequest(_AppointmentBody):
    rules: list[AvailabilityRuleInput] | None = Field(None, max_length=70)
    exceptions: list[AvailabilityExceptionInput] | None = Field(None, max_length=200)
