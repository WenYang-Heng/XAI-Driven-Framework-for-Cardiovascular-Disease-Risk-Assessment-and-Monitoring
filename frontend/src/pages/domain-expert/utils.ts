import { featureLabels, featureMeta } from "./constants";
import { fromMgdl, isLabKey } from "./labUnits";
import type { FeatureContribution, FeatureKey } from "./types";

export function riskLabel(level?: string | null) {
  if (!level) {
    return "Pending";
  }
  return `${level.charAt(0).toUpperCase()}${level.slice(1)}`;
}

export function riskTone(level?: string | null): "green" | "amber" | "red" | "slate" {
  if (level === "high") {
    return "red";
  }
  if (level === "moderate") {
    return "amber";
  }
  if (level === "low") {
    return "green";
  }
  return "slate";
}

export function percent(value?: number | null, digits = 0) {
  return value === null || value === undefined ? "–" : `${(value * 100).toFixed(digits)}%`;
}

/** Where the moderate and high bands start. */
const BAND_CUTOFFS = [0.1, 0.2];

/**
 * A risk estimate as a whole percentage: decimals would suggest more certainty than the model has. Just below a band
 * cut-off one decimal is kept, so a moderate 19.6% never reads "20%", which is high.
 */
export function riskPercent(risk?: number | null) {
  if (risk === null || risk === undefined) {
    return "–";
  }
  if (risk < 0.005) {
    return "<1%";
  }
  const whole = Math.round(risk * 100);
  return BAND_CUTOFFS.some((cutoff) => risk < cutoff && whole >= cutoff * 100)
    ? `${(Math.floor(risk * 1000) / 10).toFixed(1)}%`
    : `${whole}%`;
}

export function sortedByMagnitude(contributions: FeatureContribution[] = []) {
  return [...contributions].sort((a, b) => Math.abs(b.value) - Math.abs(a.value));
}

export function displayContributions(contributions: FeatureContribution[] = []) {
  return contributions.map((item) => ({
    ...item,
    featureLabel: featureLabels[item.feature] ?? item.feature,
  }));
}

export function formatFeatureValue(feature: string, value: number | null | undefined) {
  if (value === null || value === undefined) {
    return "Not recorded";
  }
  const meta = featureMeta[feature as FeatureKey];
  if (!meta) {
    return String(value);
  }
  if (meta.kind === "binary") {
    return value === 1 ? (meta.yes ?? "Yes") : (meta.no ?? "No");
  }
  if (isLabKey(feature)) {
    return `${fromMgdl(feature, value, "mmol/L").toFixed(1)} mmol/L (${value} mg/dL)`;
  }
  return meta.unit ? `${value} ${meta.unit}` : String(value);
}

/** Saved model comments quote cholesterol in mg/dL only; show the patient's value in both units. */
export function withLabUnits(comment: string) {
  return comment.replace(/^(Total cholesterol of )([\d.]+) mg\/dL/, (_, start, value) => start + formatFeatureValue("tot_chol", Number(value)));
}

export function formatDate(value?: string | null) {
  if (!value) {
    return "–";
  }
  return new Date(value).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

export function ageLabel(days: number | null | undefined) {
  if (days === null || days === undefined) {
    return null;
  }
  if (days < 1) {
    return "today";
  }
  if (days < 60) {
    return `${days} day${days === 1 ? "" : "s"} ago`;
  }
  const months = Math.round(days / 30);
  return months < 24 ? `${months} months ago` : `${Math.round(days / 365)} years ago`;
}
