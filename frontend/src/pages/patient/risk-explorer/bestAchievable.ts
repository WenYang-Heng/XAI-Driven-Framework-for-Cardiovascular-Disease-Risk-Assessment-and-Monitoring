import { API_BASE_URL } from "../../domain-expert/constants";
import type { AssessmentHistoryItem } from "../assessment-history/AssessmentHistoryPage";
import type { ChatbotChip } from "../chatbot/chatbotApi";
import type { RiskBand } from "../risk-display";
import { TEHRAN_METHOD } from "./comparison";

/**
 * Best achievable on the 8-rule score for the saved assessment: one call to the existing simulator endpoint
 * with the scenario equal to the baseline (server-api simulator.py works out the best achievable). Nothing is
 * calculated here, and nothing is saved.
 */
export type BestAchievable = {
  nowPercentage: number;
  bestPercentage: number;
  bestBand: RiskBand;
  /** Factors only reached with a doctor: "blood_pressure" (stage 2), "glucose" (diagnosed diabetes). */
  withYourDoctor: string[];
  /** What-if chips for the chat: one per changeable rule that applies, then the best achievable. */
  chips: ChatbotChip[];
};

type CardLine = { factor: string; modifiable: boolean; baseline_applies: boolean };

// Intake fields the simulator takes; the saved assessment carries the same names.
const FIELDS = [
  "age", "sex", "height_cm", "weight", "weight_category", "bp_input_type", "systolic_bp", "diastolic_bp", "bp_category",
  "cholesterol_input_type", "total_cholesterol", "cholesterol_category", "glucose_category", "diabetes_history",
  "smoking_status", "cigarettes_per_day", "diagnosed_hypertension", "activity_level", "alcohol_intake",
  "hdl_cholesterol", "fasting_glucose", "bp_medication", "earlier_heart_disease", "earlier_stroke",
] as const;

/** The saved assessment as simulator input (only fields the patient entered; nothing is filled in). */
export function assessmentIntake(item: AssessmentHistoryItem, userId: string): Record<string, unknown> {
  const record = item as unknown as Record<string, unknown>;
  const body: Record<string, unknown> = { user_id: userId };
  for (const field of FIELDS) {
    const value = record[field];
    if (value !== null && value !== undefined && value !== "") body[field] = value;
  }
  if (item.prediction_method === TEHRAN_METHOD) body.risk_model = TEHRAN_METHOD;
  const sex = String(body.sex ?? "").toLowerCase();
  body.sex = sex === "male" || sex === "1" ? "male" : "female";
  return body;
}

// Same chips as server-api chatbot_what_if_view.score_line_chips (messages the chat parser understands).
function chipsFor(lines: CardLine[], item: AssessmentHistoryItem, withYourDoctor: string[]): ChatbotChip[] {
  const applies = new Set(lines.filter((line) => line.modifiable && line.baseline_applies).map((line) => line.factor));
  const chips: ChatbotChip[] = [];
  if (applies.has("smoking")) chips.push({ label: "Quit smoking", message: "What if I quit smoking?", from_chip: true });
  if (applies.has("blood_pressure")) {
    chips.push({ label: "Bottom BP below 100 (with your doctor)", message: "What if my bottom blood pressure number drops below 100?", from_chip: true });
  }
  if (applies.has("weight")) {
    chips.push(
      item.height_cm
        ? { label: "Score milestone: BMI below 25", message: "What if I reach BMI 24.9?", from_chip: true }
        : { label: "Reach a healthy weight", message: "What if I get to a healthy weight?", from_chip: true },
    );
  }
  if (applies.has("cholesterol")) chips.push({ label: "Cholesterol below 5.2 mmol/L", message: "What if my cholesterol drops below 5.2 mmol/L?", from_chip: true });
  if (applies.has("glucose") && !withYourDoctor.includes("glucose")) {
    chips.push({ label: "Blood sugar out of the diabetes range", message: "What if my blood sugar is normal?", from_chip: true });
  }
  chips.push({ label: "See the best I could reach", message: "What's the best I could reach?", from_chip: true });
  return chips;
}

export async function fetchBestAchievable(item: AssessmentHistoryItem, userId: string, signal?: AbortSignal): Promise<BestAchievable | null> {
  const body = assessmentIntake(item, userId);
  const response = await fetch(`${API_BASE_URL}/api/patient-assessments/simulate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ baseline: body, scenario: body }),
    signal,
  });
  if (response.status === 409) return null; // scored by a model that is no longer used: a new check-in is needed first
  if (!response.ok) throw new Error("The best achievable estimate can't be worked out right now.");
  const data = await response.json();
  const withYourDoctor: string[] = Array.isArray(data.best_achievable?.with_your_doctor) ? data.best_achievable.with_your_doctor : [];
  return {
    nowPercentage: Number(data.baseline?.risk_percentage ?? 0),
    bestPercentage: Number(data.best_achievable?.risk_percentage ?? 0),
    bestBand: data.best_achievable?.risk_category ?? "low",
    withYourDoctor,
    chips: chipsFor(Array.isArray(data.card_lines) ? data.card_lines : [], item, withYourDoctor),
  };
}
