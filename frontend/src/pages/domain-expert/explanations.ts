import { studyOf } from './studies';
import type { FeatureContribution, ModelKey, XaiExplanation } from './types';

function complete(rows: FeatureContribution[] | undefined, inputs: string[]) {
  return Array.isArray(rows) && rows.length === inputs.length
    && new Set(rows.map((row) => row?.feature)).size === inputs.length
    && rows.every((row) => inputs.includes(row?.feature) && Number.isFinite(row.value));
}

/** Check saved assessments too, including those produced before the concurrency fix. */
export function explanationMatches(xai: XaiExplanation | null | undefined, score: number, model: ModelKey): xai is XaiExplanation {
  const { inputs } = studyOf(model);
  if (!xai || !complete(xai.shap?.contributions, inputs) || !complete(xai.lime?.contributions, inputs)) return false;
  const { base_value, final_value, contributions } = xai.shap;
  if (![base_value, final_value, score].every((value) => Number.isFinite(value) && value >= 0 && value <= 1)) return false;
  // Older responses rounded each of the contributions, baseline and score to four decimals.
  const tolerance = (inputs.length + 2) * 0.00005 + Number.EPSILON;
  const reconstructed = contributions.reduce((sum, item) => sum + item.value, base_value);
  return Math.abs(final_value - score) < 0.00005 && Math.abs(reconstructed - score) <= tolerance;
}

export type AgreementStatus = "Match" | "Conflict" | "Missing" | "Near zero";

export function compareDirection(shap?: number, lime?: number): AgreementStatus {
  if (shap == null || lime == null) return "Missing";
  // The comparison table excludes weak signals from its direction count.
  if (Math.abs(shap) < 0.005 || Math.abs(lime) < 0.005) return "Near zero";
  return Math.sign(shap) === Math.sign(lime) ? "Match" : "Conflict";
}

export function deriveAgreement(xai: XaiExplanation) {
  const lime = new Map(xai.lime.contributions.map(({ feature, value }) => [feature, value]));
  const withStatus = (status: AgreementStatus) =>
    xai.shap.contributions.filter(({ feature, value }) => compareDirection(value, lime.get(feature)) === status).map(({ feature }) => feature);
  const matchCount = withStatus("Match").length;
  const conflicts = withStatus("Conflict");
  const comparable = matchCount + conflicts.length;
  if (!comparable) return { level: "Unavailable", matchCount, comparable, conflicts };
  const ratio = matchCount / comparable;
  const level = ratio >= 0.75 ? "High" : ratio >= 0.4 ? "Moderate" : "Low";
  return { level, matchCount, comparable, conflicts };
}
