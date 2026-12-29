/** A number that was not entered is NaN. */
export type AssessmentForm = {
  age: number;
  /** Empty until it is answered (the Tehran questions start without answers). */
  sex: "female" | "male" | "";
  heightCm: number;
  bpInputType: "exact" | "category" | "unknown";
  systolicBp: number;
  diastolicBp: number;
  bpCategory: "normal" | "above_normal" | "well_above_normal";
  /** "Has a doctor ever told you that you have high blood pressure?" Used by the risk score. */
  diagnosedHypertension: "yes" | "no" | "unsure";
  cholesterolInputType: "exact" | "category" | "unknown";
  cholesterol: number;
  cholesterolCategory: "normal" | "above_normal" | "well_above_normal";
  glucoseInputType: "exact" | "category" | "unknown";
  glucose: number;
  glucoseCategory: "normal" | "above_normal" | "well_above_normal";
  smoking: "no" | "yes" | "";
  /** Asked only when smoking is "yes". */
  cigarettesPerDay: "under_10" | "10_or_more";
  activity: "no" | "yes" | "";
  weightKg: number;
  alcoholIntake: "yes" | "no" | "";
  // Asked for the Tehran model (checkIn.ts). Readings as typed, in mmol/L.
  totalCholesterolMmol: number;
  hdlMmol: number;
  glucoseMmol: number;
  bpMedication: "yes" | "no" | "";
  diabetes: "yes" | "no" | "";
  heartDisease: "yes" | "no" | "";
  stroke: "yes" | "no" | "";
};

type NumberKey = "age" | "heightCm" | "weightKg" | "systolicBp" | "diastolicBp";

/** What the server accepts (PatientAssessmentRequest), and the form step each number is on. */
export const NUMBER_LIMITS: Record<NumberKey, { step: number; name: string; min: number; max: number; unit: string }> = {
  age: { step: 0, name: "age", min: 18, max: 120, unit: "years" },
  heightCm: { step: 0, name: "height", min: 120, max: 220, unit: "cm" },
  weightKg: { step: 0, name: "weight", min: 20, max: 350, unit: "kg" },
  systolicBp: { step: 1, name: "upper number", min: 70, max: 260, unit: "mmHg" },
  diastolicBp: { step: 1, name: "lower number", min: 40, max: 140, unit: "mmHg" },
};

export type AssessmentProblems = Partial<Record<NumberKey, string>>;

/** Numbers the server would refuse, each with what to do about it. */
export function assessmentProblems(form: AssessmentForm): AssessmentProblems {
  const problems: AssessmentProblems = {};
  for (const key of Object.keys(NUMBER_LIMITS) as NumberKey[]) {
    const { name, min, max, unit } = NUMBER_LIMITS[key];
    const value = form[key];
    if (Number.isNaN(value)) problems[key] = `Enter your ${name}.`;
    else if (value < min || value > max) problems[key] = `Enter a value from ${min} to ${max} ${unit}.`;
    else if (key === "age" && !Number.isInteger(value)) problems[key] = "Enter your age in whole years.";
  }
  if (!problems.systolicBp && !problems.diastolicBp && form.diastolicBp >= form.systolicBp) {
    problems.diastolicBp = "The lower number must be smaller than the upper number.";
  }
  return problems;
}

/** The first step with a problem, or null. */
export function firstProblemStep(problems: AssessmentProblems): number | null {
  const steps = (Object.keys(problems) as NumberKey[]).map((key) => NUMBER_LIMITS[key].step);
  return steps.length ? Math.min(...steps) : null;
}

type Category = "normal" | "above_normal" | "well_above_normal";

export function cholesterolCategoryFor(totalMgDl: number): Category {
  return totalMgDl >= 240 ? "well_above_normal" : totalMgDl >= 200 ? "above_normal" : "normal";
}

/** Fasting blood glucose, by the same ranges as the check-in (server: patient_risk.glucose_range). */
export function glucoseCategoryFor(mgdl: number): Category {
  return mgdl >= 126 ? "well_above_normal" : mgdl >= 100 ? "above_normal" : "normal";
}
