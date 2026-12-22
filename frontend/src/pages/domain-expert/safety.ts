import type { ClinicalSafety, RiskLevel } from './types';
import { riskLabel, riskPercent } from './utils';

/**
 * How to show a result once the guideline rules from server-api are applied. A rule wins over a lower model band,
 * and a score that does not apply to the patient (e.g. after a stroke) is never shown.
 */
export function riskDisplay(modelLevel: RiskLevel, score?: number | null, safety?: ClinicalSafety | null): {
  level: RiskLevel;
  text: string;
  source: "model" | "guideline" | "not_applicable";
} {
  const level = safety?.risk_category ?? modelLevel;
  if (safety && !safety.score_applies) {
    return { level, text: `${riskLabel(level)} · score not used`, source: "not_applicable" };
  }
  if (level !== modelLevel) {
    return { level, text: `${riskLabel(level)} · by guideline`, source: "guideline" };
  }
  const detail = score !== null && score !== undefined ? ` · ${riskPercent(score)}` : "";
  return { level, text: `${riskLabel(level)}${detail}`, source: "model" };
}
