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

  const fixed: FixedInputs = {
    userId,
    age: Number(item.age ?? 45),
    sex: item.sex === "male" || item.sex === 1 || item.sex === "1" ? "male" : "female",
    heightCm: numberOrNull(item.height_cm),
    diabetesHistory: item.diabetes_history ?? "unsure",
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

function toPayload(fixed: FixedInputs, inputs: ScenarioInputs) {
  return {
    user_id: fixed.userId,
    age: fixed.age,
    sex: fixed.sex,
    height_cm: fixed.heightCm,
    bp_input_type: "exact",
    systolic_bp: inputs.systolicBp,
    diastolic_bp: inputs.diastolicBp,
    bp_category: null,
    cholesterol_input_type: inputs.cholesterol === "unknown" ? "unknown" : "category",
    total_cholesterol: null,
    cholesterol_category: inputs.cholesterol === "unknown" ? null : inputs.cholesterol,
    glucose_category: inputs.glucose,
    diabetes_history: fixed.diabetesHistory,
    smoking_status: inputs.smoking ? "yes" : "no",
    activity_level: inputs.activityLevel,
    weight: inputs.weightKg,
    weight_category: "unsure",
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
    body: JSON.stringify({ baseline: toPayload(fixed, baseline), scenario: toPayload(fixed, scenario) }),
    signal,
  });
  if (!response.ok) {
    throw new Error("The simulator could not score this scenario. Please try again.");
  }
  return response.json();
}
