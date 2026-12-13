import { API_BASE_URL } from "../../domain-expert/constants";
import type { AssessmentHistoryItem, XaiTopFactor } from "../assessment-history/AssessmentHistoryPage";

export type Category = "normal" | "above_normal" | "well_above_normal" | "unknown";
export type ActivityLevel = "low" | "medium" | "high";
export type RiskLevel = "low" | "moderate" | "high";

/** The modifiable inputs the patient risk model actually uses. */
export type ScenarioInputs = {
  systolicBp: number;
  diastolicBp: number;
  weightKg: number;
  cholesterol: Category;
  glucose: Category;
  smoking: boolean;
  activityLevel: ActivityLevel;
  alcohol: boolean;
};

/** Inputs that cannot change in a what-if scenario. */
export type FixedInputs = {
  userId: string;
  age: number;
  sex: "female" | "male";
  heightCm: number | null;
  diabetesHistory: string;
  diagnosedHypertension: "yes" | "no" | "unsure" | null;
  /** How much the patient smokes, from the assessment; sent only while the scenario keeps smoking. */
  cigarettesPerDay: "under_10" | "10_or_more" | null;
  /**
   * Values the assessment did not have. The controls still start from a placeholder number (so they never
   * show NaN), but the API is told the value is unknown until the patient moves that control, so the score
   * uses the same stand-ins as the Risk Explorer instead of a made-up reading.
   */
  unknown: { systolic: boolean; diastolic: boolean; weight: boolean };
  bpCategory: "normal" | "above_normal" | "well_above_normal" | null;
  weightCategory: "healthy" | "overweight" | "obese" | "unsure";
};

export type SimulationPoint = {
  risk_score: number;
  risk_percentage: number;
  risk_category: RiskLevel;
};

export type SimulationChange = {
  lever: string;
  label: string;
  from_value: string;
  to_value: string;
  risk_score_alone: number;
  risk_change_alone: number;
};

export type SimulationPathwayStep = {
  lever: string;
  label: string;
  risk_score: number;
  risk_percentage: number;
  risk_change: number;
};

export type SimulationContribution = {
  label: string;
  baseline: number;
  scenario: number;
};

export type SimulationWarning = {
  code: string;
  lever: string | null;
  severity: "danger" | "caution" | "info";
  title: string;
  message: string;
};

export type SimulationResult = {
  prediction_source: "ml_model" | "screening_fallback";
  fallback_reason?: string | null;
  baseline: SimulationPoint;
  scenario: SimulationPoint;
  risk_change: number;
  changes: SimulationChange[];
  pathway: SimulationPathwayStep[];
  contributions: SimulationContribution[];
  contribution_method: string | null;
  risk_thresholds: { moderate?: number; high?: number };
  model_name: string | null;
  safety_warnings: SimulationWarning[];
  scenario_top_factors: XaiTopFactor[];
  confidence_level: "low" | "medium" | "high";
  missing_inputs: string[];
  disclaimer: string;
};

const BP_CATEGORY_SYSTOLIC: Record<string, number> = {
  normal: 115,
  above_normal: 135,
  well_above_normal: 155,
};

function asCategory(value: unknown): Category | null {
  return value === "normal" || value === "above_normal" || value === "well_above_normal" || value === "unknown"
    ? value
    : null;
}

function cholesterolCategory(item: AssessmentHistoryItem): Category {
  const category = asCategory(item.cholesterol_category);
  if (category) return category;
  const total = item.total_cholesterol;
  if (typeof total === "number") {
    if (total >= 240) return "well_above_normal";
    if (total >= 200) return "above_normal";
    return "normal";
  }
  return "unknown";
}

function glucoseCategory(item: AssessmentHistoryItem): Category {
  const category = asCategory(item.glucose_category);
  if (category && category !== "unknown") return category;
  if (item.diabetes_history === "no") return "normal";
  if (item.diabetes_history === "prediabetes") return "above_normal";
  if (item.diabetes_history === "yes") return "well_above_normal";
  return "unknown";
}

/** Read the saved assessment into fixed + modifiable inputs for the simulator. */
export function inputsFromAssessment(item: AssessmentHistoryItem, userId: string) {
  const systolic =
    numberOrNull(item.systolic_bp) ??
    numberOrNull(item.estimated_inputs?.systolic_bp) ??
    BP_CATEGORY_SYSTOLIC[item.bp_category ?? ""] ??
    125;
  // Same estimate server-api uses when diastolic is missing.
  const diastolic = numberOrNull(item.diastolic_bp) ?? Math.round(Math.max(40, Math.min(140, systolic * 0.65)));
  const activity = item.activity_level === "low" || item.activity_level === "medium" || item.activity_level === "high"
    ? item.activity_level
    : item.activity_level === "no"
      ? "low"
      : "high";

  const bpCategory = item.bp_category;
  const weightCategory = item.weight_category;
  const fixed: FixedInputs = {
    userId,
    age: Number(item.age ?? 45),
    sex: item.sex === "male" || item.sex === 1 || item.sex === "1" ? "male" : "female",
    heightCm: numberOrNull(item.height_cm),
    diabetesHistory: item.diabetes_history ?? "unsure",
    diagnosedHypertension: item.diagnosed_hypertension ?? null,
    cigarettesPerDay: item.smoking_status === "yes" ? item.cigarettes_per_day ?? null : null,
    unknown: {
      systolic: numberOrNull(item.systolic_bp) === null,
      diastolic: numberOrNull(item.diastolic_bp) === null,
      weight: numberOrNull(item.weight) === null,
    },
    bpCategory:
      bpCategory === "normal" || bpCategory === "above_normal" || bpCategory === "well_above_normal" ? bpCategory : null,
    weightCategory:
      weightCategory === "healthy" || weightCategory === "overweight" || weightCategory === "obese" ? weightCategory : "unsure",
  };
  const inputs: ScenarioInputs = {
    systolicBp: Math.round(systolic),
    diastolicBp: Math.round(diastolic),
    weightKg: Math.round(numberOrNull(item.weight) ?? 70),
    cholesterol: cholesterolCategory(item),
    glucose: glucoseCategory(item),
    smoking: item.smoking_status === "yes",
    activityLevel: activity,
    alcohol: item.alcohol_intake === "yes",
  };
  return { fixed, inputs, hasWeight: numberOrNull(item.weight) !== null };
}

function numberOrNull(value: unknown): number | null {
  const number = typeof value === "string" ? Number(value) : value;
  return typeof number === "number" && Number.isFinite(number) ? number : null;
}

/** `start` is the baseline: a placeholder value the patient has not moved is sent as unknown. */
function toPayload(fixed: FixedInputs, inputs: ScenarioInputs, start: ScenarioInputs) {
  const systolicUnknown = fixed.unknown.systolic && inputs.systolicBp === start.systolicBp;
  const diastolicUnknown = fixed.unknown.diastolic && inputs.diastolicBp === start.diastolicBp;
  const weightUnknown = fixed.unknown.weight && inputs.weightKg === start.weightKg;
  const bpUnknown = systolicUnknown && diastolicUnknown;

  return {
    user_id: fixed.userId,
    age: fixed.age,
    sex: fixed.sex,
    height_cm: fixed.heightCm,
    bp_input_type: bpUnknown ? (fixed.bpCategory ? "category" : "unknown") : "exact",
    // Systolic is not on the score card; a placeholder only feeds the safety checks.
    systolic_bp: bpUnknown ? null : inputs.systolicBp,
    diastolic_bp: bpUnknown || diastolicUnknown ? null : inputs.diastolicBp,
    bp_category: bpUnknown ? fixed.bpCategory : null,
    diagnosed_hypertension: fixed.diagnosedHypertension,
    cigarettes_per_day: inputs.smoking ? fixed.cigarettesPerDay : null,
    cholesterol_input_type: inputs.cholesterol === "unknown" ? "unknown" : "category",
    total_cholesterol: null,
    cholesterol_category: inputs.cholesterol === "unknown" ? null : inputs.cholesterol,
    glucose_category: inputs.glucose,
    diabetes_history: fixed.diabetesHistory,
    smoking_status: inputs.smoking ? "yes" : "no",
    activity_level: inputs.activityLevel,
    weight: weightUnknown ? null : inputs.weightKg,
    weight_category: weightUnknown ? fixed.weightCategory : "unsure",
    alcohol_intake: inputs.alcohol ? "yes" : "no",
  };
}

export async function simulateScenario(
  fixed: FixedInputs,
  baseline: ScenarioInputs,
  scenario: ScenarioInputs,
  signal?: AbortSignal,
): Promise<SimulationResult> {
  const response = await fetch(`${API_BASE_URL}/api/patient-assessments/simulate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ baseline: toPayload(fixed, baseline, baseline), scenario: toPayload(fixed, scenario, baseline) }),
    signal,
  });
  if (!response.ok) {
    throw new Error((await errorMessage(response)) ?? "The simulator could not score this scenario. Please try again.");
  }
  return response.json();
}

/** The API's patient-facing message (`detail.message`, e.g. on 503 SCORING_UNAVAILABLE), if it sent one. */
async function errorMessage(response: Response): Promise<string | null> {
  try {
    const body = (await response.json()) as { detail?: { message?: unknown } };
    const message = body?.detail?.message;
    return typeof message === "string" && message ? message : null;
  } catch {
    return null;
  }
}
