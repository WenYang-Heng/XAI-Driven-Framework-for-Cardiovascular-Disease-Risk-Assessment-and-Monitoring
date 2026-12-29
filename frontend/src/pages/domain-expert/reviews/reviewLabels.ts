import type { ExerciseClearance, Pillar, QueuePriority, QueueStatus, ReasonCode, ReviewItem, Weekday } from "../reviewsApi";
import { formatFeatureValue } from "../utils";

/**
 * Labels for the plan review screens. Keys mirror server-api config/action_plan_rules.yaml (`clinical_diet_tags`,
 * `directives.follow_up_timings`, `directives.topic_keys`): keep them in step when the rules file changes.
 */

export const QUEUE_TABS: { status: QueueStatus; label: string; empty: string }[] = [
  { status: "not_reviewed", label: "Waiting", empty: "No plans waiting" },
  { status: "reviewed", label: "Reviewed", empty: "No plans you approved without changes yet" },
  { status: "reviewed_with_changes", label: "With changes", empty: "No plans you reviewed with changes yet" },
];

export const PRIORITY_LABELS: Record<QueuePriority, { label: string; tone: "red" | "amber" | "slate" }> = {
  urgent: { label: "Urgent", tone: "red" },
  high_risk: { label: "High risk", tone: "amber" },
  routine: { label: "Routine", tone: "slate" },
};

export const FLAG_LABELS: Record<string, string> = {
  very_high_blood_pressure: "Very high BP",
  new_safety_answer: "New safety answer",
};

/** Flags kept on the plan but not shown as chips (every plan in the queue was asked for, so "Patient asked" adds nothing). */
const HIDDEN_FLAGS = new Set(["patient_request"]);

/** Chip labels for a plan's review flags, without the hidden ones. */
export function flagLabels(flags: string[], fallback: (flag: string) => string = (flag) => flag): string[] {
  return flags.filter((flag) => !HIDDEN_FLAGS.has(flag)).map((flag) => FLAG_LABELS[flag] ?? fallback(flag));
}

export const REASON_CODES: { code: ReasonCode; label: string }[] = [
  { code: "wrong_factor", label: "Wrong risk factor" },
  { code: "wrong_number", label: "Wrong number or amount" },
  { code: "unsafe", label: "Unsafe for this patient" },
  { code: "doesnt_fit", label: "Doesn't fit this patient" },
  { code: "too_generic", label: "Too generic" },
];

export const REASON_LABEL = Object.fromEntries(REASON_CODES.map(({ code, label }) => [code, label])) as Record<ReasonCode, string>;

export const PILLARS: { key: Pillar; label: string }[] = [
  { key: "exercise", label: "Exercise" },
  { key: "diet", label: "Diet" },
  { key: "habits", label: "Habits" },
];

export const WEEKDAYS: { key: Weekday; short: string }[] = [
  { key: "monday", short: "Mon" },
  { key: "tuesday", short: "Tue" },
  { key: "wednesday", short: "Wed" },
  { key: "thursday", short: "Thu" },
  { key: "friday", short: "Fri" },
  { key: "saturday", short: "Sat" },
  { key: "sunday", short: "Sun" },
];

/** Items the plan must keep for safety (the patient can't swap or remove them; the doctor may edit them). */
export const SAFETY_FACTORS = new Set(["high_risk", "bp_urgent", "activity_safety", "medicine_adherence"]);
export const isSafetyItem = (item: ReviewItem) => SAFETY_FACTORS.has(item.factor_key);

export const CLEARANCE_OPTIONS: { value: ExerciseClearance | null; label: string; hint: string }[] = [
  { value: null, label: "Not set", hint: "The rules decide (light activity at a high estimate or after a “yes” safety answer)." },
  { value: "moderate", label: "Moderate", hint: "Lifts the high-estimate limit and the safety answers you tick below." },
  { value: "light", label: "Light only", hint: "Light activity, no “ask your doctor” item." },
  { value: "none", label: "No exercise", hint: "No exercise actions until you change this." },
];

export const DIET_TAGS: { key: string; label: string }[] = [
  { key: "high_potassium", label: "Limit high-potassium foods" },
  { key: "grapefruit_statin", label: "No grapefruit or pomelo" },
  { key: "insulin_hypoglycemia", label: "Avoid long gaps without food" },
  { key: "fluid_restriction", label: "Keep to a fluid limit" },
];

export const FOLLOW_UP_TIMINGS = [
  "within one week",
  "within two weeks",
  "within one month",
  "within two months",
  "within 3 to 6 months",
  "within 12 months",
];

export const TOPICS: { key: string; label: string }[] = [
  { key: "blood_pressure", label: "Blood pressure" },
  { key: "smoking", label: "Smoking" },
  { key: "cholesterol", label: "Cholesterol" },
  { key: "glucose", label: "Blood sugar" },
  { key: "activity", label: "Activity" },
  { key: "weight", label: "Weight" },
  { key: "alcohol", label: "Alcohol" },
  { key: "missing_inputs", label: "Missing health values" },
  { key: "healthy_plate", label: "Healthy plate" },
  { key: "strength", label: "Muscle strength" },
  { key: "sleep", label: "Sleep" },
  { key: "stress", label: "Stress" },
  { key: "sitting", label: "Less sitting" },
  { key: "fish", label: "Fish" },
];

export const PREFERENCE_LABELS: Record<string, string> = {
  "5-10": "5–10 min a day",
  "15-20": "15–20 min a day",
  "30+": "30+ min a day",
  start_small: "Start small",
  somewhat_ready: "Somewhat ready",
  very_ready: "Very ready",
  busy: "Busy",
  low_energy: "Low energy",
  cost: "Cost",
  forgetful: "Forgetful",
  motivation: "Motivation",
  halal: "Halal",
  vegetarian: "Vegetarian",
};

/** Plain-language patient inputs shown on the review screen (assessments_input columns). */
export const INPUT_LABELS: { key: string; label: string; format?: (value: unknown) => string }[] = [
  { key: "age", label: "Age" },
  { key: "sex", label: "Sex", format: (value) => (Number(value) === 1 ? "Male" : Number(value) === 0 ? "Female" : String(value)) },
  { key: "systolic_bp", label: "Systolic BP", format: (value) => `${value} mmHg` },
  { key: "diastolic_bp", label: "Diastolic BP", format: (value) => `${value} mmHg` },
  { key: "bp_category", label: "BP (category)" },
  { key: "total_cholesterol", label: "Total cholesterol", format: (value) => formatFeatureValue("tot_chol", Number(value)) },
  { key: "cholesterol_category", label: "Cholesterol (category)" },
  { key: "hdl_cholesterol", label: "HDL cholesterol", format: (value) => formatFeatureValue("hdl", Number(value)) },
  { key: "fasting_glucose", label: "Fasting glucose", format: (value) => formatFeatureValue("glucose", Number(value)) },
  { key: "glucose_category", label: "Blood sugar (range)" },
  { key: "diabetes_history", label: "Diabetes" },
  { key: "earlier_heart_disease", label: "Earlier heart disease" },
  { key: "earlier_stroke", label: "Earlier stroke" },
  { key: "bp_medication", label: "BP medicine" },
  { key: "smoking_status", label: "Smoking" },
  { key: "activity_level", label: "Activity level" },
  { key: "weight", label: "Weight", format: (value) => `${value} kg` },
  { key: "height_cm", label: "Height", format: (value) => `${value} cm` },
  { key: "weight_category", label: "Weight (category)" },
];

export const humanize = (value: string) => {
  const text = value.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
};

/** 180/110 mmHg or higher: no exercise actions, whatever the doctor set (action_plan_rules.yaml no_exercise). */
export function isVeryHighBp(input: Record<string, unknown>) {
  const systolic = Number(input.systolic_bp);
  const diastolic = Number(input.diastolic_bp);
  return (Number.isFinite(systolic) && systolic >= 180) || (Number.isFinite(diastolic) && diastolic >= 110);
}
