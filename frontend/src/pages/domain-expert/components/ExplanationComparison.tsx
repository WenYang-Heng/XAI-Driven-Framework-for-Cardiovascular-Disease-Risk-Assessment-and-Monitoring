import { useEffect, useState } from 'react';
import { AlertTriangle, Info, Loader2, Scale } from 'lucide-react';
import type { AssessmentDetail, FeatureContribution, FeatureKey, ModelKey, PredictionResult } from '../types';
import { comparisonModels, featureMeta, modelLabels } from '../constants';
import { ApiError, clinicianApi } from '../api';
import { percent, riskLabel } from '../utils';
import { Badge } from '../../../components/ui/Badge';
import { Card, CardHeader } from '../../../components/ui/Card';

const TOP_N = 5;
const NEGLIGIBLE = 0.005; // below half a percentage point, a direction is noise

type Loaded = { status: "ready"; prediction: PredictionResult } | { status: "loading" } | { status: "error"; error: ApiError };

/**
 * Side-by-side SHAP and LIME for every model on one patient. The assessment's own model needs no request;
 * other models are scored on demand from the saved inputs and cached while the page is open.
 */
export function ExplanationComparison({
  clinicianId,
  assessment,
  patientValues,
}: {
  clinicianId: string;
  assessment: AssessmentDetail;
  patientValues: Record<string, string>;
}) {
  const own: PredictionResult | null = assessment.xai
    ? {
        model_name: assessment.model_name,
        risk_score: assessment.risk_score,
        predicted_class: assessment.predicted_class,
        risk_level: assessment.risk_level,
        explanation: assessment.explanation ?? [],
        model_version: assessment.model_version ?? "",
        xai: assessment.xai,
      }
    : null;
  const [selected, setSelected] = useState<ModelKey>(assessment.model_name);
  const [loaded, setLoaded] = useState<Partial<Record<ModelKey, Loaded>>>(own ? { [assessment.model_name]: { status: "ready", prediction: own } } : {});

  useEffect(() => {
    if (loaded[selected]) {
      return;
    }
    setLoaded((current) => ({ ...current, [selected]: { status: "loading" } }));
    clinicianApi
      .explain(clinicianId, assessment.result_id, selected)
      .then((prediction) => setLoaded((current) => ({ ...current, [selected]: { status: "ready", prediction } })))
      .catch((error: ApiError) => setLoaded((current) => ({ ...current, [selected]: { status: "error", error } })));
  }, [clinicianId, assessment.result_id, selected, loaded]);

  const state = loaded[selected];

  return (
    <Card className="p-6 print:hidden">
      <CardHeader
        title="Explanation comparison"
        action={<Scale className="h-5 w-5 text-slate-400" />}
      />
      <div className="mt-5 flex flex-wrap gap-2">
        {comparisonModels.map((model) => {
          const item = loaded[model];
          return (
            <button
              key={model}
              type="button"
              onClick={() => setSelected(model)}
              className={`flex min-h-10 items-center gap-2 rounded-2xl px-4 text-sm font-semibold transition ${
                selected === model ? "bg-slate-950 text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"
              }`}
            >
              {modelLabels[model]}
              {model === assessment.model_name ? <span className="text-xs opacity-70">(used)</span> : null}
              {item?.status === "ready" ? <span className="text-xs opacity-70">{resultLabel(item.prediction)}</span> : null}
            </button>
          );
        })}
      </div>

      <div className="mt-6">
        {!state || state.status === "loading" ? (
          <p className="flex items-center gap-2 rounded-2xl bg-slate-50 p-4 text-sm text-slate-600">
            <Loader2 className="h-4 w-4 animate-spin" />
            Loading {modelLabels[selected]}…
          </p>
        ) : state.status === "error" ? (
          <p className="rounded-2xl bg-red-50 p-4 text-sm text-red-700">{state.error.message}</p>
        ) : (
          <ComparisonView prediction={state.prediction} patientValues={patientValues} />
        )}
      </div>
    </Card>
  );
}

function ComparisonView({ prediction, patientValues }: { prediction: PredictionResult; patientValues: Record<string, string> }) {
  const shap = byFeature(prediction.xai.shap.contributions);
  const lime = byFeature(prediction.xai.lime.contributions);
  const features = (Object.keys(featureMeta) as FeatureKey[]).sort((a, b) => Math.abs(shap[b] ?? 0) - Math.abs(shap[a] ?? 0));
  const shapTop = topFeatures(shap);
  const limeTop = topFeatures(lime);
  const overlap = shapTop.filter((feature) => limeTop.includes(feature)).length;
  const rankCorrelation = spearman(features.map((f) => Math.abs(shap[f] ?? 0)), features.map((f) => Math.abs(lime[f] ?? 0)));
  const level = overlap >= 4 && rankCorrelation >= 0.6 ? "High" : overlap >= 3 ? "Moderate" : "Low";
  const maxShap = Math.max(...features.map((f) => Math.abs(shap[f] ?? 0)), 1e-9);
  const maxLime = Math.max(...features.map((f) => Math.abs(lime[f] ?? 0)), 1e-9);

  const card = prediction.xai.score_card ?? null;
  const cardPoints: Partial<Record<FeatureKey, number>> = {};
  card?.lines.forEach((line) => {
    const key = line.feature as FeatureKey;
    cardPoints[key] = (cardPoints[key] ?? 0) + (line.applies ? line.points : 0);
  });
  const onCard = new Set(card?.lines.map((line) => line.feature) ?? []);
  // With the score card the true reasoning is known: weight on an input the card never uses is explanation error.
  const offCard = (top: FeatureKey[]) => (card ? top.filter((feature) => !onCard.has(feature)) : []);
  const unfaithful = [
    { method: "SHAP", features: offCard(shapTop) },
    { method: "LIME", features: offCard(limeTop) },
  ].filter((item) => item.features.length);

  return (
    <div className="space-y-5">
      <div className="grid gap-3 md:grid-cols-4">
        {card ? (
          <Summary label="Points score" value={`${card.total_points} pts · ${riskLabel(prediction.risk_level)}`} />
        ) : (
          <Summary label={`High risk · estimated risk ${percent(prediction.risk_score)}`} value={prediction.risk_level === "high" ? "Yes" : "No"} tone={prediction.risk_level === "high" ? "red" : "green"} />
        )}
        <Summary label={`Top-${TOP_N} factors shared`} value={`${overlap} of ${TOP_N}`} />
        <Summary label="Rank agreement" value={rankCorrelation.toFixed(2)} hint="Spearman correlation of importance" />
        <Summary label="SHAP–LIME agreement" value={level} tone={level === "High" ? "green" : level === "Moderate" ? "amber" : "red"} />
      </div>

      {card ? (
        <p className="flex items-center gap-2 rounded-2xl bg-cyan-50 px-4 py-3 text-sm text-cyan-900">
          <Info className="h-4 w-4 shrink-0" />
          Card points are the true explanation.
        </p>
      ) : null}
      {unfaithful.length ? (
        <div className="flex items-start gap-2 rounded-2xl bg-amber-50 p-4 text-sm leading-6 text-amber-900">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            {unfaithful.map((item) => (
              <p key={item.method}>
                <strong>{item.method}</strong>: {item.features.map((feature) => featureMeta[feature].label).join(", ")} in top {TOP_N}, not on the card.
              </p>
            ))}
          </div>
        </div>
      ) : null}

      <div className="overflow-x-auto rounded-[18px] border border-slate-200">
        <table className="w-full min-w-[820px] text-left text-sm">
          <thead className="bg-slate-50 text-xs uppercase text-slate-500">
            <tr>
              <th className="px-4 py-3 font-bold">Input</th>
              <th className="px-4 py-3 font-bold">SHAP <span className="normal-case">(pts of risk)</span></th>
              <th className="px-4 py-3 font-bold">LIME <span className="normal-case">(local weight)</span></th>
              {card ? <th className="px-4 py-3 font-bold">Card points</th> : null}
              <th className="px-4 py-3 font-bold">Agree?</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {features.map((feature) => {
              const s = shap[feature] ?? 0;
              const l = lime[feature] ?? 0;
              const inTop = shapTop.includes(feature) || limeTop.includes(feature);
              const comparable = Math.abs(s) >= NEGLIGIBLE && Math.abs(l) >= NEGLIGIBLE;
              const agree = Math.sign(s) === Math.sign(l);
              return (
                <tr key={feature} className={inTop ? "" : "text-slate-400"}>
                  <td className="px-4 py-3">
                    <p className={`font-semibold ${inTop ? "text-slate-900" : ""}`}>{featureMeta[feature].label}</p>
                    <p className="text-xs text-slate-500">{patientValues[feature] ?? "–"}</p>
                  </td>
                  <td className="px-4 py-3"><DivergingBar value={s} max={maxShap} label={(s * 100).toFixed(1)} highlight={shapTop.includes(feature)} /></td>
                  <td className="px-4 py-3"><DivergingBar value={l} max={maxLime} label={(l * 100).toFixed(1)} highlight={limeTop.includes(feature)} /></td>
                  {card ? (
                    <td className="px-4 py-3 font-bold">
                      {onCard.has(feature) ? (
                        <span className={cardPoints[feature] ? "text-orange-700" : "text-slate-400"}>{cardPoints[feature] ? `+${cardPoints[feature]}` : "0"}</span>
                      ) : (
                        <span className="text-xs font-normal text-slate-400">not on card</span>
                      )}
                    </td>
                  ) : null}
                  <td className="px-4 py-3">
                    {inTop && comparable ? (
                      <Badge tone={agree ? "green" : "red"}>{agree ? "Same direction" : "Conflict"}</Badge>
                    ) : inTop ? (
                      <span className="text-xs text-slate-500">{Math.abs(s) < NEGLIGIBLE && Math.abs(l) < NEGLIGIBLE ? "Both ~0" : "One ~0"}</span>
                    ) : (
                      <span className="text-xs">–</span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-slate-500">→ raises risk · ← lowers risk · SHAP baseline {percent(prediction.xai.shap.base_value)}</p>
    </div>
  );
}

/** Score card: its points. ML classifiers: high-risk yes/no with the model probability. */
function resultLabel(prediction: PredictionResult) {
  const points = prediction.xai.score_card?.total_points;
  if (points !== undefined && points !== null) {
    return `${points} pts`;
  }
  return `${prediction.risk_level === "high" ? "Yes" : "No"} · ${percent(prediction.risk_score)}`;
}

function Summary({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: "green" | "amber" | "red" }) {
  const color = tone === "green" ? "text-emerald-700" : tone === "amber" ? "text-amber-700" : tone === "red" ? "text-red-700" : "text-slate-950";
  return (
    <div className="rounded-2xl bg-slate-50 p-4" title={hint}>
      <p className="text-xs font-bold uppercase text-slate-500">{label}</p>
      <p className={`mt-1 text-xl font-bold ${color}`}>{value}</p>
    </div>
  );
}

function DivergingBar({ value, max, label, highlight }: { value: number; max: number; label: string; highlight: boolean }) {
  const width = Math.min(50, (Math.abs(value) / max) * 50);
  const color = value >= 0 ? (highlight ? "bg-orange-500" : "bg-orange-200") : highlight ? "bg-emerald-500" : "bg-emerald-200";
  return (
    <div className="flex items-center gap-3">
      <div className="relative h-3 w-40 rounded-full bg-slate-100">
        <div className="absolute inset-y-0 left-1/2 w-px bg-slate-300" />
        <div className={`absolute inset-y-0 rounded-full ${color}`} style={value >= 0 ? { left: "50%", width: `${width}%` } : { right: "50%", width: `${width}%` }} />
      </div>
      <span className={`w-12 text-right text-xs tabular-nums ${highlight ? "font-bold text-slate-900" : ""}`}>{value > 0 ? "+" : ""}{label}</span>
    </div>
  );
}

function byFeature(contributions: FeatureContribution[]) {
  return Object.fromEntries(contributions.map((item) => [item.feature, item.value])) as Partial<Record<FeatureKey, number>>;
}

function topFeatures(values: Partial<Record<FeatureKey, number>>) {
  return (Object.keys(values) as FeatureKey[]).sort((a, b) => Math.abs(values[b] ?? 0) - Math.abs(values[a] ?? 0)).slice(0, TOP_N);
}

/** Spearman rank correlation (ties get their average rank). */
function spearman(a: number[], b: number[]) {
  const rank = (values: number[]) => {
    const order = values.map((value, index) => ({ value, index })).sort((x, y) => x.value - y.value);
    const ranks = new Array(values.length);
    for (let i = 0; i < order.length; ) {
      let j = i;
      while (j + 1 < order.length && order[j + 1].value === order[i].value) j++;
      for (let k = i; k <= j; k++) ranks[order[k].index] = (i + j) / 2;
      i = j + 1;
    }
    return ranks as number[];
  };
  const ra = rank(a);
  const rb = rank(b);
  const mean = (values: number[]) => values.reduce((sum, v) => sum + v, 0) / values.length;
  const ma = mean(ra);
  const mb = mean(rb);
  const cov = ra.reduce((sum, v, i) => sum + (v - ma) * (rb[i] - mb), 0);
  const va = Math.sqrt(ra.reduce((sum, v) => sum + (v - ma) ** 2, 0));
  const vb = Math.sqrt(rb.reduce((sum, v) => sum + (v - mb) ** 2, 0));
  return va && vb ? cov / (va * vb) : 0;
}
