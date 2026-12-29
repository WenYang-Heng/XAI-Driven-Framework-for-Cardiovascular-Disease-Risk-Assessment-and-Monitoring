import { toMgdl, toMmol } from "../../../../lib/labUnits";
import { sessionFetch } from "../../../../lib/supabase";
import { glucoseCategoryFor } from "../../assessment/assessmentModel";
import { TEHRAN_METHOD } from "../../risk-explorer/comparison";
import { tehranOf } from "../../risk-explorer/tehranResult";
import { API_BASE_URL } from "../../../domain-expert/constants";
import { BMI_GOAL, CARD_CUT_OFFS, bmiFor, bpTargetFor, weightForBmi } from "../../action-plan/targets";
import { cholesterolCategoryFor } from "../../assessment/assessmentModel";
import type { AssessmentHistoryItem } from "../../assessment-history/AssessmentHistoryPage";
import { assessmentIntake } from "../../risk-explorer/bestAchievable";
import { describeChange, formatPercent, naturalFrequency, type RiskBand } from "../../risk-display";
import type { ChatbotWhatIf, WhatIfLevers, WhatIfWarning } from "../chatbotApi";

/**
 * Live fine-tune for the latest what-if card. The tuned scenario is held as the same absolute lever specs the
 * chat accepts back (server-api chatbot_what_if.validate_levers): smoking {action: "quit"}, weight {kg} or
 * {category}, blood_pressure {systolic, diastolic?}, cholesterol {mgdl} or {category}, glucose {category}.
 * So "Ask AI how to reach this" sends exactly what was scored. Every number comes from
 * POST /api/patient-assessments/simulate; this file only moves inputs and formats the server's figures.
 */

export type Intake = Record<string, unknown>;

/** A check-in scored by the model clinicians use: exact readings, no cut-offs, and weight is not part of it. */
export const isTehran = (baseline: Intake) => baseline.risk_model === TEHRAN_METHOD;

export const WEIGHT_STEP_KG = 2;
export const DIASTOLIC_STEP = 5;
export const SYSTOLIC_STEP = 5;
/** mmol/L, the unit on screen. */
export const CHOLESTEROL_STEP = 0.2;
export const GLUCOSE_STEP = 0.2;
// Same bounds as the chat's lever validation (cholesterol in mg/dL), so a tuned scenario is always accepted back.
export const RANGES = {
  weight: [30, 250],
  systolic: [70, 260],
  diastolic: [40, 140],
  cholesterol: [80, 500],
  glucose: [40, 500],
} as const;

// The cut-offs are the check-in's: 200 and 240 mg/dL total cholesterol, 100 and 126 mg/dL fasting blood sugar. Blood sugar says
// "range" because one reading in it is not a diagnosis.
export const CHOLESTEROL_LABELS: Record<string, string> = { normal: "Normal", above_normal: "Borderline", well_above_normal: "High" };
export const GLUCOSE_LABELS: Record<string, string> = { normal: "Normal", above_normal: "Prediabetes range", well_above_normal: "Diabetes range" };
export const WEIGHT_GROUP_LABELS: Record<string, string> = { healthy: "Healthy", overweight: "Overweight", obese: "Obese" };

const round1 = (value: number) => Math.round(value * 10) / 10;

/** Cholesterol (mg/dL) one step up or down on the mmol/L scale the patient sees, or null at the end of the range. */
export function stepCholesterol(mgdl: number, sign: number): number | null {
  const next = Math.round(toMgdl("tot_chol", String(round1(toMmol("tot_chol", mgdl) + sign * CHOLESTEROL_STEP))));
  return next >= RANGES.cholesterol[0] && next <= RANGES.cholesterol[1] ? next : null;
}

/** The same for fasting blood glucose. */
export function stepGlucose(mgdl: number, sign: number): number | null {
  const next = toMgdl("glucose", String(round1(toMmol("glucose", mgdl) + sign * GLUCOSE_STEP)));
  return next >= RANGES.glucose[0] && next <= RANGES.glucose[1] ? next : null;
}

const num = (value: unknown) => (typeof value === "number" && Number.isFinite(value) ? value : null);
const str = (value: unknown) => (typeof value === "string" && value ? value : null);

/** The saved values a control starts from (null when the patient did not enter them). */
export function savedValues(baseline: Intake) {
  const exactBp = baseline.bp_input_type === "exact";
  return {
    smoker: baseline.smoking_status === "yes",
    lightSmoker: baseline.smoking_status === "yes" && baseline.cigarettes_per_day === "under_10",
    height: num(baseline.height_cm),
    weight: num(baseline.weight),
    weightCategory: str(baseline.weight_category),
    systolic: exactBp ? num(baseline.systolic_bp) : null,
    diastolic: exactBp ? num(baseline.diastolic_bp) : null,
    cholesterol: baseline.cholesterol_input_type === "exact" ? num(baseline.total_cholesterol) : null,
    cholesterolCategory: str(baseline.cholesterol_category),
    glucoseCategory: str(baseline.glucose_category),
    /** Fasting, in mg/dL; only on a check-in for the Tehran model. */
    glucose: isTehran(baseline) ? num(baseline.fasting_glucose) : null,
    hdl: isTehran(baseline) ? num(baseline.hdl_cholesterol) : null,
    diabetic: baseline.diabetes_history === "yes",
  };
}

export type Saved = ReturnType<typeof savedValues>;

export const bpSpec = (systolic: number, diastolic: number | null) => (diastolic !== null ? { systolic, diastolic } : { systolic });

/**
 * A reading brought down to the clinical target; a number already below it stays. When only the top number is known, the
 * bottom one stays unknown. With no reading at all (or only a category) the target itself is the reading to try.
 */
export function bpAtTarget(systolic: number | null, diastolic: number | null, diabetic: boolean) {
  const target = bpTargetFor(diabetic ? "yes" : "no");
  if (systolic === null) return bpSpec(target.systolic - 1, target.diastolic - 1);
  return bpSpec(Math.min(systolic, target.systolic - 1), diastolic === null ? null : Math.min(diastolic, target.diastolic - 1));
}

/**
 * The card's levers as absolute specs (same rules as server-api to_scenario: "lose 5 kg" from the saved
 * weight, a BMI at the saved height, the BP target capped at the saved reading). A lever that would need a
 * value the patient never entered is dropped, as the server does.
 */
export function absoluteLevers(cardLevers: WhatIfLevers, baseline: Intake): WhatIfLevers {
  const saved = savedValues(baseline);
  const out: WhatIfLevers = {};
  if (cardLevers.smoking && saved.smoker) out.smoking = { action: "quit" };

  const weight = isTehran(baseline) ? null : cardLevers.weight;
  if (weight) {
    if (typeof weight.category === "string") {
      out.weight = { category: weight.category };
    } else if (saved.height) {
      let kg: number | null = null;
      if (typeof weight.bmi === "number") kg = weightForBmi(weight.bmi, saved.height);
      else if (typeof weight.kg === "number") kg = weight.kg;
      else if (saved.weight !== null && typeof weight.delta_kg === "number") kg = saved.weight + weight.delta_kg;
      else if (saved.weight !== null && typeof weight.delta_pct === "number") kg = saved.weight * (1 + weight.delta_pct / 100);
      if (kg !== null) out.weight = { kg: round1(kg) };
    }
  }

  const bp = cardLevers.blood_pressure;
  if (bp) {
    if (bp.target) {
      out.blood_pressure = bpAtTarget(saved.systolic, saved.diastolic, saved.diabetic);
    } else {
      const systolic = typeof bp.systolic === "number" ? bp.systolic : saved.systolic;
      const diastolic = typeof bp.diastolic === "number" ? bp.diastolic : saved.diastolic;
      if (systolic !== null) out.blood_pressure = bpSpec(systolic, diastolic);
    }
  }

  const cholesterol = cardLevers.cholesterol;
  if (cholesterol) out.cholesterol = typeof cholesterol.mgdl === "number" ? { mgdl: cholesterol.mgdl } : { category: cholesterol.category };
  const glucose = cardLevers.glucose;
  if (glucose && !saved.diabetic) out.glucose = typeof glucose.mgdl === "number" ? { mgdl: glucose.mgdl } : { category: glucose.category };
  return out;
}

/** The scenario intake for absolute levers (mirrors server-api to_scenario). */
export function scenarioFor(baseline: Intake, levers: WhatIfLevers): Intake {
  const saved = savedValues(baseline);
  const scenario: Intake = { ...baseline };
  if (levers.smoking) {
    scenario.smoking_status = "no";
    delete scenario.cigarettes_per_day;
  }
  if (levers.weight) {
    if (typeof levers.weight.kg === "number") {
      scenario.weight = levers.weight.kg;
      scenario.weight_category = "unsure";
    } else if (saved.height) {
      // A weight group with a known height means a healthy weight (server: BMI just under the goal).
      scenario.weight = weightForBmi(BMI_GOAL - 0.1, saved.height);
      scenario.weight_category = "unsure";
    } else {
      delete scenario.weight;
      scenario.weight_category = levers.weight.category;
    }
  }
  if (levers.blood_pressure) {
    scenario.bp_input_type = "exact";
    scenario.systolic_bp = levers.blood_pressure.systolic;
    if (typeof levers.blood_pressure.diastolic === "number") scenario.diastolic_bp = levers.blood_pressure.diastolic;
    else delete scenario.diastolic_bp;
    delete scenario.bp_category;
  }
  if (levers.cholesterol) {
    if (typeof levers.cholesterol.mgdl === "number") {
      scenario.cholesterol_input_type = "exact";
      scenario.total_cholesterol = levers.cholesterol.mgdl;
      delete scenario.cholesterol_category;
    } else {
      scenario.cholesterol_input_type = "category";
      scenario.cholesterol_category = levers.cholesterol.category;
      delete scenario.total_cholesterol;
    }
  }
  if (levers.glucose && !saved.diabetic) {
    if (typeof levers.glucose.mgdl === "number") {
      scenario.fasting_glucose = levers.glucose.mgdl;
      scenario.glucose_category = glucoseCategoryFor(levers.glucose.mgdl);
    } else {
      scenario.glucose_category = levers.glucose.category;
    }
  }
  return scenario;
}

/** A lever set to the saved value is no change at all: drop it, so chips and "Ask AI" only name real changes. */
export function withLever(levers: WhatIfLevers, lever: string, spec: Record<string, unknown> | null, baseline: Intake): WhatIfLevers {
  const next = { ...levers };
  const saved = savedValues(baseline);
  const same =
    spec === null ||
    (lever === "weight" && (spec.kg === saved.weight || (spec.category !== undefined && spec.category === saved.weightCategory && !saved.height))) ||
    (lever === "blood_pressure" && spec.systolic === saved.systolic && (spec.diastolic ?? null) === saved.diastolic) ||
    (lever === "cholesterol" && (spec.mgdl === saved.cholesterol || (spec.category !== undefined && spec.category === saved.cholesterolCategory && saved.cholesterol === null))) ||
    (lever === "glucose" && (typeof spec.mgdl === "number" ? spec.mgdl === saved.glucose : spec.category === saved.glucoseCategory));
  if (same) delete next[lever];
  else next[lever] = spec;
  return next;
}

export function sameLevers(a: WhatIfLevers, b: WhatIfLevers) {
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length && keys.every((key) => JSON.stringify(a[key]) === JSON.stringify(b[key]));
}

export class ScoringUnavailableError extends Error {}

async function loadCheckIns(userId: string, signal?: AbortSignal): Promise<AssessmentHistoryItem[]> {
  const response = await sessionFetch(`${API_BASE_URL}/api/patient-assessments/history/${encodeURIComponent(userId)}`, { signal });
  if (!response.ok) throw new Error("Your saved values couldn't be loaded.");
  const data = await response.json();
  return Array.isArray(data.items) ? data.items : [];
}

/** The saved assessment the card was scored on, as simulator input. */
export async function loadBaseline(userId: string, assessmentId: string, signal?: AbortSignal): Promise<Intake> {
  const item = (await loadCheckIns(userId, signal)).find((entry) => entry.assessment_id === assessmentId);
  if (!item) throw new Error("The assessment this result was based on is no longer available.");
  return assessmentIntake(item, userId);
}

type SimulationPoint = { risk_score: number; risk_percentage: number; risk_category: RiskBand };
type SimulationResponse = {
  card_version: string | null;
  baseline: SimulationPoint;
  scenario: SimulationPoint;
  prediction_source: "score_card" | typeof TEHRAN_METHOD;
  /** Null for the Tehran model: it has no agreed targets to reach. */
  best_achievable: (SimulationPoint & { with_your_doctor: string[] }) | null;
  changes: { lever: string; label: string; from_value: string; to_value: string; risk_score_alone: number; effect: -1 | 0 | 1; rank: number; small_crossing: boolean }[];
  small_crossings: ChatbotWhatIf["small_crossings"];
  safety_warnings: WhatIfWarning[];
  disclaimer: string;
};

/** Earlier heart disease or a stroke, or under 30: there is no number to try changes on. */
export class NoPercentageError extends Error {}

/** The check-in was scored by a model that is no longer used, so a change can't be tried on it. */
export class OlderScoreError extends Error {}

export async function simulate(baseline: Intake, scenario: Intake, signal: AbortSignal): Promise<SimulationResponse> {
  const response = await fetch(`${API_BASE_URL}/api/patient-assessments/simulate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ baseline, scenario }),
    signal,
  });
  if (response.status === 422 && (await response.clone().json().catch(() => null))?.detail?.code === "NO_PERCENTAGE") throw new NoPercentageError();
  if (response.status === 409) throw new OlderScoreError();
  if (!response.ok) throw new ScoringUnavailableError(String(response.status));
  return response.json();
}

/**
 * A change's own estimate as a percentage. The server sends it as a fraction, but now and combined as percentages already
 * rounded to one decimal (24.25% arrives as 24.2). The same score must give the same percentage, or a change that does
 * nothing would look like a small rise.
 */
function alonePercentage(score: number, result: SimulationResponse) {
  const same = [result.baseline, result.scenario].find((point) => point.risk_score === score);
  return same ? same.risk_percentage : round1(score * 100);
}

const CATEGORY_ORDER = ["normal", "above_normal", "well_above_normal"];
const WEIGHT_ORDER = ["healthy", "overweight", "obese"];

/** The weight group a BMI falls in; 25 is the score's own cut-off. */
const weightGroupFor = (bmi: number) => (bmi >= 30 ? "obese" : bmi >= CARD_CUT_OFFS.bmi ? "overweight" : "healthy");

/**
 * Whether a change goes the unhealthy way (server: chatbot_what_if_view.worse_changes). Two numbers are compared as numbers;
 * a number against an answer given as a category by the range it falls in. False when the saved value is not known.
 */
function isWorse(lever: string, spec: Record<string, unknown> | undefined, saved: Saved) {
  if (!spec) return false;
  const higher = (next: unknown, now: number | null) => typeof next === "number" && now !== null && next > now;
  const further = (order: string[], next: unknown, now: string | null) => typeof next === "string" && now !== null && order.includes(now) && order.indexOf(next) > order.indexOf(now);

  if (lever === "blood_pressure") return higher(spec.systolic, saved.systolic) || higher(spec.diastolic, saved.diastolic);
  if (lever === "glucose" && typeof spec.mgdl === "number") return higher(spec.mgdl, saved.glucose);
  if (lever === "glucose") return further(CATEGORY_ORDER, spec.category, saved.glucoseCategory);
  if (lever === "cholesterol") {
    if (typeof spec.mgdl === "number" && saved.cholesterol !== null) return spec.mgdl > saved.cholesterol;
    const next = typeof spec.mgdl === "number" ? cholesterolCategoryFor(spec.mgdl) : spec.category;
    return further(CATEGORY_ORDER, next, saved.cholesterol !== null ? cholesterolCategoryFor(saved.cholesterol) : saved.cholesterolCategory);
  }
  if (lever === "weight") {
    const bmi = typeof spec.kg === "number" ? bmiFor(spec.kg, saved.height) : null;
    // Gaining weight from a low one, up to a healthy weight, is not a bad thing.
    if (saved.weight !== null) return higher(spec.kg, saved.weight) && (bmi ?? Infinity) > BMI_GOAL;
    if (bmi !== null) return further(WEIGHT_ORDER, weightGroupFor(bmi), saved.weightCategory);
    return !saved.height && further(WEIGHT_ORDER, spec.category, saved.weightCategory);
  }
  return false;
}

/**
 * The /simulate result in the card's shape (same rules as server-api chatbot_what_if_view.build_card: whole
 * percentages, percentage points from the shown figures, info warnings left out, the caveat when either estimate is high).
 */
export function liveCard(result: SimulationResponse, card: Pick<ChatbotWhatIf, "assessment_id" | "assessed_at">, levers: WhatIfLevers, baseline: Intake): ChatbotWhatIf {
  const now = result.baseline.risk_percentage;
  const target = result.scenario.risk_percentage;
  const best = result.best_achievable;
  const change = describeChange(now, target);
  const saved = savedValues(baseline);
  const alone = Object.fromEntries(result.changes.map((item) => [item.lever, alonePercentage(item.risk_score_alone, result)]));
  const tehran = result.prediction_source === TEHRAN_METHOD;
  return {
    method: result.prediction_source,
    assessment_id: card.assessment_id,
    card_version: result.card_version,
    levers,
    best_achievable_only: false,
    baseline_percentage: Math.round(now),
    scenario_percentage: Math.round(target),
    best_percentage: best ? Math.round(best.risk_percentage) : null,
    baseline_label: formatPercent(now),
    scenario_label: formatPercent(target),
    best_label: best ? formatPercent(best.risk_percentage) : null,
    baseline_band: result.baseline.risk_category,
    scenario_band: result.scenario.risk_category,
    best_band: best?.risk_category ?? null,
    change_text: change.text,
    change_direction: change.direction,
    natural_frequency: naturalFrequency(target),
    changes: [...result.changes]
      .sort((a, b) => a.rank - b.rank)
      .map((item) => ({
        lever: item.lever,
        label: item.label,
        from_value: item.from_value,
        to_value: item.to_value,
        change_text: describeChange(now, alone[item.lever]).text,
        rank: item.rank,
        small_crossing: item.small_crossing,
        worse: isWorse(item.lever, levers[item.lever], saved),
        effect: item.effect,
      })),
    with_your_doctor: [...(best?.with_your_doctor ?? [])],
    small_crossings: [...result.small_crossings],
    warnings: result.safety_warnings.filter((warning) => warning.severity !== "info"),
    // Measured for the score card only (same rule as the server).
    high_band_caveat: !tehran && [result.baseline, result.scenario].some((point) => point.risk_category === "high"),
    notes: levers.blood_pressure && saved.diastolic !== null && saved.diastolic >= 100 ? ["bp_with_doctor"] : [],
    disclaimer: result.disclaimer,
    assessed_at: card.assessed_at,
    estimates: { baseline: now, scenario: target, alone },
  };
}

/** Where a what-if starts without a card: the newest check-in and its own estimate, or why there is none to start from. */
export type WhatIfStart = { status: "ready"; baseline: Intake; card: ChatbotWhatIf } | { status: "none" | "older_score" | "no_percentage" };

export async function loadStart(userId: string, signal: AbortSignal): Promise<WhatIfStart> {
  const newest = (await loadCheckIns(userId, signal))[0];
  if (!newest) return { status: "none" };
  const model = tehranOf(newest.explanation);
  if (model && !model.score_applies) return { status: "no_percentage" };
  const baseline = assessmentIntake(newest, userId);
  const result = await simulate(baseline, baseline, signal);
  // Another version of the score uses other rules: its result and a what-if would not be comparable (same rule as the server).
  const version = model ? model.model_version : newest.score_card_version;
  if (version !== result.card_version) return { status: "older_score" };
  return { status: "ready", baseline, card: liveCard(result, { assessment_id: newest.assessment_id, assessed_at: newest.assessed_at ?? newest.created_at }, {}, baseline) };
}
