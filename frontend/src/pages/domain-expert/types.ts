export type ModelKey =
  | "tehran_network"
  | "random_forest"
  | "xgboost"
  | "logistic_regression"
  | "neural_network"
  /** Retired FasterRisk score card: only older assessments name it. */
  | "fasterrisk";

export type RiskLevel = "low" | "moderate" | "high";

export type FeatureKey =
  | "sex"
  | "age"
  | "current_smoker"
  | "cigs_per_day"
  | "bp_meds"
  | "prevalent_stroke"
  | "prevalent_chd"
  | "prevalent_hyp"
  | "diabetes"
  | "tot_chol"
  | "hdl"
  | "sys_bp"
  | "dia_bp"
  | "bmi"
  | "heart_rate"
  | "glucose";

export type HistoryKey =
  | "sex"
  | "current_smoker"
  | "cigs_per_day"
  | "bp_meds"
  | "prevalent_stroke"
  | "prevalent_chd"
  | "prevalent_hyp"
  | "diabetes";

export type DomainExpertUser = {
  id: string;
  email: string;
  fullName?: string;
  role?: string;
} | null;

// =========================
// Navigation
// =========================
export type NavKey = "home" | "patients" | "assessments" | "reviews" | "schedule" | "model";

// =========================
// Model output + XAI
// =========================
export type FeatureContribution = {
  feature: string;
  value: number;
};

export type XaiExplanation = {
  shap: {
    base_value: number;
    final_value: number;
    contributions: FeatureContribution[];
  };
  lime: {
    contributions: FeatureContribution[];
  };
  summary: string[];
};

export type PredictionResult = {
  model_name: ModelKey;
  risk_score: number;
  predicted_class: 0 | 1;
  risk_level: RiskLevel;
  explanation: string[];
  model_version: string;
  xai: XaiExplanation;
};

export type ModelPerformance = {
  model_name: ModelKey;
  /** Who the results are about: the models come from two studies. */
  evaluated_on?: string | null;
  accuracy: number;
  precision: number;
  sensitivity_recall: number;
  specificity: number;
  f1_score: number;
  auc_roc: number;
  brier_score?: number | null;
  decision_threshold?: number | null;
  cross_validation?: {
    folds: number;
    auc_roc_mean: number;
    auc_roc_std: number;
    brier_score_mean: number;
    brier_score_std: number;
  } | null;
  confusion_matrix: {
    true_negative: number;
    false_positive: number;
    false_negative: number;
    true_positive: number;
  };
};

export type GlobalShapFeatureImportance = {
  rank: number;
  feature: string;
  display_name?: string | null;
  mean_abs_shap: number;
};

export type GlobalShapExplanation = {
  global_explanation_id: string;
  model_id: string;
  dataset_name?: string | null;
  samples_explained?: number | null;
  explainer_type?: string | null;
  feature_importance: GlobalShapFeatureImportance[];
  summary_text?: string | null;
  generation_status?: string | null;
  generated_at?: string | null;
};

export type ModelSummary = {
  model_name: ModelKey;
  display_name: string;
  model_version?: string | null;
  dataset_name?: string | null;
  is_active?: boolean | null;
  is_default: boolean;
};

// =========================
// Clinician workflow (server-api /api/clinician)
// =========================
export type DataSource =
  | "clinician"
  | "clinician_verified"
  | "lab"
  | "self_reported"
  | "imported"
  | "date_of_birth";

export type Patient = {
  patient_case_id: string;
  patient_reference_id: string;
  display_name?: string | null;
  date_of_birth?: string | null;
  case_status: "active" | "archived";
  archived_at?: string | null;
  archive_reason?: string | null;
  assigned_clinician_id?: string | null;
  history_sources?: Partial<Record<HistoryKey, { source: DataSource; updated_at: string }>>;
  created_at?: string | null;
  updated_at?: string | null;
} & Partial<Record<HistoryKey, number | null>>;

export type PatientListItem = Patient & {
  latest_result_id?: string | null;
  latest_risk_score?: number | null;
  latest_risk_level?: RiskLevel | null;
  latest_safety?: ClinicalSafety | null;
  latest_assessed_at?: string | null;
  latest_review_status?: ReviewStatus | "unreviewed" | null;
};

export type Measurement = {
  measurement_id: string;
  measured_at: string;
  source: "clinician" | "lab" | "self_reported" | "imported";
  sys_bp?: number | null;
  dia_bp?: number | null;
  heart_rate?: number | null;
  height_cm?: number | null;
  weight_kg?: number | null;
  bmi?: number | null;
  tot_chol?: number | null;
  hdl?: number | null;
  glucose?: number | null;
  notes?: string | null;
  /** Set when the assessment this reading was taken for was marked as entered in error. */
  entered_in_error_at?: string | null;
};

export type MeasurementInput = Partial<
  Record<"sys_bp" | "dia_bp" | "heart_rate" | "height_cm" | "weight_kg" | "bmi" | "tot_chol" | "hdl" | "glucose", number>
> & { source?: Measurement["source"] };

export type PrefillField = {
  value: number | null;
  source: DataSource | null;
  recorded_at: string | null;
  days_old: number | null;
  stale: boolean;
};

export type Prefill = {
  patient_case_id: string;
  fields: Record<FeatureKey, PrefillField>;
  missing: FeatureKey[];
  stale: FeatureKey[];
  ready: boolean;
};

export type ModelAgreement = {
  available: boolean;
  scores: { model_name: ModelKey; risk_score: number; risk_level: RiskLevel; is_selected?: boolean }[];
  spread: number | null;
  agrees: boolean | null;
  message: string | null;
};

export type FactorKey =
  | "blood_pressure"
  | "smoking"
  | "cholesterol"
  | "hdl"
  | "glucose"
  | "bmi"
  | "heart_rate"
  /** Only when comparing with the average study participant: same-age peers share these. */
  | "age"
  | "sex"
  | "stroke"
  | "earlier_disease";

/** Puts an estimate in context. Worked out when the result is opened (server-ml services/estimate_context.py). */
export type EstimateContext = {
  available: boolean;
  reason?: "age_outside_study" | "model_changed" | "not_applicable" | "unavailable" | null;
  /** A typical study participant of the same age and sex, and what each factor adds or takes off (probability). */
  peers: { count: number; typical_risk: number; effects: { factor: FactorKey; value: number }[] } | null;
  /** Logistic regression only. */
  model_range: { low: number; high: number; refits: number } | null;
  /** Null when too few study participants had a similar estimate. */
  track_record: { low: number; high: number; people: number; events: number } | null;
};

export type AssessmentRunResponse = {
  result_id: string;
  request_id: string;
  /** Null for a quick assessment that isn't linked to a patient yet. */
  patient_case_id: string | null;
  patient_reference_id: string | null;
  model_name: ModelKey;
  prediction: PredictionResult;
  model_agreement: ModelAgreement;
  inputs: Prefill | null;
};

/** Guideline rules worked out by server-api from the saved inputs (services/clinical_safety.py). */
export type ClinicalSafety = {
  /** False when no percentage is shown: after heart disease or a stroke, or under 30. */
  score_applies: boolean;
  /** The category to act on: a guideline rule wins over the model's band. Null when there is not enough data for one. */
  risk_category: RiskLevel | null;
  /** Most urgent first. */
  alerts: { code: string; severity: "urgent" | "warning" | "info"; title: string; message: string }[];
};

export type ReviewStatus = "draft" | "signed_off";

export type ClinicalAction = "none" | "lifestyle" | "start_or_adjust_medication" | "refer" | "further_tests";

export type Review = {
  feedback_id: string;
  result_id: string;
  expert_id: string;
  clinician_risk_level?: RiskLevel | null;
  agreement_level?: number | null;
  is_clinically_acceptable?: boolean | null;
  confidence_level?: number | null;
  flagged_features?: FeatureKey[] | null;
  clinical_action?: ClinicalAction | null;
  feedback_comment?: string | null;
  use_for_future_retraining?: boolean | null;
  follow_up_on?: string | null;
  review_status: ReviewStatus;
  signed_off_at?: string | null;
  created_at?: string | null;
};

export type ReviewInput = {
  clinician_risk_level?: RiskLevel | null;
  agreement_level?: number | null;
  is_clinically_acceptable?: boolean | null;
  confidence_level?: number | null;
  flagged_features: FeatureKey[];
  clinical_action?: ClinicalAction | null;
  feedback_comment?: string | null;
  use_for_future_retraining: boolean;
  follow_up_on?: string | null;
  sign_off: boolean;
};

export type AssessmentDetail = {
  outcome: "cvd_10y" | "cleveland_disease" | "unknown";
  result_id: string;
  request_id: string;
  model_name: ModelKey;
  model_version?: string | null;
  risk_score: number;
  predicted_class: 0 | 1;
  risk_level: RiskLevel;
  /** Null for outcomes other than 10-year CVD. */
  safety?: ClinicalSafety | null;
  explanation?: string[] | null;
  xai?: XaiExplanation | null;
  assessed_at: string;
  user_id?: string | null;
  patient_case_id: string | null;
  input_features?: Partial<Record<FeatureKey, number>> | null;
  input_sources?: Partial<Record<FeatureKey, { source: DataSource | null; recorded_at: string | null; stale: boolean }>> | null;
  visit_label?: string | null;
  feature_set?: string | null;
  patient: Patient | null;
  reviews: Review[];
  my_review: Review | null;
  entered_in_error_at?: string | null;
  entered_in_error_reason?: string | null;
};

export type AssessmentListItem = {
  outcome: AssessmentDetail["outcome"];
  result_id: string;
  model_name: ModelKey;
  risk_score: number;
  risk_level: RiskLevel;
  /** Null for outcomes other than 10-year CVD. */
  safety?: ClinicalSafety | null;
  assessed_at: string;
  patient_case_id: string | null;
  patient_reference_id?: string | null;
  display_name?: string | null;
  visit_label?: string | null;
  input_features?: Partial<Record<FeatureKey, number>> | null;
  review_status: ReviewStatus | "unreviewed";
  clinical_action?: ClinicalAction | null;
  clinician_risk_level?: RiskLevel | null;
  signed_off_at?: string | null;
  follow_up_on?: string | null;
  /** Kept in the record, but left out of trends, worklists and pre-fill. */
  entered_in_error_at?: string | null;
  entered_in_error_reason?: string | null;
};

export type AssessmentFilters = {
  limit?: number;
  offset?: number;
  status?: ReviewStatus | "unreviewed";
  risk_level?: RiskLevel;
  patient_case_id?: string;
  unlinked?: boolean;
  q?: string;
};

export type Overview = {
  counts: {
    assessments_this_month: number;
    assessments_last_month: number;
    active_patients: number;
    awaiting_sign_off: number;
    high_risk_this_month: number;
    without_patient: number;
  };
  needs_review: AssessmentListItem[];
  rising_risk: (AssessmentListItem & { previous_risk_score: number; previous_risk_level: RiskLevel; change: number })[];
  follow_ups: (AssessmentListItem & { days_until: number; overdue: boolean })[];
  risk_mix: Record<RiskLevel, number>;
  recent: AssessmentListItem[];
};

export type PatientDetail = {
  patient: Patient;
  measurements: Measurement[];
  assessments: AssessmentListItem[];
};
