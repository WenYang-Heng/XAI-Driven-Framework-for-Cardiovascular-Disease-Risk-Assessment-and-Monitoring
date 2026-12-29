import { featureMeta, modelLabels } from "../domain-expert/constants";
import type { FeatureKey } from "../domain-expert/types";
import { toMmol } from "../../lib/labUnits";
import { percent } from "../domain-expert/utils";
import type { AiAssistant, Drift, DriftFeature, FailureReason, FairnessAttribute, Performance, Report, RiskCounts, TargetMetric } from "./types";

export type Summary = { tone: "success" | "warning" | "soft"; title: string; detail: string };

export const metricLabels: Record<TargetMetric, string> = {
  auc_roc: "AUC",
  calibration_gap: "Average risk",
};

const actionLabels: Record<string, string> = {
  USER_LOGIN: "Signed in",
  USER_LOGOUT: "Signed out",
  PREDICTION_FAILED: "Risk estimate failed",
  CREATE_PREDICTION_REQUEST: "Risk estimate requested",
  GENERATE_PREDICTION_RESULT: "Risk estimate given",
  CREATE_PATIENT_ASSESSMENT: "Patient checked their risk",
  MARK_ASSESSMENT_ENTERED_IN_ERROR: "Assessment marked as entered in error",
  SIGN_OFF_ASSESSMENT: "Assessment signed off",
  SET_DEFAULT_MODEL: "Default model changed",
  GENERATE_MONITORING_REPORT: "Monitoring report made",
};

export function actionLabel(action: string) {
  if (actionLabels[action]) return actionLabels[action];
  if (action !== action.toUpperCase()) return action; // already written as a sentence
  const words = action.toLowerCase().replace(/_/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** "A", "A and B", "A, B and C" */
export function list(items: string[]) {
  return items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
}

export function performanceSummary(data: Pick<Performance, "default_model" | "models">): Summary | null {
  const model = data.models.find((item) => item.model_name === data.default_model);
  if (!model) return null;
  const { true_positive: found, false_negative: missed, false_positive: alarms, true_negative: clear } = model.confusion_matrix;
  const name = modelLabels[model.model_name];
  const below = model.below_target.map((key) => (key === "auc_roc" ? "AUC" : "average risk"));
  const judged = Boolean(model.calibration_metrics);
  const unjudged = judged ? "" : ". Average risk could not be checked";
  return {
    tone: below.length ? "warning" : judged ? "success" : "soft",
    title: below.length
      ? judged ? `${name} misses ${below.length} of 2 targets: ${list(below)}` : `${name} misses the AUC target${unjudged}`
      : judged ? `${name} meets both targets` : `${name} meets the AUC target${unjudged}`,
    detail: `At the 20% line it flagged ${found} of the ${found + missed} test patients who went on to have a cardiovascular event, and ${alarms} of the ${alarms + clear} who did not.`,
  };
}

export function fairnessFindings(attribute: Pick<FairnessAttribute, "groups">): string[] {
  const inText = (group: string) => (/^[A-Z][a-z]+$/.test(group) ? group.toLowerCase() : `people ${group.toLowerCase()}`);
  const best = attribute.groups
    .filter((group) => group.sensitivity_status !== "not_enough_data")
    .sort((a, b) => (b.sensitivity ?? 0) - (a.sensitivity ?? 0))[0];
  return attribute.groups.flatMap((group) => [
    ...(group.sensitivity_status === "misses_more"
      ? [`Finds ${percent(group.sensitivity)} of events in ${inText(group.group)}, against ${percent(best.sensitivity)} in ${inText(best.group)}.`]
      : []),
    ...(group.calibration_status === "underestimates" || group.calibration_status === "overestimates"
      ? [`${group.calibration_status === "underestimates" ? "Underestimates" : "Overestimates"} risk in ${inText(group.group)}: ${percent(group.predicted_rate)} predicted, ${percent(group.observed_rate)} happened.`]
      : []),
  ]);
}

export function inputLabel(feature: Pick<DriftFeature, "feature" | "label">) {
  if (feature.feature === "sex") return "Sex (share male)";
  // "Cigarettes per Day" already says its unit.
  const unit = feature.feature === "cigs_per_day" ? undefined : featureMeta[feature.feature as FeatureKey]?.unit;
  return unit ? `${feature.label} (${unit})` : feature.label;
}

export function driftSummary(data: Pick<Drift, "ready" | "current_size" | "left_out" | "min_records" | "records_outside_training" | "features">): Summary {
  const leftOut = data.left_out
    ? ` ${data.left_out} older assessment${data.left_out === 1 ? "" : "s"} without HDL or earlier heart disease ${data.left_out === 1 ? "was" : "were"} left out.`
    : "";
  const outside = data.records_outside_training
    ? `${data.records_outside_training} of ${data.current_size} assessments had a value outside the range the model learned from, so those estimates are less certain.`
    : data.current_size
      ? "Every value so far is inside the range the model learned from."
      : "Clinician assessments will be compared with the training patients as they come in.";
  const detail = outside + leftOut;
  if (!data.ready) {
    return {
      tone: data.records_outside_training ? "warning" : "soft",
      title: `Too early to judge: ${data.current_size} of the ${data.min_records} assessments needed`,
      detail,
    };
  }
  const moved = data.features.filter((item) => item.status === "significant").map((item) => item.label);
  return {
    tone: moved.length || data.records_outside_training ? "warning" : "success",
    title: moved.length
      ? `Clearly different from the training patients: ${list(moved)}`
      : "No input is clearly different from the training patients",
    detail,
  };
}

// --- AI assistant ---

export const MIN_AI_REQUESTS = 20;

const failureReasons: Record<FailureReason, string> = {
  no_key: "The server has no OpenAI key.",
  timeout: "OpenAI is taking too long to answer.",
  no_connection: "The server can't reach OpenAI.",
  openai_limit: "OpenAI is refusing them: too many requests, or no credit left.",
  rejected: "OpenAI is rejecting the key or the request.",
  openai_error: "OpenAI is reporting an error.",
  cut_off: "The answers are being cut off.",
  empty: "The answers are coming back empty.",
  other: "The server log has the cause.",
};

export function aiSummary(data: Pick<AiAssistant, "days" | "requests" | "last_24_hours" | "chat" | "month" | "alerts">): Summary {
  const { requests, last_24_hours: today, month } = data;
  const period = `in the last ${data.days} days`;
  const budget = `${ringgit(month.cost_rm)} of the RM${month.budget_rm} budget for this month is used`;
  if (data.alerts.includes("ai_failing")) {
    return {
      tone: "warning",
      title: `The AI is failing: ${today.unavailable} of ${today.total} requests in the last 24 hours`,
      detail: `${today.main_reason ? `${failureReasons[today.main_reason]} ` : ""}Patients are given answers written by the app instead.${
        data.alerts.includes("budget") ? ` ${budget}.` : ""}`,
    };
  }
  const counts = `In the last ${data.days} days, ${requests.unavailable} of ${requests.total} AI requests failed and the checks blocked ${data.chat.blocked} chat answers.`;
  if (data.alerts.includes("budget")) return { tone: "warning", title: budget, detail: counts };
  if (!requests.total && !data.chat.total) {
    return { tone: "soft", title: `Nothing counted ${period}`, detail: "Chat messages and action plans are counted from the day this page went live." };
  }
  if (requests.total < MIN_AI_REQUESTS) {
    return { tone: "soft", title: `Too early to judge: ${requests.total} AI request${requests.total === 1 ? "" : "s"} ${period}`, detail: counts };
  }
  if (requests.unavailable > 0.05 * requests.total) {
    return { tone: "soft", title: `${requests.unavailable} of ${requests.total} AI requests failed ${period}`, detail: "Too few failed in the last 24 hours to raise an alert." };
  }
  return { tone: "success", title: `The AI is answering${month.budget_rm ? " and within budget" : ""}`, detail: counts };
}

/** A small share is never rounded down to nothing. */
export function share(part: number, whole: number) {
  if (!whole) return "–";
  return part && part / whole < 0.01 ? "Under 1%" : percent(part / whole);
}

export function ringgit(value: number) {
  return value && value < 0.01 ? "Under RM0.01" : `RM${value.toFixed(2)}`;
}

export function seconds(milliseconds: number | null) {
  return milliseconds === null ? "–" : `${(milliseconds / 1000).toFixed(1)} s`;
}

// --- CSV ---

type Row = [section: string, item: string, measure: string, value: string | number];

/** Quotes a cell, and stops a spreadsheet from running text that starts like a formula. */
function cell(value: string | number) {
  const text = typeof value === "string" && /^[=+\-@\t\r]/.test(value) ? `'${value}` : String(value);
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export function reportCsv(report: Report): string {
  const blank = (value: number | null | undefined) => value ?? "";
  const counts = (item: string, risk: RiskCounts): Row[] =>
    ([["Total", risk.total], ["Low risk", risk.low], ["Moderate risk", risk.moderate], ["High risk", risk.high]] as const)
      .map(([measure, value]) => ["Assessment activity", item, measure, value]);
  const missing = (section: string): Row[] => [[section, "", "Not available when this report was made", ""]];
  const { overview, performance, fairness, drift } = report;

  const rows: Row[] = [
    ["Report", "", "Made at", report.generated_at],
    ["Report", "", "Days covered", report.days],
    ...counts("Clinician assessments", overview.clinician),
    ...counts("Patient check-ins", overview.patient),
    ["Assessment activity", "", "Active users", overview.active_users],
    ["Assessment activity", "", "Failed runs", overview.failed_runs],
    ...overview.daily.flatMap((day): Row[] => [
      ["Assessment activity", day.day, "Clinician assessments", day.clinician],
      ["Assessment activity", day.day, "Patient check-ins", day.patient],
    ]),
    ...(performance
      ? performance.models.flatMap((model): Row[] => {
          const name = modelLabels[model.model_name];
          return [
            ["Model performance", name, "Accuracy", model.accuracy],
            ["Model performance", name, "AUC", model.auc_roc],
            ["Model performance", name, "Average predicted risk", blank(model.calibration_metrics?.mean_predicted_risk)],
            ["Model performance", name, "Observed event rate", blank(model.calibration_metrics?.observed_rate)],
            ["Model performance", name, "Sensitivity at 10%", blank(model.moderate_cutoff?.sensitivity_recall)],
            ["Model performance", name, "Specificity at 10%", blank(model.moderate_cutoff?.specificity)],
            ["Model performance", name, "Sensitivity at 20%", model.sensitivity_recall],
            ["Model performance", name, "Specificity at 20%", model.specificity],
            ["Model performance", name, "Targets missed", model.below_target.map((key) => metricLabels[key]).join("; ") || "None"],
          ];
        })
      : missing("Model performance")),
    ...(fairness
      ? fairness.attributes.flatMap((attribute) => attribute.groups.flatMap((group): Row[] => {
          const section = `Fairness (${modelLabels[fairness.model_name]})`;
          return [
            [section, group.group, "People", group.sample_size],
            [section, group.group, "Events", group.events],
            [section, group.group, "Average predicted risk", group.predicted_rate],
            [section, group.group, "Observed rate", group.observed_rate],
            [section, group.group, "Events found", blank(group.sensitivity)],
            [section, group.group, "False alarms", blank(group.false_positive_rate)],
          ];
        }))
      : missing("Fairness")),
    ...(drift
      ? [
          ["Input drift", "", "Assessments compared", drift.current_size] as Row,
          ...drift.features.flatMap((item): Row[] => [
            ["Input drift", inputLabel(item), "Training average", toMmol(item.feature, item.training_mean)],
            ["Input drift", inputLabel(item), "Current average", item.current_mean === null ? "" : toMmol(item.feature, item.current_mean)],
            ["Input drift", inputLabel(item), "Outside training range", item.outside_training],
            ["Input drift", inputLabel(item), "PSI", item.psi ?? "Not enough data"],
          ]),
        ]
      : missing("Input drift")),
  ];
  return [["Section", "Item", "Measure", "Value"], ...rows].map((row) => row.map(cell).join(",")).join("\r\n");
}
