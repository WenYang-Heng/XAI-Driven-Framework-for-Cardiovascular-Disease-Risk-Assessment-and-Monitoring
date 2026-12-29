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
