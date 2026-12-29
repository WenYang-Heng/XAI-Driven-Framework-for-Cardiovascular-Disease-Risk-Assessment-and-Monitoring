import { isLabKey, LAB_UNIT, toMgdl, toMmol, typedLimits } from "../../../lib/labUnits";
import type { AssessmentHistoryItem } from "../assessment-history/AssessmentHistoryPage";
import type { AssessmentForm } from "./assessmentModel";

/**
 * The questions for the Tehran model, the one clinicians use. Every answer is needed and every reading is exact, so nothing
 * starts filled in and nothing is assumed. Limits are the server's (PatientCheckInRequest). Readings are typed in mmol/L.
 */
export type Questions = "tehran_network" | "fasterrisk_score_card";

type NumberKey = "age" | "heightCm" | "weightKg" | "systolicBp" | "diastolicBp" | "totalCholesterolMmol" | "hdlMmol" | "glucoseMmol";
type ChoiceKey = "sex" | "bpMedication" | "diabetes" | "heartDisease" | "stroke" | "smoking" | "activity" | "alcoholIntake";
export type CheckInProblems = Partial<Record<NumberKey | ChoiceKey, string>>;

const lab = (key: string, name: string, low: number, high: number) => {
  const [min, max] = typedLimits(key, [low, high]);
  return { step: 1, name, min, max, unit: LAB_UNIT };
};
export const CHECK_IN_LIMITS: Record<NumberKey, { step: number; name: string; min: number; max: number; unit: string }> = {
  age: { step: 0, name: "age", min: 18, max: 100, unit: "years" },
  heightCm: { step: 0, name: "height", min: 120, max: 220, unit: "cm" },
  weightKg: { step: 0, name: "weight", min: 20, max: 350, unit: "kg" },
  systolicBp: { step: 1, name: "upper number", min: 70, max: 300, unit: "mmHg" },
  diastolicBp: { step: 1, name: "lower number", min: 40, max: 160, unit: "mmHg" },
  totalCholesterolMmol: lab("tot_chol", "total cholesterol", 80, 700),
  hdlMmol: lab("hdl", "HDL cholesterol", 10, 200),
  glucoseMmol: lab("glucose", "fasting blood glucose", 40, 500),
};
const LAB_KEYS: NumberKey[] = ["totalCholesterolMmol", "hdlMmol", "glucoseMmol"];
const CHOICE_STEPS: Record<ChoiceKey, number> = { sex: 0, bpMedication: 2, diabetes: 2, heartDisease: 2, stroke: 2, smoking: 2, activity: 2, alcoholIntake: 2 };

export function emptyCheckIn(): AssessmentForm {
  return {
    age: Number.NaN,
    sex: "",
    heightCm: Number.NaN,
    weightKg: Number.NaN,
    bpInputType: "exact",
    systolicBp: Number.NaN,
    diastolicBp: Number.NaN,
    bpCategory: "normal",
    diagnosedHypertension: "unsure",
    cholesterolInputType: "unknown",
    cholesterol: Number.NaN,
    cholesterolCategory: "normal",
    glucoseInputType: "unknown",
    glucose: Number.NaN,
    glucoseCategory: "normal",
    smoking: "",
    cigarettesPerDay: "under_10",
    activity: "",
    alcoholIntake: "",
    totalCholesterolMmol: Number.NaN,
    hdlMmol: Number.NaN,
    glucoseMmol: Number.NaN,
    bpMedication: "",
    diabetes: "",
    heartDisease: "",
    stroke: "",
  };
}

/** Everything still missing or impossible, each with what to do about it. */
export function checkInProblems(form: AssessmentForm): CheckInProblems {
  const problems: CheckInProblems = {};
  for (const key of Object.keys(CHECK_IN_LIMITS) as NumberKey[]) {
    const { name, min, max, unit } = CHECK_IN_LIMITS[key];
    const value = form[key];
    if (Number.isNaN(value)) problems[key] = `Enter your ${name}.`;
    else if (value < min || value > max) problems[key] = `Enter a value from ${min} to ${max} ${unit}.`;
    else if (key === "age" && !Number.isInteger(value)) problems[key] = "Enter your age in whole years.";
    else if (LAB_KEYS.includes(key) && Math.abs(value * 10 - Math.round(value * 10)) > 1e-6) problems[key] = "Use one decimal place, for example 5.8.";
  }
  if (!problems.systolicBp && !problems.diastolicBp && form.diastolicBp >= form.systolicBp) {
    problems.diastolicBp = "The lower number must be smaller than the upper number.";
  }
  if (!problems.hdlMmol && !problems.totalCholesterolMmol && form.hdlMmol >= form.totalCholesterolMmol) {
    problems.hdlMmol = "HDL must be lower than your total cholesterol.";
  }
  for (const key of Object.keys(CHOICE_STEPS) as ChoiceKey[]) {
    if (!form[key]) problems[key] = "Choose an answer.";
  }
  return problems;
}

/** The first step with a problem, or null. */
export function firstCheckInStep(problems: CheckInProblems): number | null {
  const steps = Object.keys(problems).map((key) => (key in CHOICE_STEPS ? CHOICE_STEPS[key as ChoiceKey] : CHECK_IN_LIMITS[key as NumberKey].step));
  return steps.length ? Math.min(...steps) : null;
}

export function checkInPayload(form: AssessmentForm, userId: string) {
  return {
    risk_model: "tehran_network",
    user_id: userId,
    age: form.age,
    sex: form.sex,
    height_cm: form.heightCm,
    weight: form.weightKg,
    systolic_bp: form.systolicBp,
    diastolic_bp: form.diastolicBp,
    bp_medication: form.bpMedication,
    total_cholesterol: toMgdl("tot_chol", String(form.totalCholesterolMmol)),
    hdl_cholesterol: toMgdl("hdl", String(form.hdlMmol)),
    fasting_glucose: toMgdl("glucose", String(form.glucoseMmol)),
    diabetes_history: form.diabetes,
    earlier_heart_disease: form.heartDisease,
    earlier_stroke: form.stroke,
    smoking_status: form.smoking,
    activity_level: form.activity === "yes" ? "high" : "low",
    alcohol_intake: form.alcoholIntake,
  };
}

/** A saved check-in as answers. What it did not record is left empty, never worked out from a range. */
export function checkInFrom(item: Partial<AssessmentHistoryItem>): AssessmentForm {
  const number = (value: unknown) => (value === null || value === undefined ? Number.NaN : Number(value));
  const reading = (key: string, value: unknown) => (isLabKey(key) && value !== null && value !== undefined ? toMmol(key, Number(value)) : Number.NaN);
  const answer = (value: unknown) => (value === "yes" || value === "no" ? value : "");
  const sex = String(item.sex ?? "");
  return {
    ...emptyCheckIn(),
    age: number(item.age),
    sex: sex === "1" || sex === "male" ? "male" : sex === "0" || sex === "female" ? "female" : "",
    heightCm: number(item.height_cm),
    weightKg: number(item.weight),
    systolicBp: number(item.systolic_bp),
    diastolicBp: number(item.diastolic_bp),
    bpMedication: answer(item.bp_medication),
    totalCholesterolMmol: reading("tot_chol", item.total_cholesterol),
    hdlMmol: reading("hdl", item.hdl_cholesterol),
    glucoseMmol: reading("glucose", item.fasting_glucose),
    diabetes: answer(item.diabetes_history),
    heartDisease: answer(item.earlier_heart_disease),
    stroke: answer(item.earlier_stroke),
    smoking: answer(item.smoking_status),
    activity: item.activity_level ? (item.activity_level === "low" ? "no" : "yes") : "",
    alcoholIntake: answer(item.alcohol_intake),
  };
}
