/** Patient-facing wording for what-if cards (labels only; numbers always come from the server's card). */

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
  activity: "Physical activity",
  salt: "Salt",
  diet: "Eating habits",
  alcohol: "Alcohol",
  sleep: "Sleep",
  stress: "Stress",
};

/** "Where to start" rows ask the assistant how to get there (an information question, answered with guidelines). */
export const HOW_TO_REACH: Record<string, string> = {
  smoking: "How do I quit smoking? Can mQuit help?",
  weight: "How do I lose weight safely?",
  blood_pressure: "How do I lower my blood pressure?",
  cholesterol: "How do I lower my cholesterol?",
  glucose: "How do I keep my blood sugar in a healthy range?",
};

export const DOCTOR_NAMES: Record<string, string> = {
  blood_pressure: "stage 2 blood pressure",
  glucose: "blood sugar",
};

/** Message sent when a lever chip is removed; it names no change, so the server keeps only the remaining levers. */
export function withoutLeverMessage(lever: string) {
  return `Try it without the ${LEVER_NAMES[lever] ?? "last"} change`;
}

/** Rough check used only to show a card-shaped placeholder while a reply is on its way. */
export function looksLikeWhatIf(message: string) {
  return /\bwhat if\b|\bif i\b|\bbest i could\b|\bsuppose\b/i.test(message);
}

export const MAX_PINNED = 3;

export const MOVES_IN_STEPS = "This score moves in steps, so a change can leave the number where it was. It can still make a difference to your heart.";

export function smallCrossingText(crossing: { from_value: number; to_value: number; threshold: number }) {
  return `A small change (${crossing.from_value} → ${crossing.to_value}) crossed the score's cut-off of ${crossing.threshold}, so the estimate jumps. Real risk changes gradually, so this jump overstates the difference.`;
}

/** "13 Dec 2026". Times without a zone are UTC, as the server stores them. */
export function checkInDate(value: string) {
  const date = new Date(/(?:Z|[+-]\d\d:?\d\d)$/.test(value) ? value : `${value}Z`);
  return Number.isNaN(date.getTime()) ? "saved" : date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}
