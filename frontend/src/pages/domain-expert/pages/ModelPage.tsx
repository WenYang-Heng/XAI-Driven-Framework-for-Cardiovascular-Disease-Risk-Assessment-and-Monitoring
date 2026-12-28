import { useEffect, useState } from 'react';
import type { ModelKey, ModelPerformance } from '../types';
import { comparisonModels, modelLabels } from '../constants';
import { studyOf, TEHRAN_MODEL, type Study } from '../studies';
import { modelApi } from '../api';
import { percent } from '../utils';
import { Card, CardHeader } from '../../../components/ui/Card';
import { PageHeader } from '../components/Layout';
import { ModelEvidence } from '../components/ModelEvidence';

export function ModelPage() {
  return (
    <>
      <PageHeader title="Model details" />
      <ModelEvidence />
      <div className="mt-6 space-y-6">
        <ModelComparison />
        <DataPreparation study={studyOf(TEHRAN_MODEL)} />
        <DataPreparation study={studyOf("logistic_regression")} />
      </div>
    </>
  );
}

/** Every model on people it never saw. */
function ModelComparison() {
  const [metrics, setMetrics] = useState<ModelPerformance[] | null>(null);
  const [modelInUse, setModelInUse] = useState<ModelKey | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    modelApi.allMetrics().then(setMetrics).catch(() => setFailed(true));
    modelApi.list().then((body) => setModelInUse(body.default_model)).catch(() => setModelInUse(null));
  }, []);

  const rows = metrics ? comparisonModels.map((name) => metrics.find((row) => row.model_name === name)).filter((row): row is ModelPerformance => Boolean(row)) : [];

  return (
    <Card className="p-6">
      <CardHeader
        title="Model comparison"
        subtitle="People kept out of training · cut-off 20%"
      />
      {failed ? <p className="mt-5 text-sm text-red-700">Could not load model metrics.</p> : null}
      {!metrics && !failed ? <p className="mt-5 text-sm text-slate-500">Loading metrics…</p> : null}
      {rows.length ? <ModelTable rows={rows} modelInUse={modelInUse} /> : null}
    </Card>
  );
}

export function ModelTable({ rows, modelInUse }: { rows: ModelPerformance[]; modelInUse: ModelKey | null }) {
  return (
    <>
      <div className="mt-5 overflow-x-auto rounded-[18px] border border-slate-200">
        <table className="w-full min-w-[900px] text-left text-sm">
          <thead className="bg-slate-50 text-xs uppercase text-slate-500">
            <tr>
              <th className="px-4 py-3 font-bold">Model</th>
              <th className="px-4 py-3 font-bold">Tested on</th>
              <th className="px-4 py-3 font-bold">Interpretable</th>
              <th className="px-4 py-3 font-bold">Test AUC</th>
              <th className="px-4 py-3 font-bold">CV AUC</th>
              <th className="px-4 py-3 font-bold">Brier ↓</th>
              <th className="px-4 py-3 font-bold">Sensitivity</th>
              <th className="px-4 py-3 font-bold">Specificity</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.map((row) => (
              <tr key={row.model_name} className={row.model_name === modelInUse ? "bg-cyan-50/50" : ""}>
                <td className="px-4 py-3 font-semibold text-slate-900">{modelLabels[row.model_name]}</td>
                <td className="max-w-xs px-4 py-3 text-xs leading-5 text-slate-600">{row.evaluated_on ?? "–"}</td>
                <td className="px-4 py-3 text-slate-600">{row.model_name === "logistic_regression" ? "Yes" : "No"}</td>
                <td className="px-4 py-3 text-slate-700">{row.auc_roc.toFixed(3)}</td>
                <td className="whitespace-nowrap px-4 py-3 text-slate-700">
                  {row.cross_validation ? `${row.cross_validation.auc_roc_mean.toFixed(3)} ± ${row.cross_validation.auc_roc_std.toFixed(3)}` : "–"}
                </td>
                <td className="px-4 py-3 text-slate-700">{row.brier_score?.toFixed(3) ?? "–"}</td>
                <td className="px-4 py-3 text-slate-700">{percent(row.sensitivity_recall)}</td>
                <td className="px-4 py-3 text-slate-700">{percent(row.specificity)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-4 text-sm leading-6 text-slate-600">
        The Tehran model and the other four were tested on different people and count different events, so they cannot be ranked against each other
        from this table.
      </p>
    </>
  );
}

export function DataPreparation({ study }: { study: Study }) {
  return (
    <Card className="p-6">
      <CardHeader title={`How the data was prepared: ${study.name}`} />
      <dl className="mt-5 grid gap-3 md:grid-cols-2">
        {study.preparation.map(([term, description]) => (
          <div key={term} className="rounded-2xl bg-slate-50 p-4">
            <dt className="text-xs font-bold uppercase text-slate-500">{term}</dt>
            <dd className="mt-1 text-sm leading-6 text-slate-700">{description}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}
