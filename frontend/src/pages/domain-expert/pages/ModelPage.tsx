import { useEffect, useState } from 'react';
import type { ModelPerformance } from '../types';
import { comparisonModels, modelLabels } from '../constants';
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
        <DataPreparation />
      </div>
    </>
  );
}

/** All five models on the same held-out test patients. */
function ModelComparison() {
  const [metrics, setMetrics] = useState<ModelPerformance[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    modelApi.allMetrics().then(setMetrics).catch(() => setFailed(true));
  }, []);

  const rows = metrics ? comparisonModels.map((name) => metrics.find((row) => row.model_name === name)).filter((row): row is ModelPerformance => Boolean(row)) : [];
  const bestAuc = rows.length ? Math.max(...rows.map((row) => row.auc_roc)) : null;

  return (
    <Card className="p-6">
      <CardHeader
        title="Model comparison"
        subtitle="746 test patients · cut-off 20%"
      />
      {failed ? <p className="mt-5 text-sm text-red-700">Could not load model metrics.</p> : null}
      {!metrics && !failed ? <p className="mt-5 text-sm text-slate-500">Loading metrics…</p> : null}
      {rows.length ? (
        <div className="mt-5 overflow-x-auto rounded-[18px] border border-slate-200">
          <table className="w-full min-w-[760px] text-left text-sm">
            <thead className="bg-slate-50 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3 font-bold">Model</th>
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
                <tr key={row.model_name} className={row.model_name === "logistic_regression" ? "bg-cyan-50/50" : ""}>
                  <td className="px-4 py-3 font-semibold text-slate-900">{modelLabels[row.model_name]}</td>
                  <td className="px-4 py-3 text-slate-600">{row.model_name === "fasterrisk" ? "Yes" : row.model_name === "logistic_regression" ? "Partly" : "No"}</td>
                  <td className={`px-4 py-3 ${row.auc_roc === bestAuc ? "font-bold text-slate-950" : "text-slate-700"}`}>{row.auc_roc.toFixed(3)}</td>
                  <td className="px-4 py-3 text-slate-700">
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
      ) : null}
    </Card>
  );
}

function DataPreparation() {
  const steps = [
    ["Source", "Framingham Heart Study teaching dataset: 4,240 adults, 15 inputs. Outcome = first heart attack, coronary death or stroke within 10 years, rebuilt from the NHLBI teaching dataset's event dates."],
    ["Inputs", "14 of the 15 inputs. Education is excluded because it is not a clinical risk factor."],
    ["Missing values", "489 records with any missing value and 21 with a previous stroke are removed, leaving 3,730 records (9.0% had the outcome)."],
    ["Split", "80% training (2,984) / 20% held-out test (746), stratified on the outcome. Cross-validation uses the training part only."],
    ["Score card", "FasterRisk picks 6 of 28 readable yes/no rules and gives each whole-number points (−5 to +5)."],
  ];
  return (
    <Card className="p-6">
      <CardHeader title="How the data was prepared" />
      <dl className="mt-5 grid gap-3 md:grid-cols-2">
        {steps.map(([term, description]) => (
          <div key={term} className="rounded-2xl bg-slate-50 p-4">
            <dt className="text-xs font-bold uppercase text-slate-500">{term}</dt>
            <dd className="mt-1 text-sm leading-6 text-slate-700">{description}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}
