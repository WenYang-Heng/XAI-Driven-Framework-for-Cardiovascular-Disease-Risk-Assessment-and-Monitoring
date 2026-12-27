import { Badge } from "../../../components/ui/Badge";
import { Card, CardHeader } from "../../../components/ui/Card";
import { Notice } from "../../../components/ui/Notice";
import { modelLabels } from "../../domain-expert/constants";
import { percent } from "../../domain-expert/utils";
import { performanceSummary } from "../summaries";
import type { ModelResult, Performance as PerformanceData } from "../types";
import { useAdminData } from "../useAdminData";
import { Loadable, SummaryNotice, Table, formatDateTime } from "./parts";


export function Performance() {
  const { data, error, reload } = useAdminData<PerformanceData>("performance");
  return <Loadable data={data} error={error} onRetry={reload}>{(performance) => <PerformanceContent data={performance} />}</Loadable>;
}

export function PerformanceContent({ data }: { data: PerformanceData }) {
  const summary = performanceSummary(data);
  const models = [...data.models].sort((a, b) => Number(b.model_name === data.default_model) - Number(a.model_name === data.default_model));
  return (
    <div className="space-y-6">
      {data.source === "saved" ? (
        <Notice tone="warning">The model service is not responding. These are the last saved results, from {formatDateTime(data.measured_at)}.</Notice>
      ) : null}
      {summary ? <SummaryNotice summary={summary} /> : null}

      <Card className="p-6">
        <CardHeader
          title="All models against the targets"
          subtitle="Measured on people kept out of training. The Tehran model was tested on a different study, so it cannot be ranked against the others."
        />
        <Table
          label="Model results"
          head={["Model", `AUC (target ${data.targets.auc_roc.toFixed(2)})`, "Average risk: predicted / happened", "Sensitivity at 10% / 20%", "Specificity at 10% / 20%", "Accuracy", "Events found at 20%"]}
        >
          {models.map((model) => <ModelRow key={model.model_name} model={model} isDefault={model.model_name === data.default_model} />)}
        </Table>
        <div className="mt-4 space-y-2 text-sm leading-6 text-slate-600">
          <p>
            The two targets are NFR-02 in the project report: an AUC of at least {data.targets.auc_roc.toFixed(2)}, and an average
            predicted risk within {data.targets.calibration_gap * 100} percentage points of what happened. They replaced the first
            targets (AUC 0.85, sensitivity 80%, specificity 75%), which were set for an earlier dataset of patients who already had symptoms.
          </p>
          <p>
            Sensitivity is the share of people with an event who were flagged. Specificity is the share without one who were not.
            They have no pass mark: flagging from 10% finds more events but raises more false alarms than flagging from 20%.
          </p>
          {data.reference ? (
            <p>For comparison, the published {data.reference.name} score reaches an AUC of {data.reference.test_auc.toFixed(3)} on the patients the four Framingham models were tested on.</p>
          ) : null}
          <p>Accuracy can look good while events are missed, because most people never have an event. Read it together with sensitivity.</p>
        </div>
      </Card>

      <Card className="p-6">
        <CardHeader title="Changes over time" subtitle="Results only change when a model is retrained, so only changes are listed." />
        <Table label="Changes over time" head={["Recorded", "Model", "AUC", "Sensitivity at 20%", "Specificity at 20%", "Accuracy"]}>
          {data.history.map((row) => (
            <tr key={`${row.model_name}-${row.created_at}`}>
              <td className="px-4 py-3">{formatDateTime(row.created_at)}</td>
              <td className="px-4 py-3 font-semibold text-slate-900">{modelLabels[row.model_name] ?? row.model_name}</td>
              <td className="px-4 py-3">{row.auc_roc.toFixed(3)}</td>
              <td className="px-4 py-3">{percent(row.sensitivity_recall)}</td>
              <td className="px-4 py-3">{percent(row.specificity)}</td>
              <td className="px-4 py-3">{percent(row.accuracy)}</td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}

function ModelRow({ model, isDefault }: { model: ModelResult; isDefault: boolean }) {
  const { true_positive: found, false_negative: missed } = model.confusion_matrix;
  const calibration = model.calibration_metrics;
  return (
    <tr className={isDefault ? "bg-cyan-50/50" : ""}>
      <th scope="row" className="px-4 py-3 font-semibold text-slate-900">
        {modelLabels[model.model_name]} {isDefault ? <Badge tone="cyan" className="ml-1">Default</Badge> : null}
      </th>
      <td className="px-4 py-3">{model.auc_roc.toFixed(3)} <TargetBadge missed={model.below_target.includes("auc_roc")} /></td>
      <td className="px-4 py-3">
        {calibration
          ? <>{percent(calibration.mean_predicted_risk, 1)} / {percent(calibration.observed_rate, 1)} <TargetBadge missed={model.below_target.includes("calibration_gap")} /></>
          : "Not saved"}
      </td>
      <td className="px-4 py-3">{percent(model.moderate_cutoff?.sensitivity_recall ?? null)} / {percent(model.sensitivity_recall)}</td>
      <td className="px-4 py-3">{percent(model.moderate_cutoff?.specificity ?? null)} / {percent(model.specificity)}</td>
      <td className="px-4 py-3">{percent(model.accuracy)}</td>
      <td className="px-4 py-3">{found} of {found + missed}</td>
    </tr>
  );
}

function TargetBadge({ missed }: { missed: boolean }) {
  return <Badge tone={missed ? "amber" : "green"} className="ml-1 whitespace-nowrap">{missed ? "Missed" : "Met"}</Badge>;
}
