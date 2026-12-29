import type { ModelKey } from "../domain-expert/types";

export type RiskCounts = { total: number; low: number; moderate: number; high: number };

export type Overview = {
  days: number;
  clinician: RiskCounts;
  patient: RiskCounts;
  active_users: number;
  failed_runs: number;
  daily: { day: string; clinician: number; patient: number }[];
};

export type TargetMetric = "auc_roc" | "calibration_gap";

type MetricValues = Record<"auc_roc" | "sensitivity_recall" | "specificity", number> & {
  model_name: ModelKey;
  accuracy: number;
  brier_score: number | null;
};

export type ModelResult = MetricValues & {
  /** Who the results are about. Live results only. */
  evaluated_on?: string | null;
  below_target: TargetMetric[];
  /** Missing from results saved before it was measured. */
  calibration_metrics?: { mean_predicted_risk: number; observed_rate: number } | null;
  /** Live results only. */
  moderate_cutoff?: { decision_threshold: number; sensitivity_recall: number; specificity: number } | null;
  confusion_matrix: { true_negative: number; false_positive: number; false_negative: number; true_positive: number };
};

export type Performance = {
  source: "live" | "saved";
  measured_at: string;
  default_model: ModelKey;
  targets: Record<TargetMetric, number>;
  models: ModelResult[];
  reference: { name: string; citation: string; test_auc: number } | null;
  history: (MetricValues & { created_at: string })[];
};

export type FairnessGroup = {
  group: string;
  sample_size: number;
  events: number;
  observed_rate: number;
  predicted_rate: number;
  calibration_status: "in_line" | "underestimates" | "overestimates" | "not_enough_data";
  sensitivity: number | null;
  false_positive_rate: number | null;
  sensitivity_gap: number | null;
  sensitivity_status: "in_line" | "misses_more" | "not_enough_data";
};

export type FairnessAttribute = { attribute: string; label: string; groups: FairnessGroup[] };

export type Fairness = {
  model_name: ModelKey;
  sample_size: number;
  folds: number;
  decision_threshold: number;
  min_group_events: number;
  sensitivity_gap_limit: number;
  attributes: FairnessAttribute[];
};

export type DriftFeature = {
  feature: string;
  label: string;
  kind: "numeric" | "binary";
  training_mean: number;
  training_min: number;
  training_max: number;
  current_mean: number | null;
  outside_training: number;
  psi: number | null;
  status: "stable" | "moderate" | "significant" | "not_enough_data";
  distribution: { label: string; training: number; current: number }[];
};

export type Drift = {
  model_name: ModelKey;
  days: number;
  training_size: number;
  current_size: number;
  /** Older assessments without the inputs the Tehran model adds. */
  left_out: number;
  min_records: number;
  ready: boolean;
  psi_moderate: number;
  psi_significant: number;
  records_outside_training: number;
  features: DriftFeature[];
  trend: { week: string; records: number; means: Record<string, number> }[];
};

export type ChatOutcome = "ai_answer" | "prepared" | "off_topic" | "blocked" | "unavailable" | "emergency" | "limit_reached" | "error";
export type BlockedReason = "risk_figure" | "ldl_claim" | "exercise_limit" | "food_to_avoid" | "score_explanation";
export type FailureReason =
  | "no_key" | "timeout" | "no_connection" | "openai_limit" | "rejected" | "openai_error" | "cut_off" | "empty" | "other";

/** Counts only: nothing here can lead back to a person or a message. */
export type AiAssistant = {
  days: number;
  chat: Record<ChatOutcome, number> & { total: number };
  blocked_reasons: { reason: BlockedReason; count: number }[];
  requests: { total: number; unavailable: number };
  features: {
    feature: "chatbot" | "action_plan";
    requests: number;
    unavailable: number;
    typical_ms: number | null;
    slow_ms: number | null;
    tokens_each: number | null;
    cost_rm: number;
  }[];
  daily: { day: string; answered: number; not_answered: number }[];
  last_24_hours: { total: number; unavailable: number; main_reason: FailureReason | null };
  /** This calendar month, whatever period is chosen. */
  month: { cost_rm: number; budget_rm: number };
  alerts: ("ai_failing" | "budget")[];
  models: string[];
  requests_without_price: number;
};

export type LogCategory = "sign_in" | "assessment" | "patient" | "plan" | "batch" | "admin" | "other";

export type LogEntry = {
  log_id: string;
  timestamp: string;
  actor: string | null;
  actor_name: string | null;
  actor_email: string | null;
  actor_role: string | null;
  category: LogCategory;
  action: string;
  status: "success" | "failed";
  details: Record<string, unknown> | null;
};

export type LogPage = { items: LogEntry[]; total: number; page: number; page_size: number };

export type Report = {
  generated_at: string;
  days: number;
  overview: Overview;
  performance: Performance | null;
  fairness: Fairness | null;
  drift: Drift | null;
  unavailable: string[];
};
