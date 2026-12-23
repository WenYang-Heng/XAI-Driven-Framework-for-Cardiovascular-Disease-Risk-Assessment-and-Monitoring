export type AssessmentForm = {
  age: number;
  sex: "female" | "male";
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
  smoking: "no" | "yes";
  /** Asked only when smoking is "yes". */
  cigarettesPerDay: "under_10" | "10_or_more";
  activity: "no" | "yes";
  weightKg: number;
  alcoholIntake: "yes" | "no";
};
