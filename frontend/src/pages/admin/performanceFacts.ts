import { percent } from "../domain-expert/utils";
import type { ModelResult, Performance } from "./types";

export type PerformanceFact = {
  id: string;
  label: string;
  result: string;
  /** What the figure means, with the counts behind it. */
  meaning: string;
  /** Only the two measures with a target in the project report have one. */
  target?: { text: string; met: boolean };
};

/** One model's main results in plain figures: the two measures with a target first. */
export function performanceFacts({ targets }: Pick<Performance, "targets">, model: ModelResult): PerformanceFact[] {
  const { true_positive: found, false_negative: missed, false_positive: alarms, true_negative: clear } = model.confusion_matrix;
  const average = model.calibration_metrics;
  return [
    {
      id: "auc_roc", label: "AUC", result: model.auc_roc.toFixed(3),
      meaning: "How well it places people who had an event above those who did not. 0.5 is guessing, 1 is perfect.",
      target: { text: `${targets.auc_roc.toFixed(2)} or more`, met: !model.below_target.includes("auc_roc") },
    },
    {
      id: "calibration_gap", label: "Average risk",
      result: average ? `${percent(average.mean_predicted_risk, 1)} predicted, ${percent(average.observed_rate, 1)} happened` : "Not saved",
      meaning: "The average estimate against the share of the same people who had an event.",
      target: average
        ? { text: `Within ${targets.calibration_gap * 100} percentage points`, met: !model.below_target.includes("calibration_gap") }
        : undefined,
    },
    {
      id: "sensitivity", label: "Sensitivity at the 20% line", result: percent(model.sensitivity_recall),
      meaning: `${found} of the ${found + missed} people who had an event were flagged as high risk.`,
    },
    {
      id: "specificity", label: "Specificity at the 20% line", result: percent(model.specificity),
      meaning: `${clear} of the ${clear + alarms} people without an event were not flagged.`,
    },
  ];
}

/** What the Performance page adds to the main results. */
export function moreFacts({ accuracy, moderate_cutoff: moderate }: ModelResult): PerformanceFact[] {
  return [
    {
      id: "ten_percent", label: "At the 10% line",
      result: moderate ? `${percent(moderate.sensitivity_recall)} sensitivity, ${percent(moderate.specificity)} specificity` : "Not saved",
      meaning: "Moderate risk starts here. Flagging from 10% finds more events but raises more false alarms than flagging from 20%.",
    },
    {
      id: "accuracy", label: "Accuracy", result: percent(accuracy),
      meaning: "People on the right side of the 20% line. It can look good while events are missed, because most people never have an event.",
    },
  ];
}
