import { ChevronDown } from "lucide-react";
import { Badge } from "../../../components/ui/Badge";
import { Card, CardHeader } from "../../../components/ui/Card";
import { Notice } from "../../../components/ui/Notice";
import { modelLabels } from "../../domain-expert/constants";
import { TEHRAN_MODEL } from "../../domain-expert/studies";
import { percent } from "../../domain-expert/utils";
import { moreFacts, performanceFacts } from "../performanceFacts";
import { list, performanceSummary } from "../summaries";
import type { ModelResult, Performance as PerformanceData } from "../types";
import { useAdminData } from "../useAdminData";
import { Loadable, SummaryNotice, Table, formatDateTime } from "./parts";

export function Performance() {
  const { data, error, reload } = useAdminData<PerformanceData>("performance");
  return <Loadable data={data} error={error} onRetry={reload}>{(performance) => <PerformanceContent data={performance} />}</Loadable>;
}

export function PerformanceContent({ data, inReport = false }: {
  data: PerformanceData;
  /** The report covers the default model only. */
  inReport?: boolean;
}) {
  const summary = performanceSummary(data);
  const defaultModel = data.models.find((model) => model.model_name === data.default_model);
  const others = data.models.filter((model) => model !== defaultModel);
  const history = data.history.filter((row) => row.model_name === data.default_model);
  return (
    <div className="space-y-6">
      {data.source === "saved" ? (
        <Notice tone="warning">The model service is not responding. These are the last saved results, from {formatDateTime(data.measured_at)}.</Notice>
      ) : null}
      {summary ? <SummaryNotice summary={summary} /> : null}
      {defaultModel ? <DefaultModel data={data} model={defaultModel} /> : (
        <Notice tone="warning">There are no results for the {modelLabels[data.default_model]}, the clinicians&apos; default.</Notice>
      )}

      {history.length ? (
        <Card className="p-6">
          <CardHeader title="Changes over time" subtitle="Results only change when the model is retrained, so only changes are listed." />
          <Table label="Changes over time" head={["Recorded", "AUC", "Sensitivity at 20%", "Specificity at 20%", "Accuracy"]}>
            {history.map((row) => (
              <tr key={row.created_at}>
                <td className="px-4 py-3">{formatDateTime(row.created_at)}</td>
                <td className="px-4 py-3">{row.auc_roc.toFixed(3)}</td>
                <td className="px-4 py-3">{percent(row.sensitivity_recall)}</td>
                <td className="px-4 py-3">{percent(row.specificity)}</td>
                <td className="px-4 py-3">{percent(row.accuracy)}</td>
              </tr>
            ))}
          </Table>
        </Card>
      ) : null}

      {others.length && !inReport ? <OtherModels data={data} models={others} /> : null}
    </div>
  );
}

/** Closed until asked for: clinicians no longer use these, but older assessments were scored by them. */
function OtherModels({ data, models }: { data: PerformanceData; models: ModelResult[] }) {
  return (
    <Card>
      <details className="group">
        <summary className="flex cursor-pointer list-none items-center justify-between gap-4 rounded-[inherit] p-6 hover:bg-slate-50 [&::-webkit-details-marker]:hidden">
          <span>
            {/* After going back to an older default, the Tehran model is in this list too. */}
            <span className="block text-lg font-bold text-slate-950">{data.default_model === TEHRAN_MODEL ? "Earlier models" : "Other models"}</span>
            <span className="mt-1 block text-sm text-slate-600">{list(models.map((model) => modelLabels[model.model_name]))}</span>
          </span>
          <ChevronDown aria-hidden="true" className="h-5 w-5 shrink-0 text-slate-500 motion-safe:transition group-open:rotate-180" />
        </summary>
        <div className="px-6 pb-6">
          <p className="max-w-[80ch] text-sm leading-6 text-slate-600">
            Clinicians do not see these models on new assessments. Assessments they scored earlier still open with their results. Models from
            different studies were tested on different people, so they cannot be ranked against each other.
          </p>
          <Table label="Results of the other models" head={["Model", "AUC", "Average risk: predicted / happened", "Sensitivity at 10% / 20%", "Specificity at 10% / 20%", "Accuracy"]}>
            {models.map((model) => <ModelRow key={model.model_name} model={model} />)}
          </Table>
          {data.reference ? (
            <p className="mt-4 max-w-[80ch] text-sm leading-6 text-slate-600">
              For comparison, the published {data.reference.name} score reaches an AUC of {data.reference.test_auc.toFixed(3)} on the patients the
              four Framingham models were tested on.
            </p>
          ) : null}
        </div>
      </details>
    </Card>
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
        {[...performanceFacts(data, model), ...moreFacts(model)].map((fact) => (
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

function ModelRow({ model }: { model: ModelResult }) {
  const calibration = model.calibration_metrics;
  return (
    <tr>
      <th scope="row" className="px-4 py-3 font-semibold text-slate-950">{modelLabels[model.model_name]}</th>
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
