import { Badge } from "../../../components/ui/Badge";
import { Card, CardHeader } from "../../../components/ui/Card";
import { Notice } from "../../../components/ui/Notice";
import { modelLabels } from "../../domain-expert/constants";
import { percent } from "../../domain-expert/utils";
import { performanceFacts } from "../performanceFacts";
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
  const isDefault = (model: ModelResult) => model.model_name === data.default_model;
  const defaultModel = data.models.find(isDefault);
  const models = [...data.models].sort((a, b) => Number(isDefault(b)) - Number(isDefault(a)));
  return (
    <div className="space-y-6">
      {data.source === "saved" ? (
        <Notice tone="warning">The model service is not responding. These are the last saved results, from {formatDateTime(data.measured_at)}.</Notice>
      ) : null}
      {summary ? <SummaryNotice summary={summary} /> : null}
      {defaultModel ? <DefaultModel data={data} model={defaultModel} /> : null}

      <Card className="p-6">
        <CardHeader
          title="All models"
          subtitle="Measured on people kept out of training. The Tehran model was tested on a different study, so it cannot be ranked against the others."
        />
        <Table label="Results of all models" head={["Model", "AUC", "Average risk: predicted / happened", "Sensitivity at 10% / 20%", "Specificity at 10% / 20%", "Accuracy"]}>
          {models.map((model) => <ModelRow key={model.model_name} model={model} isDefault={isDefault(model)} />)}
        </Table>
        <div className="mt-4 max-w-[80ch] space-y-2 text-sm leading-6 text-slate-600">
          <p>
            Flagging from 10% finds more events but raises more false alarms than flagging from 20%. Accuracy can look good while
            events are missed, because most people never have an event.
          </p>
          {data.reference ? (
            <p>For comparison, the published {data.reference.name} score reaches an AUC of {data.reference.test_auc.toFixed(3)} on the patients the four Framingham models were tested on.</p>
          ) : null}
        </div>
      </Card>

      {data.history.length ? (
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
      ) : null}
    </div>
  );
}

/** The model clinicians actually use, one measure per line with what it means. */
function DefaultModel({ data, model }: { data: PerformanceData; model: ModelResult }) {
  return (
    <Card className="p-6">
      <CardHeader
        title={`${modelLabels[model.model_name]}, the clinicians' default`}
        subtitle={model.evaluated_on ? `Tested on ${model.evaluated_on}.` : undefined}
      />
      <ul className="mt-5 divide-y divide-slate-100 border-y border-slate-200 text-sm">
        {performanceFacts(data, model).map((fact) => (
          <li key={fact.id} className="grid gap-x-6 gap-y-2 py-4 sm:grid-cols-[minmax(0,1fr)_minmax(0,24rem)] sm:items-center">
            <div>
              <p className="font-semibold text-slate-950">{fact.label}</p>
              <p className="mt-0.5 max-w-[56ch] leading-6 text-slate-600">{fact.meaning}</p>
            </div>
            <div>
              <p className="text-lg font-semibold text-slate-950">{fact.result}</p>
              <p className="mt-0.5 text-slate-600">
                {fact.target ? <>Target: {fact.target.text} <TargetBadge missed={!fact.target.met} /></> : "No target set"}
              </p>
            </div>
          </li>
        ))}
      </ul>
      <p className="mt-4 max-w-[80ch] text-sm leading-6 text-slate-600">
        The two targets are NFR-02 in the project report. They replaced the first ones (AUC 0.85, sensitivity 80%, specificity 75%),
        which were set for an earlier dataset of patients who already had symptoms.
      </p>
    </Card>
  );
}

function ModelRow({ model, isDefault }: { model: ModelResult; isDefault: boolean }) {
  const calibration = model.calibration_metrics;
  return (
    <tr>
      <th scope="row" className="px-4 py-3 font-semibold text-slate-950">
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
    </tr>
  );
}

function TargetBadge({ missed }: { missed: boolean }) {
  return <Badge tone={missed ? "amber" : "green"} className="ml-1 whitespace-nowrap">{missed ? "Missed" : "Met"}</Badge>;
}
