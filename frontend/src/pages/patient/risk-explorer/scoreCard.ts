/**
 * Helpers for assessments scored by the FasterRisk score card (server-api `score_card.py`).
 * Patients never see the card's points: factors are shown biggest first and, when changeable, with a "what if" estimate.
 */

export const SCORE_CARD_METHOD = "fasterrisk_score_card";

export type ScoreCardEffect = "biggest" | "medium" | "smaller";

export type ScoreCardFactor = {
  key: string;
  label: string;
  applies: boolean;
  /** Internal ordering only; never shown. */
  weight: number;
  effect: ScoreCardEffect | null;
  changeable: boolean;
  risk_if_changed: number | null;
  change_hint: string | null;
  note: string | null;
};

export type ScoreCardExplanation = {
  /** What the card estimates, e.g. "10-year chance of a heart attack or stroke" (older card: coronary heart disease). */
  outcome: string;
  /** Which card scored it (server-api `CARD_VERSION`); missing on results from the older 6-rule card. */
  card_version?: string;
  factors: ScoreCardFactor[];
};

/** Risk bands used by every score card (10% and 20% cut-offs). */
export const SCORE_CARD_BANDS = { moderateFrom: 0.1, highFrom: 0.2 };
/** Bands the older CVD models used. */
export const OLDER_MODEL_BANDS = { moderateFrom: 0.31, highFrom: 0.71 };

export function isScoreCardMethod(method?: string | null) {
  return method === SCORE_CARD_METHOD;
}

export function scoreCardOf(explanation: unknown): ScoreCardExplanation | null {
  if (!explanation || typeof explanation !== "object" || Array.isArray(explanation)) return null;
  const card = (explanation as { score_card?: ScoreCardExplanation }).score_card;
  return card && Array.isArray(card.factors) ? card : null;
}

/** Whole-number percent: the card is a rough guide, so decimals would suggest false precision. */
export function wholePercent(risk: number) {
  return Math.round(risk * 100);
}

type VersionedResult = { prediction_method?: string | null; score_card_version?: string | null };

/** Card version of the newest score-card result: only results from this card are compared. */
export function currentCardVersion(items: VersionedResult[]): string | null {
  const latest = items.find((item) => isScoreCardMethod(item.prediction_method));
  return latest ? (latest.score_card_version ?? null) : null;
}

/** Scored by the same card as `version`, so the two estimates can be compared. */
export function isComparable(item: VersionedResult, version: string | null) {
  return isScoreCardMethod(item.prediction_method) && (item.score_card_version ?? null) === version;
}

/** Tag shown next to results that were not scored by the current score. */
export function methodTag(item: VersionedResult, version: string | null): string | null {
  if (isComparable(item, version)) return null;
  if (isScoreCardMethod(item.prediction_method)) return "Older score";
  if (item.prediction_method === "framingham_ascvd_inspired_screening_v1") return "Backup estimate";
  return "Older model";
}
