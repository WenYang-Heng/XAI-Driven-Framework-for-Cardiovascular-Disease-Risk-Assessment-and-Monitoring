import { API_BASE_URL } from "../../domain-expert/constants";
import type { AssessmentHistoryItem } from "../assessment-history/AssessmentHistoryPage";

export type Category = "normal" | "above_normal" | "well_above_normal" | "unknown";
export type ActivityLevel = "low" | "medium" | "high";
export type RiskLevel = "low" | "moderate" | "high";

export type WeightCategory = "healthy" | "overweight" | "obese" | "unsure";

/**
 * The inputs a scenario can change: only the 5 changeable lines of the 8-rule score card
 * (smoking 10+ a day, diastolic BP 100+, BMI 25+, total cholesterol 200+, blood sugar 126+).
 * Systolic BP is not on the card; it is kept for the BP target and the safety checks.
 */
export type ScenarioInputs = {
  systolicBp: number;
  diastolicBp: number;
  /** Used when height is known (BMI from height + weight). */
  weightKg: number;
  /** Used when height is unknown: the card then reads BMI from this category. */
  weightCategory: WeightCategory;
  /** Exact total cholesterol (mg/dL) when the assessment had one; otherwise null and `cholesterol` is used. */
  cholesterolMgdl: number | null;
  cholesterol: Category;
  glucose: Category;
  smoking: boolean;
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
  /** Habits the card does not use: sent unchanged (they are guidance only, never a control). */
  activityLevel: "low" | "medium" | "high";
  alcohol: boolean;
};

export type SimulationPoint = {
  risk_score: number;
  risk_percentage: number;
  risk_category: RiskLevel;
  total_points?: number | null;
};

export type SimulationChange = {
  lever: string;
  label: string;
  from_value: string;
  to_value: string;
  risk_score_alone: number;
  risk_change_alone: number;
  points_removed: number;
  /** Where to start: 1 = first (most points removed; ties by distance to the cut-off, then a fixed order). */
  rank: number;
  small_crossing: boolean;
};

export type SimulationCrossing = {
  lever: string;
  field: string;
  label: string;
  threshold: number;
  from_value: number;
  to_value: number;
};

export type SimulationBest = {
  risk_score: number;
  risk_percentage: number;
  risk_category: RiskLevel;
  total_points: number;
  /** Factors only reachable with a doctor: "blood_pressure" (diastolic 100+), "glucose" (diagnosed diabetes). */
  with_your_doctor: string[];
};

export type SimulationCardLine = {
  factor: string;
  field: string;
  label: string;
  threshold: number;
  points: number;
  modifiable: boolean;
  baseline_applies: boolean;
  scenario_applies: boolean;
};

export type SimulationPathwayStep = {
  lever: string;
  label: string;
  risk_score: number;
  risk_percentage: number;
  risk_change: number;
};

export type SimulationWarning = {
  code: string;
  lever: string | null;
  severity: "danger" | "caution" | "info";
  title: string;
  message: string;
};

export type SimulationResult = {
  prediction_source: "score_card";
  card_version: string | null;
  baseline: SimulationPoint;
  scenario: SimulationPoint;
  risk_change: number;
  baseline_risk: number;
  scenario_risk: number;
  best_achievable_risk: number;
  best_achievable: SimulationBest;
  delta_pp: number;
  small_crossing: boolean;
  small_crossings: SimulationCrossing[];
  card_lines: SimulationCardLine[];
  unscored_changes: string[];
  changes: SimulationChange[];
  pathway: SimulationPathwayStep[];
  risk_thresholds: { moderate?: number; high?: number };
  model_name: string | null;
  safety_warnings: SimulationWarning[];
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
  const activityLevel = item.activity_level === "low" || item.activity_level === "medium" || item.activity_level === "high"
    ? item.activity_level
    : item.activity_level === "no"
      ? "low"
      : "high";

  const bpCategory = item.bp_category;
  const weightCategory = item.weight_category;
  const exactCholesterol = item.cholesterol_input_type === "exact" ? numberOrNull(item.total_cholesterol) : null;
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
    activityLevel,
    alcohol: item.alcohol_intake === "yes",
  };
  const inputs: ScenarioInputs = {
    systolicBp: Math.round(systolic),
    diastolicBp: Math.round(diastolic),
    weightKg: Math.round(numberOrNull(item.weight) ?? 70),
    weightCategory:
      weightCategory === "healthy" || weightCategory === "overweight" || weightCategory === "obese" ? weightCategory : "unsure",
    cholesterolMgdl: exactCholesterol === null ? null : Math.round(exactCholesterol),
    cholesterol: cholesterolCategory(item),
    glucose: glucoseCategory(item),
    smoking: item.smoking_status === "yes",
  };
  return { fixed, inputs, hasWeight: numberOrNull(item.weight) !== null };
}

/**
 * A saved scenario on the current baseline. Older saves (before the 8-rule card) carry activity and
 * alcohol and lack the newer fields: only the fields a scenario can still change are taken over.
 */
export function normaliseInputs(saved: Partial<ScenarioInputs> | null | undefined, baseline: ScenarioInputs): ScenarioInputs {
  const next = { ...baseline };
  if (!saved || typeof saved !== "object") return next;
  if (typeof saved.systolicBp === "number") next.systolicBp = saved.systolicBp;
  if (typeof saved.diastolicBp === "number") next.diastolicBp = saved.diastolicBp;
  if (typeof saved.weightKg === "number") next.weightKg = saved.weightKg;
  if (saved.weightCategory && WEIGHT_CATEGORIES.includes(saved.weightCategory)) next.weightCategory = saved.weightCategory;
  if (typeof saved.cholesterolMgdl === "number" && baseline.cholesterolMgdl !== null) next.cholesterolMgdl = saved.cholesterolMgdl;
  if (saved.cholesterol && asCategory(saved.cholesterol)) next.cholesterol = saved.cholesterol;
  if (saved.glucose && asCategory(saved.glucose)) next.glucose = saved.glucose;
  // Smoking can only be stopped, never started.
  if (typeof saved.smoking === "boolean") next.smoking = baseline.smoking && saved.smoking;
  return next;
}

const WEIGHT_CATEGORIES: WeightCategory[] = ["healthy", "overweight", "obese", "unsure"];

function numberOrNull(value: unknown): number | null {
  const number = typeof value === "string" ? Number(value) : value;
  return typeof number === "number" && Number.isFinite(number) ? number : null;
}

/** `start` is the baseline: a placeholder value the patient has not moved is sent as unknown. */
function toPayload(fixed: FixedInputs, inputs: ScenarioInputs, start: ScenarioInputs) {
  const systolicUnknown = fixed.unknown.systolic && inputs.systolicBp === start.systolicBp;
  const diastolicUnknown = fixed.unknown.diastolic && inputs.diastolicBp === start.diastolicBp;
  const bpUnknown = systolicUnknown && diastolicUnknown;
  // Without a height the card reads BMI from the weight category, so the category is the control.
  const usesWeightKg = fixed.heightCm !== null;
  const weightUnknown = !usesWeightKg || (fixed.unknown.weight && inputs.weightKg === start.weightKg);
  const exactCholesterol = inputs.cholesterolMgdl !== null;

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
    cholesterol_input_type: exactCholesterol ? "exact" : inputs.cholesterol === "unknown" ? "unknown" : "category",
    total_cholesterol: exactCholesterol ? inputs.cholesterolMgdl : null,
    cholesterol_category: exactCholesterol || inputs.cholesterol === "unknown" ? null : inputs.cholesterol,
    glucose_category: inputs.glucose,
    diabetes_history: fixed.diabetesHistory,
    smoking_status: inputs.smoking ? "yes" : "no",
    activity_level: fixed.activityLevel,
    weight: weightUnknown ? null : inputs.weightKg,
    weight_category: weightUnknown ? inputs.weightCategory : "unsure",
    alcohol_intake: fixed.alcohol ? "yes" : "no",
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
