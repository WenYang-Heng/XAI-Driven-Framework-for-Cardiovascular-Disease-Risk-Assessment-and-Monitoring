import type { FeatureKey, ModelKey } from "./types";

/** The Tehran study asked about heart disease and stroke in one question; the app asks two. */
export type ModelInput = FeatureKey | "earlier_disease";

/** What differs between the two studies behind the models: the questions, what the percentage counts, and who took part. */
export type Study = {
  inputs: ModelInput[];
  /** Completes "Estimated chance of … within 10 years". */
  estimateOf: string;
  /** Completes "70 people … within 10 years". */
  hadEvent: string;
  outcome: string;
  place: string;
  setting: string;
  /** Named where the numbers are explained, when the study's licence asks for it. */
  credit?: string;
};

const framingham: Study = {
  inputs: [
    "sex", "age", "current_smoker", "cigs_per_day", "bp_meds", "prevalent_stroke", "prevalent_hyp", "diabetes",
    "tot_chol", "sys_bp", "dia_bp", "bmi", "heart_rate", "glucose",
  ],
  estimateOf: "a first heart attack or stroke",
  hadEvent: "had a heart attack or stroke",
  outcome: "a first heart attack, fatal coronary heart disease or stroke",
  place: "one town in the United States",
  setting: "The study took place in the United States in the mid-20th century, so its participants may differ from this patient.",
};

const tehran: Study = {
  inputs: ["sex", "age", "current_smoker", "bp_meds", "diabetes", "tot_chol", "hdl", "sys_bp", "glucose", "earlier_disease"],
  estimateOf: "coronary heart disease, a stroke or death from either",
  hadEvent: "developed coronary heart disease, had a stroke or died from either",
  outcome: "a heart attack, unstable angina, coronary disease seen on an angiogram, a stroke or cardiovascular death",
  place: "one city in Iran",
  setting: "The study took place in Tehran, Iran, and began around the year 2000, so its participants may differ from this patient. The model has not been tested on patients in Malaysia.",
  credit: "Study data: Tehran Lipid and Glucose Study, shared by Sardarinia et al. 2016 (PLoS ONE, doi 10.1371/journal.pone.0167623) under CC BY 4.0. This model uses 10 of its inputs and the 10-year outcome.",
};

export const TEHRAN_MODEL: ModelKey = "tehran_network";

export const studyOf = (model: ModelKey): Study => (model === TEHRAN_MODEL ? tehran : framingham);

/** The study's inputs as the app records them, so a clinician can doubt the answer they gave. */
export const driversOf = (model: ModelKey): FeatureKey[] =>
  studyOf(model).inputs.flatMap((input) => (input === "earlier_disease" ? ["prevalent_chd" as const, "prevalent_stroke" as const] : [input]));
