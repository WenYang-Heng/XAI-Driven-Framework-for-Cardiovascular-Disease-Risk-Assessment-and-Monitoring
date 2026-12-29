import { differenceInYears, format } from "date-fns";
import { featureMeta } from "./constants";
import { isLabKey, LAB_UNIT, toMmol } from "../../lib/labUnits";
import type { FeatureKey, Patient } from "./types";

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
    return `${toMmol(feature, value).toFixed(1)} ${LAB_UNIT}`;
  }
  return meta.unit ? `${value} ${meta.unit}` : String(value);
}

/** HDL is counted in total cholesterol. The API refuses the pair too. */
export function hdlProblem(totalCholesterol?: number | null, hdl?: number | null) {
  return totalCholesterol && hdl && hdl >= totalCholesterol ? "Must be lower than total cholesterol, which includes it." : null;
}

/** Model comments saved before the app moved to mmol/L quote cholesterol in the old unit. */
export function withLabUnits(comment: string) {
  return comment.replace(/([\d.]+) mg\/dL/g, (_, value) => formatFeatureValue("tot_chol", Number(value)));
}

/** "7 Dec 2026" in every browser language, as on the patient's pages. */
export function formatDate(value?: string | null) {
  if (!value) {
    return "–";
  }
  return format(new Date(value), "d MMM yyyy");
}

/** "57 years old, female, reference P-001". What is not recorded is left out, and so is a reference already used as the name. */
export function patientFacts(patient: Pick<Patient, "patient_reference_id" | "display_name" | "date_of_birth" | "sex">, today = new Date()) {
  const facts = [
    patient.date_of_birth ? `${differenceInYears(today, new Date(patient.date_of_birth))} years old` : null,
    patient.sex === 1 ? "male" : patient.sex === 0 ? "female" : null,
    patient.display_name ? `reference ${patient.patient_reference_id}` : null,
  ].filter(Boolean).join(", ");
  return `${facts.charAt(0).toUpperCase()}${facts.slice(1)}`;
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

export function patientName(row: { display_name?: string | null; patient_reference_id?: string | null }) {
  return row.display_name || row.patient_reference_id || "Quick assessment (no patient)";
}
