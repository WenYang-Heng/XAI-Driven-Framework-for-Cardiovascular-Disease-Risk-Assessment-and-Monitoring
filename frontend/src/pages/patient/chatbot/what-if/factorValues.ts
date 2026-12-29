import { cholesterolText, LAB_UNIT, toMmol } from "../../../../lib/labUnits";
import { bmiFor, CARD_CUT_OFFS } from "../../action-plan/targets";
import type { ChatbotWhatIf, WhatIfLevers } from "../chatbotApi";
import { CHOLESTEROL_LABELS, DIASTOLIC_STEP, GLUCOSE_LABELS, RANGES, SYSTOLIC_STEP, WEIGHT_GROUP_LABELS, WEIGHT_STEP_KG, bpAtTarget, bpSpec, isTehran, savedValues, stepCholesterol, stepGlucose, type Intake } from "./fineTune";
import { fromTo } from "./whatIfText";

/** The factors of the score a patient can change, in the order the controls are shown. */
export const FACTORS = ["smoking", "weight", "blood_pressure", "cholesterol", "glucose"] as const;
export type Factor = (typeof FACTORS)[number];

/** The ones this check-in's model reads: the Tehran model has no weight. */
export const factorsFor = (baseline: Intake): readonly Factor[] => (isTehran(baseline) ? FACTORS.filter((factor) => factor !== "weight") : FACTORS);

/** 104.5 -> "5.8 mmol/L". */
export const glucoseText = (mgdl: number) => `${toMmol("glucose", mgdl).toFixed(1)} ${LAB_UNIT}`;

/** Controls that move one step per tap. */
export type SteppedControl = "weight" | "systolic" | "diastolic" | "cholesterol" | "glucose";
/** Null takes the change back. */
export type SetLever = (factor: string, spec: Record<string, unknown> | null) => void;
export type FactorChange = { factor: Factor; spec: Record<string, unknown> };

const round1 = (value: number) => Math.round(value * 10) / 10;
const numberOr = <T,>(value: unknown, otherwise: T) => (typeof value === "number" ? value : otherwise);
const textOr = <T,>(value: unknown, otherwise: T) => (typeof value === "string" ? value : otherwise);

/** The value in play for each control: the change being tried, else the check-in's. Null when the patient never entered it. */
export function factorValues(baseline: Intake, levers: WhatIfLevers) {
  const saved = savedValues(baseline);
  const { weight, blood_pressure: bp, cholesterol, glucose } = levers;
  const kg = numberOr(weight?.kg, saved.weight);
  return {
    kg,
    bmi: kg !== null ? bmiFor(kg, saved.height) : null,
    weightGroup: textOr(weight?.category, saved.weightCategory),
    systolic: numberOr(bp?.systolic, saved.systolic),
    // A change without a bottom number has none: the saved one is not put back in.
    diastolic: bp ? numberOr(bp.diastolic, null) : saved.diastolic,
    mgdl: numberOr(cholesterol?.mgdl, cholesterol ? null : saved.cholesterol),
    cholesterolCategory: textOr(cholesterol?.category, saved.cholesterolCategory),
    glucose: textOr(glucose?.category, saved.glucoseCategory),
    glucoseMgdl: numberOr(glucose?.mgdl, saved.glucose),
  };
}

const inside = (value: number, [low, high]: readonly [number, number]) => value >= low && value <= high;

/** One tap on "−" or "+". Null when the value is unknown, or the step would leave the range the chat accepts. */
export function stepFactor(baseline: Intake, levers: WhatIfLevers, control: SteppedControl, sign: 1 | -1): FactorChange | null {
  const { kg, systolic, diastolic, mgdl, glucoseMgdl } = factorValues(baseline, levers);
  if (control === "weight") {
    const next = kg === null ? null : kg + sign * WEIGHT_STEP_KG;
    return next !== null && inside(next, RANGES.weight) ? { factor: "weight", spec: { kg: round1(next) } } : null;
  }
  if (control === "cholesterol") {
    const next = mgdl === null ? null : stepCholesterol(mgdl, sign);
    if (next === null) return null;
    // Total cholesterol includes HDL, so it can't go below it.
    const { cholesterol: own, hdl } = savedValues(baseline);
    if (hdl !== null && next <= hdl) return null;
    // Back at the saved value as shown: the saved value itself, not another one that rounds to the same text.
    return { factor: "cholesterol", spec: { mgdl: own !== null && cholesterolText(own) === cholesterolText(next) ? own : next } };
  }
  if (control === "glucose") {
    const next = glucoseMgdl === null ? null : stepGlucose(glucoseMgdl, sign);
    if (next === null) return null;
    const { glucose: own } = savedValues(baseline);
    return { factor: "glucose", spec: { mgdl: own !== null && glucoseText(own) === glucoseText(next) ? own : next } };
  }
  if (systolic === null || (control === "diastolic" && diastolic === null)) return null;
  const top = control === "systolic" ? systolic + sign * SYSTOLIC_STEP : systolic;
  const bottom = control === "diastolic" && diastolic !== null ? diastolic + sign * DIASTOLIC_STEP : diastolic;
  const inRange = control === "systolic" ? inside(top, RANGES.systolic) : inside(bottom!, RANGES.diastolic);
  // The two numbers may not cross; only the direction that brings them together is stopped.
  const crosses = bottom !== null && top <= bottom && (control === "systolic" ? sign < 0 : sign > 0);
  return inRange && !crosses ? { factor: "blood_pressure", spec: bpSpec(top, bottom) } : null;
}

/** The clinical target, or the bottom number just under the score's cut-off. Never higher than the value in play. */
export function bpPreset(baseline: Intake, levers: WhatIfLevers, preset: "target" | "below_100"): Record<string, unknown> | null {
  const { systolic, diastolic } = factorValues(baseline, levers);
  if (preset === "below_100") {
    return systolic !== null && diastolic !== null ? bpSpec(systolic, Math.min(diastolic, CARD_CUT_OFFS.diastolic - 1)) : null;
  }
  return bpAtTarget(systolic, diastolic, savedValues(baseline).diabetic);
}

/** What a stepper needs: whether each direction is possible, and the change a tap makes. */
export function steps(baseline: Intake, levers: WhatIfLevers, setLever: SetLever) {
  return (control: SteppedControl) => ({
    canDecrease: stepFactor(baseline, levers, control, -1) !== null,
    canIncrease: stepFactor(baseline, levers, control, 1) !== null,
    onStep: (sign: 1 | -1) => {
      const next = stepFactor(baseline, levers, control, sign);
      if (next) setLever(next.factor, next.spec);
    },
  });
}

const NOT_ENTERED = "Not entered";

export const MAX_INLINE_FACTORS = 2;

/** The factors of a result, in its own order, and whether they are few enough to adjust on the card itself. */
export function cardFactors(card: ChatbotWhatIf) {
  const order = card.changes.map((change) => change.lever);
  const factors = FACTORS.filter((factor) => factor in card.levers).sort((a, b) => order.indexOf(a) - order.indexOf(b));
  return { factors, inline: factors.length > 0 && factors.length <= MAX_INLINE_FACTORS };
}

/** A factor in one line: its saved value, and the value being tried (`value` is only the one in play). `editable` is false when there is nothing to change here. */
export function factorSummary(factor: Factor, baseline: Intake, levers: WhatIfLevers) {
  const saved = savedValues(baseline);
  if (factor === "smoking" && !saved.smoker) return { text: "You don't smoke", value: "You don't smoke", changed: false, editable: false };
  if (factor === "glucose" && saved.diabetic) return { text: "Managed with your doctor", value: "Managed with your doctor", changed: false, editable: false };

  const describe = (tried: WhatIfLevers) => {
    const { kg, weightGroup, systolic, diastolic, mgdl, cholesterolCategory, glucose, glucoseMgdl } = factorValues(baseline, tried);
    const category = (labels: Record<string, string>, value: string | null) => labels[value ?? ""] ?? NOT_ENTERED;
    if (factor === "smoking") return tried.smoking ? "Quit" : "Smoker";
    if (factor === "glucose" && glucoseMgdl !== null) return glucoseText(glucoseMgdl);
    if (factor === "glucose") return category(GLUCOSE_LABELS, glucose);
    if (factor === "cholesterol") return mgdl !== null ? cholesterolText(mgdl) : category(CHOLESTEROL_LABELS, cholesterolCategory);
    if (factor === "weight") {
      if (tried.weight?.category === "healthy" && saved.height) return "Healthy weight";
      return kg !== null ? `${kg} kg` : WEIGHT_GROUP_LABELS[weightGroup ?? ""] ?? NOT_ENTERED;
    }
    if (systolic === null) return NOT_ENTERED;
    return diastolic !== null ? `${systolic}/${diastolic} mmHg` : `${systolic} mmHg, bottom number not entered`;
  };
  const now = describe({});
  if (!levers[factor]) return { text: now, value: now, changed: false, editable: true };
  const next = describe(levers);
  return { text: fromTo(now, next.charAt(0).toLowerCase() + next.slice(1)), value: next, changed: true, editable: true };
}
