import { Badge } from "../../../components/ui/Badge";
import { Card, CardHeader } from "../../../components/ui/Card";
import { Notice } from "../../../components/ui/Notice";
import { modelLabels } from "../../domain-expert/constants";
import { percent } from "../../domain-expert/utils";
import { metricLabels, performanceSummary } from "../summaries";
import type { ModelResult, Performance as PerformanceData, TargetMetric } from "../types";
import { useAdminData } from "../useAdminData";
import { Loadable, SummaryNotice, Table, formatDateTime } from "./parts";

const TARGETS: TargetMetric[] = ["auc_roc", "sensitivity_recall", "specificity"];
const show = (key: TargetMetric, value: number) => (key === "auc_roc" ? value.toFixed(3) : percent(value));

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
          subtitle="Measured on the same patients, who were kept out of training. A patient is flagged when their estimated risk is 20% or more."
        />
        <Table label="Model results" head={["Model", ...TARGETS.map((key) => `${metricLabels[key]} (target ${show(key, data.targets[key])})`), "Accuracy", "Events found"]}>
          {models.map((model) => <ModelRow key={model.model_name} model={model} isDefault={model.model_name === data.default_model} />)}
        </Table>
        <div className="mt-4 space-y-2 text-sm leading-6 text-slate-600">
          <p>
            The targets come from NFR-02 in the project report. They were set with the earlier heart disease dataset, where
            patients already had symptoms. Predicting a first event 10 years ahead is harder, so review whether they still fit.
          </p>
          {data.reference ? (
            <p>For comparison, the published {data.reference.name} score reaches an AUC of {data.reference.test_auc.toFixed(3)} on the same patients.</p>
          ) : null}
          <p>Accuracy can look good while events are missed, because most people never have an event. Read it together with sensitivity.</p>
        </div>
      </Card>

      <Card className="p-6">
        <CardHeader title="Changes over time" subtitle="Results only change when a model is retrained, so only changes are listed." />
        <Table label="Changes over time" head={["Recorded", "Model", ...TARGETS.map((key) => metricLabels[key]), "Accuracy"]}>
          {data.history.map((row) => (
            <tr key={`${row.model_name}-${row.created_at}`}>
              <td className="px-4 py-3">{formatDateTime(row.created_at)}</td>
              <td className="px-4 py-3 font-semibold text-slate-900">{modelLabels[row.model_name] ?? row.model_name}</td>
              {TARGETS.map((key) => <td key={key} className="px-4 py-3">{show(key, row[key])}</td>)}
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
  return (
    <tr className={isDefault ? "bg-cyan-50/50" : ""}>
      <th scope="row" className="px-4 py-3 font-semibold text-slate-900">
        {modelLabels[model.model_name]} {isDefault ? <Badge tone="cyan" className="ml-1">Default</Badge> : null}
      </th>
      {TARGETS.map((key) => {
        const below = model.below_target.includes(key);
        return (
          <td key={key} className="px-4 py-3">
            {show(key, model[key])} <Badge tone={below ? "amber" : "green"} className="ml-1">{below ? "Below" : "Met"}</Badge>
          </td>
        );
      })}
      <td className="px-4 py-3">{percent(model.accuracy)}</td>
      <td className="px-4 py-3">{found} of {found + missed}</td>
    </tr>
  );
}
