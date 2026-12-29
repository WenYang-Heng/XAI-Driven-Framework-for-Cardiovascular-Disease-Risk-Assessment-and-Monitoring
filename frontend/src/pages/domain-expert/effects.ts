import { featureLabels, featureMeta, modelLabels } from "./constants";
import { deriveAgreement, explanationMatches } from "./explanations";
import { studyOf, TEHRAN_MODEL, type ModelInput } from "./studies";
import type { AssessmentDetail, EstimateContext, FactorKey, FeatureContribution, FeatureKey, ModelAgreement, ModelKey } from "./types";
import { formatFeatureValue, riskPercent } from "./utils";

/** Inputs a clinician reads as one factor. Same groups as in server-ml, plus the ones same-age peers share. */
const FACTORS: Record<FactorKey, { label: string; features: ModelInput[] }> = {
  age: { label: "Age", features: ["age"] },
  sex: { label: "Sex", features: ["sex"] },
  blood_pressure: { label: "Blood pressure", features: ["sys_bp", "dia_bp", "prevalent_hyp", "bp_meds"] },
  smoking: { label: "Smoking", features: ["current_smoker", "cigs_per_day"] },
  cholesterol: { label: "Cholesterol", features: ["tot_chol"] },
  hdl: { label: "HDL cholesterol", features: ["hdl"] },
  glucose: { label: "Glucose", features: ["glucose", "diabetes"] },
  bmi: { label: "BMI", features: ["bmi"] },
  heart_rate: { label: "Heart rate", features: ["heart_rate"] },
  stroke: { label: "Previous stroke", features: ["prevalent_stroke"] },
  earlier_disease: { label: "Earlier heart disease or stroke", features: ["earlier_disease"] },
};
const factorKeys = Object.keys(FACTORS) as FactorKey[];

/** Under half a percentage point: too small to name as a reason. */
const SMALL = 0.005;

export type EffectRow = {
  key: string;
  label: string;
  reading: string;
  value: number;
  from: number;
  to: number;
};

export type Effects = {
  /** Same-age, same-sex peers, or the average study participant when there are none to compare with. */
  reference: "peers" | "average";
  who: string;
  startLabel: string;
  start: number;
  end: number;
  rows: EffectRow[];
  isSmoker: boolean;
};

/** The steps from a typical person to this patient, or null when no explanation adds up to the estimate. */
export function buildEffects(assessment: AssessmentDetail, context: EstimateContext | null): Effects | null {
  const inputs = assessment.input_features ?? {};
  const model = assessment.model_name;
  const xai = explanationMatches(assessment.xai, assessment.risk_score, model) ? assessment.xai : null;
  const person = inputs.sex === 1 ? "man" : "woman";

  let start: number;
  let values: [FactorKey, number][];
  const peers = context?.available ? context.peers : null;
  if (peers) {
    start = peers.typical_risk;
    values = peers.effects.map(({ factor, value }) => [factor, value]);
  } else if (xai) {
    start = xai.shap.base_value;
    const shap = sumByFactor(xai.shap.contributions);
    const asked = factorKeys.filter((factor) => FACTORS[factor].features.some((feature) => studyOf(model).inputs.includes(feature)));
    values = asked.filter((factor) => factor !== "stroke" || shap[factor] !== 0).map((factor) => [factor, shap[factor]]);
  } else {
    return null;
  }

  const steps = values
    .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]))
    .map(([factor, value]) => ({
      key: factor as string,
      label: labelOf(factor, model, inputs),
      reading: reading(factor, model, inputs),
      value,
    }));
  const large = steps.filter((step) => Math.abs(step.value) >= SMALL);
  const small = steps.filter((step) => Math.abs(step.value) < SMALL);
  const shown = small.length < 2 ? steps : [...large, {
    key: "small",
    label: large.length ? list(small.map((step) => step.label)) : "All readings",
    reading: large.length ? list(small.map((step) => step.reading)) : "Each under half a point",
    value: small.reduce((sum, step) => sum + step.value, 0),
  }];

  let running = start;
  const rows = shown.map((step) => {
    const from = running;
    running += step.value;
    return { ...step, from, to: running };
  });
  return {
    reference: peers ? "peers" : "average",
    who: peers ? `a typical ${person} of the same age` : "the average person in the study",
    startLabel: peers ? `Typical ${person}, ${inputs.age}` : "Average person in the study",
    start,
    end: assessment.risk_score,
    rows,
    isSmoker: inputs.current_smoker === 1,
  };
}

export function effectTitle({ start, end }: Pick<Effects, "start" | "end">) {
  const [from, to] = [riskPercent(start), riskPercent(end)];
  return from === to ? `Why ${to}?` : `Why ${to} and not ${from}?`;
}

/** The chart in words: what moves this estimate most, compared with whom. */
export function effectSentence({ rows, who, isSmoker }: Effects) {
  const name = (row: EffectRow) => (row.key === "smoking" && !isSmoker ? "smoking status" : lowerFirst(row.label));
  const named = rows.filter((row) => row.key !== "small");
  const up = named.filter((row) => row.value >= SMALL);
  const down = named.filter((row) => row.value <= -SMALL);
  const [first, second] = up.length ? up : down;
  if (!first) {
    return `Compared with ${who}, no single reading changes the estimate by half a point or more.`;
  }
  const effect = up.length ? "adds the most to the estimate" : "lowers the estimate the most";
  const followedBy = second ? `, followed by ${name(second)}` : "";
  const lowers = up.length && down.length ? ` ${upperFirst(name(down[0]))} lowers it the most.` : "";
  return `Compared with ${who}, this patient's ${name(first)} ${effect}${followedBy}.${lowers}`;
}

/**
 * Whether LIME backs up SHAP, or null when nothing can be compared. Kept apart from the steps: those start from people of the
 * same age, while both saved explanations start from the whole study and list each input on its own.
 */
export function limeSentence({ xai, risk_score, model_name }: Pick<AssessmentDetail, "xai" | "risk_score" | "model_name">) {
  if (!explanationMatches(xai, risk_score, model_name)) return null;
  const { matchCount, comparable, conflicts } = deriveAgreement(xai);
  if (!comparable) return null;
  const count = conflicts.length ? `${matchCount} of ${comparable} inputs` : comparable === 1 ? "the only input" : `all ${comparable} inputs`;
  const names = conflicts.map((feature) => lowerFirst(featureLabels[feature]));
  const differs = names.length ? ` It differs for ${names.join(", ").replace(/, ([^,]+)$/, " and $1")}.` : "";
  return `Cross-check: a second method, LIME, points the same way as SHAP for ${count} with a clear effect, compared with the average person in the study.${differs}`;
}

/** The estimate as a count of people. Follows riskPercent: a moderate 19.6% is never "20 in 100". */
export function peopleIn100(risk: number) {
  if (risk < 0.005) {
    return "fewer than 1 in 100";
  }
  const whole = Math.round(risk * 100);
  return riskPercent(risk) === `${whole}%` ? `about ${whole} in 100` : `just under ${whole} in 100`;
}

/** Where the low / moderate / high scale ends: 40%, or further when the estimate or its range needs it. */
export function scaleMax(risk: number, rangeHigh?: number | null) {
  const highest = Math.max(risk, rangeHigh ?? 0);
  return [0.4, 0.6, 0.8].find((end) => highest <= end * 0.97) ?? 1;
}

/** One line on whether the other models from the same study put this patient in the same band. */
export function agreementText(agreement: ModelAgreement | null, model: ModelKey) {
  const scores = agreement?.available ? agreement.scores.filter((score) => studyOf(score.model_name) === studyOf(model)) : [];
  if (scores.length < 2) {
    return null;
  }
  const count = (level: string) => scores.filter((score) => score.risk_level === level).length;
  const common = scores.reduce((best, score) => (count(score.risk_level) > count(best) ? score.risk_level : best), scores[0].risk_level);
  const others = scores.filter((score) => score.risk_level !== common);
  if (!others.length) {
    return `All ${scores.length} models say ${common} risk.`;
  }
  const named = others.map((score) => `${modelLabels[score.model_name]} says ${score.risk_level} (${riskPercent(score.risk_score)}).`);
  return [`${count(common)} of ${scores.length} models say ${common} risk.`, ...named].join(" ");
}

function sumByFactor(contributions: FeatureContribution[]) {
  const values = new Map<string, number>(contributions.map(({ feature, value }) => [feature, value]));
  return Object.fromEntries(
    factorKeys.map((factor) => [factor, FACTORS[factor].features.reduce((sum, feature) => sum + (values.get(feature) ?? 0), 0)]),
  ) as Record<FactorKey, number>;
}

function labelOf(factor: FactorKey, model: ModelKey, inputs: Partial<Record<FeatureKey, number>>) {
  if (factor === "glucose" && inputs.diabetes === 1) return "Glucose and diabetes";
  // HDL has a row of its own in the Tehran model.
  return factor === "cholesterol" && model === TEHRAN_MODEL ? "Total cholesterol" : FACTORS[factor].label;
}

/** What was recorded for a factor, in the units and words used on the ward. Leaves out what the model does not use. */
function reading(factor: FactorKey, model: ModelKey, inputs: Partial<Record<FeatureKey, number>>) {
  const tehran = model === TEHRAN_MODEL;
  switch (factor) {
    case "blood_pressure":
      return [
        tehran ? `${inputs.sys_bp} ${featureMeta.sys_bp.unit} systolic` : `${inputs.sys_bp}/${inputs.dia_bp} ${featureMeta.sys_bp.unit}`,
        !tehran && inputs.prevalent_hyp === 1 ? "hypertension" : "",
        inputs.bp_meds === 1 ? "on medication" : "",
      ].filter(Boolean).join(", ");
    case "smoking":
      if (inputs.current_smoker !== 1) return "Does not smoke";
      return tehran ? "Smokes" : `${inputs.cigs_per_day} a day`;
    case "earlier_disease":
      return inputs.prevalent_chd === 1 || inputs.prevalent_stroke === 1 ? "Yes" : "None";
    default: {
      const key = FACTORS[factor].features[0] as FeatureKey;
      return formatFeatureValue(key, inputs[key]);
    }
  }
}

const lowerFirst = (label: string) => (/^[A-Z]{2}/.test(label) ? label : label.charAt(0).toLowerCase() + label.slice(1));
const list = (items: string[]) => items.map((item, index) => (index ? lowerFirst(item) : item)).join(", ");
const upperFirst = (label: string) => label.charAt(0).toUpperCase() + label.slice(1);
