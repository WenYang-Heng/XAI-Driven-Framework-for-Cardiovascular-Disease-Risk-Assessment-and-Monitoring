/** Patient-facing wording for what-if cards (labels only; numbers always come from the server's card). */
import type { ChatbotWhatIf } from "../chatbotApi";

export const LEVER_NAMES: Record<string, string> = {
  smoking: "smoking",
  weight: "weight",
  blood_pressure: "blood pressure",
  cholesterol: "cholesterol",
  glucose: "blood sugar",
};

/** "Blood pressure": a change whose new value has not been scored yet. */
export function leverTitle(lever: string) {
  const name = LEVER_NAMES[lever] ?? lever;
  return name.charAt(0).toUpperCase() + name.slice(1);
}

export const HABIT_NAMES: Record<string, string> = {
  weight: "Weight",
  activity: "Physical activity",
  salt: "Salt",
  diet: "Eating habits",
  alcohol: "Alcohol",
  sleep: "Sleep",
  stress: "Stress",
};

export const DOCTOR_NAMES: Record<string, string> = {
  blood_pressure: "stage 2 blood pressure",
  glucose: "blood sugar",
};

/** Rough check used only to show a card-shaped placeholder while a reply is on its way. */
export function looksLikeWhatIf(message: string) {
  return /\bwhat if\b|\bif i\b|\bbest i could\b|\bsuppose\b/i.test(message);
}

export const HIGH_RISK_CAVEAT = "This estimate may be less accurate at higher risk levels.";

export const HOW_TO_GET_THERE = "How do I get there?";

/** Hidden for now: the chat, the what-if card and the simulator offer no "How do I get there?" button. Typing it is still answered. */
export const SHOW_HOW_TO_GET_THERE = false;

/** False for a "How do I get there?" suggestion while it is hidden. */
export const offered = (message: string) => SHOW_HOW_TO_GET_THERE || message !== HOW_TO_GET_THERE;

/** What the percentage is a chance of. Results stored before there were two models came from the score card. */
export const isTehranCard = (card: Pick<ChatbotWhatIf, "method">) => card.method === "tehran_network";
export const chanceOf = (card: Pick<ChatbotWhatIf, "method">) => (isTehranCard(card) ? "heart disease or a stroke" : "a heart attack or stroke");

export const TOO_SMALL = "This change is too small to move the estimate. It can still make a difference to your heart.";

export const MOVES_IN_STEPS = "This score moves in steps, so a change can leave the number where it was. It can still make a difference to your heart.";

export function smallCrossingText(crossing: { from_value: number; to_value: number; threshold: number }) {
  return `A small change (${crossing.from_value} → ${crossing.to_value}) crossed the score's cut-off of ${crossing.threshold}, so the estimate jumps. Real risk changes gradually, so this jump overstates the difference.`;
}

/** "13 Dec 2026". Times without a zone are UTC, as the server stores them. */
export function checkInDate(value: string) {
  const date = new Date(/(?:Z|[+-]\d\d:?\d\d)$/.test(value) ? value : `${value}Z`);
  return Number.isNaN(date.getTime()) ? "saved" : date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

/** "82 kg", "80 kg" -> "82 → 80 kg": the unit once. */
export function fromTo(from: string, to: string) {
  const unit = / \S+$/.exec(to)?.[0];
  return `${unit && /^\d/.test(from) && from.endsWith(unit) ? from.slice(0, -unit.length) : from} → ${to}`;
}

/** The server names a category by its key; the controls name it by its range. */
const RANGE_WORDS: Record<string, Record<string, string>> = {
  cholesterol: { "above normal": "borderline", "well above normal": "high" },
  glucose: { "above normal": "prediabetes range", "well above normal": "diabetes range" },
};

/** One change with its values: "Quit smoking", "Weight 82 → 80 kg". */
export function changeTitle(change: ChatbotWhatIf["changes"][number]) {
  return change.lever === "smoking" ? "Quit smoking" : `${leverTitle(change.lever)} ${fromTo(ranged(change.lever, change.from_value), ranged(change.lever, change.to_value))}`;
}

const ranged = (lever: string, value: string) => RANGE_WORDS[lever]?.[value.toLowerCase()] ?? value;

/** What was tried, with its values: "Quit smoking · Weight 82 → 80 kg". */
export function scenarioTitle(card: ChatbotWhatIf) {
  if (card.best_achievable_only) return "Every factor you can change";
  if (!card.changes.length) return "Same values as your check-in";
  return card.changes.map(changeTitle).join(" · ");
}

/** What is only reached with a doctor, or null. */
export function doctorNote(card: ChatbotWhatIf) {
  if (card.best_achievable_only) {
    return card.with_your_doctor.length ? `Reaching this includes ${card.with_your_doctor.map((item) => DOCTOR_NAMES[item] ?? item).join(" and ")} targets worked on with your doctor.` : null;
  }
  return card.notes.includes("bp_with_doctor") ? "A bottom blood pressure number of 100 or more is lowered with your doctor, usually with treatment." : null;
}
