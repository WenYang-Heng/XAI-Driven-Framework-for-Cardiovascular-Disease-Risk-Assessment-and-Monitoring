import type { FeatureKey, ModelKey } from "./types";

/** The Tehran study asked about heart disease and stroke in one question; the app asks two. */
export type ModelInput = FeatureKey | "earlier_disease";

/** What differs between the two studies behind the models: the questions, what the percentage counts, and the limits. */
export type Study = {
  name: string;
  trainedOn: string;
  inputs: ModelInput[];
  /** Completes "Estimated chance of … within 10 years". */
  estimateOf: string;
  /** Completes "70 people … within 10 years". */
  hadEvent: string;
  outcome: string;
  place: string;
  setting: string;
  limitations: string[];
  preparation: [term: string, description: string][];
};

const framingham: Study = {
  name: "Framingham Heart Study",
  trainedOn: "3,730 adults · 10-year CVD",
  inputs: [
    "sex", "age", "current_smoker", "cigs_per_day", "bp_meds", "prevalent_stroke", "prevalent_hyp", "diabetes",
    "tot_chol", "sys_bp", "dia_bp", "bmi", "heart_rate", "glucose",
  ],
  estimateOf: "a first heart attack or stroke",
  hadEvent: "had a heart attack or stroke",
  outcome: "a first heart attack, fatal coronary heart disease or stroke",
  place: "one town in the United States",
  setting: "The study took place in the United States in the mid-20th century, so its participants may differ from this patient.",
  limitations: [
    "Trained on a mid-20th-century US cohort that is predominantly white. Calibration may differ in other populations.",
    "Covers ages 32–70. Estimates outside that range are extrapolations and are flagged as such.",
    "Predicts a first heart attack, coronary death or stroke. Angina, heart failure and other vascular disease are not counted, and the estimate does not apply to patients who have already had a stroke.",
    "Does not use HDL cholesterol, family history or ethnicity, which established risk scores include.",
  ],
  preparation: [
    ["Source", "Framingham Heart Study teaching dataset: 4,240 adults, 15 inputs. Outcome = first heart attack, coronary death or stroke within 10 years, rebuilt from the NHLBI teaching dataset's event dates."],
    ["Inputs", "14 of the 15 inputs. Education is excluded because it is not a clinical risk factor."],
    ["Missing values", "489 records with any missing value and 21 with a previous stroke are removed, leaving 3,730 records (9.0% had the outcome)."],
    ["Split", "80% training (2,984) / 20% held-out test (746), stratified on the outcome. Cross-validation uses the training part only."],
  ],
};

// The figures are checked in server-ml/tests/test_tehran_model.py.
const tehran: Study = {
  name: "Tehran Lipid and Glucose Study",
  trainedOn: "2,793 adults at raised risk · 10-year CVD",
  inputs: ["sex", "age", "current_smoker", "bp_meds", "diabetes", "tot_chol", "hdl", "sys_bp", "glucose", "earlier_disease"],
  estimateOf: "coronary heart disease, a stroke or death from either",
  hadEvent: "developed coronary heart disease, had a stroke or died from either",
  outcome: "a heart attack, unstable angina, coronary disease seen on an angiogram, a stroke or cardiovascular death",
  place: "one city in Iran",
  setting: "The study took place in Tehran, Iran, and began around the year 2000, so its participants may differ from this patient.",
  limitations: [
    "Learned from people in Tehran, Iran. It has not been tested on patients in Malaysia.",
    "Made for adults aged 30 or over with high blood pressure, raised blood sugar, or earlier heart disease or stroke. The test results above are for that group. For everyone aged 30 or over, the 20% line finds 62% of the people who go on to have an event and correctly leaves out 85% of the others.",
    "Patients with earlier heart disease or stroke are always shown as high risk, without a percentage. For the rest of the group it was made for, the 20% line finds 67% of events and correctly leaves out 71% of the others.",
    "Nobody in the study was under 30, so no percentage is shown for them. Few were over 79, so those estimates are less certain.",
    "Counts more kinds of heart disease than the four Framingham models, so its percentages often read higher.",
    "Does not use diastolic pressure, BMI, heart rate, cigarettes per day, family history or ethnicity.",
  ],
  preparation: [
    ["Source", "Tehran Lipid and Glucose Study, shared by Sardarinia et al. 2016 (PLoS ONE, doi 10.1371/journal.pone.0167623) under CC BY 4.0. This app keeps 10 inputs and the outcome, without participant numbers or dates."],
    ["Outcome", "A heart attack, unstable angina, coronary disease seen on an angiogram, a stroke or cardiovascular death within 10 years: 743 of 6,147 adults aged 30 or over (12.1%)."],
    ["Who it learned from", "The 2,793 with high blood pressure (140/90 mmHg or medicine), raised blood sugar (5.6 mmol/L or more, or diabetes), or earlier heart disease or stroke. 20.9% had the outcome. People with a missing reading, or lost before 10 years, are left out."],
    ["Split", "80% training (2,244) / 20% held-out test (549), with relatives kept in the same part. Cross-validation covers all 2,793."],
  ],
};

export const TEHRAN_MODEL: ModelKey = "tehran_network";

export const studyOf = (model: ModelKey): Study => (model === TEHRAN_MODEL ? tehran : framingham);

/** The study's inputs as the app records them, so a clinician can doubt the answer they gave. */
export const driversOf = (model: ModelKey): FeatureKey[] =>
  studyOf(model).inputs.flatMap((input) => (input === "earlier_disease" ? ["prevalent_chd" as const, "prevalent_stroke" as const] : [input]));
