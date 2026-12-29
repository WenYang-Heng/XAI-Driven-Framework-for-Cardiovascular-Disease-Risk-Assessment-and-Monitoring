import { isScoreCardMethod } from "./scoreCard";

/** Two estimates are compared only when the same method made both: the models count different things. */
export const TEHRAN_METHOD = "tehran_network";

type Result = { prediction_method?: string | null; score_card_version?: string | null };

/** The same for results that can be compared; null for the oldest models, which never are. */
export function comparisonKey(item: Result): string | null {
  if (item.prediction_method === TEHRAN_METHOD) return TEHRAN_METHOD;
  return isScoreCardMethod(item.prediction_method) ? `score card ${item.score_card_version ?? "older"}` : null;
}

/** The method results are compared under: the newest one's. */
export function newestKey(items: Result[]): string | null {
  return items.map(comparisonKey).find((key) => key !== null) ?? null;
}

export const isComparable = (item: Result, newest: string | null) => newest !== null && comparisonKey(item) === newest;

/** Tag shown next to results that were not made by the newest method. */
export function methodTag(item: Result, newest: string | null): string | null {
  if (isComparable(item, newest)) return null;
  if (isScoreCardMethod(item.prediction_method)) return newest === TEHRAN_METHOD ? "Earlier method" : "Older score";
  if (item.prediction_method === TEHRAN_METHOD) return "Other method";
  if (item.prediction_method === "framingham_ascvd_inspired_screening_v1") return "Backup estimate";
  return "Older model";
}
