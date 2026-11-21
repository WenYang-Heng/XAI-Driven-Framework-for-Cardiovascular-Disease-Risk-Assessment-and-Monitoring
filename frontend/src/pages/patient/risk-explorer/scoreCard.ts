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
  outcome: string;
  factors: ScoreCardFactor[];
};

/** Risk bands used by the score card (10-year coronary heart disease). */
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

/** Tag shown next to results that were not scored by the current score. */
export function methodTag(method?: string | null): string | null {
  if (isScoreCardMethod(method)) return null;
  if (method === "framingham_ascvd_inspired_screening_v1") return "Backup estimate";
  return "Older model";
}
