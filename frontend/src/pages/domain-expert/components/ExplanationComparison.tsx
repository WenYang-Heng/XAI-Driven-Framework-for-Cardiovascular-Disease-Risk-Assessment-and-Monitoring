import type { AssessmentDetail, FeatureContribution, XaiExplanation } from '../types';
import { featureLabels } from '../constants';
import { studyOf, type ModelInput } from '../studies';
import { riskPercent } from '../utils';
import { compareDirection, deriveAgreement } from '../explanations';
import { Badge } from '../../../components/ui/Badge';

const TOP_N = 5;
const signedNumber = new Intl.NumberFormat('en-US', { signDisplay: 'exceptZero', maximumSignificantDigits: 3 });

/**
 * SHAP and LIME side by side, for the model that made the assessment.
 * Sits in the closed technical details: it compares methods, and the main result already explains the estimate.
 */
export function ExplanationComparison({
  assessment,
  patientValues,
}: {
  /** Its explanation has been checked with explanationMatches. */
  assessment: AssessmentDetail & { xai: XaiExplanation };
  patientValues: Record<string, string>;
}) {
  const { xai, risk_score: risk, risk_level: riskLevel } = assessment;
  const shap = byFeature(xai.shap.contributions);
  const lime = byFeature(xai.lime.contributions);
  const features = [...studyOf(assessment.model_name).inputs].sort((a, b) => Math.abs(shap[b] ?? 0) - Math.abs(shap[a] ?? 0));
  const shapTop = topFeatures(shap);
  const limeTop = topFeatures(lime);
  const overlap = shapTop.filter((feature) => limeTop.includes(feature)).length;
  const rankCorrelation = spearman(features.map((f) => Math.abs(shap[f] ?? 0)), features.map((f) => Math.abs(lime[f] ?? 0)));
  const { level, matchCount, comparable } = deriveAgreement(xai);
  const compared = Math.min(shapTop.length, limeTop.length);
  const maxShap = Math.max(...features.map((f) => Math.abs(shap[f] ?? 0)), 1e-9);
  const maxLime = Math.max(...features.map((f) => Math.abs(lime[f] ?? 0)), 1e-9);

  return (
    <div className="space-y-5">
      <p className="max-w-[80ch] text-sm leading-6 text-slate-600">
        Compares two explanation methods input by input. You do not need it to read the result above.
      </p>
      <div className="grid gap-3 md:grid-cols-4">
        <Summary label="Estimated 10-year risk" value={riskPercent(risk)} tone={riskLevel === "high" ? "red" : riskLevel === "moderate" ? "amber" : "green"} />
        <Summary label={`Top-${TOP_N} factors shared`} value={compared ? `${overlap} of ${compared}` : "–"} />
        <Summary label="Rank agreement" value={rankCorrelation?.toFixed(2) ?? "–"} hint="Spearman correlation of absolute contributions" />
        <Summary label="Same direction" value={comparable ? `${matchCount} of ${comparable}` : "–"} tone={level === "High" ? "green" : level === "Moderate" ? "amber" : level === "Low" ? "red" : undefined} />
      </div>
      <p className="text-sm leading-6 text-slate-600">
        SHAP starts at {riskPercent(xai.shap.base_value)}, the average estimate for a reference group, and shows how many percentage points
        each input adds or takes off.
      </p>
      <p className="rounded-2xl bg-slate-50 p-4 text-sm leading-6 text-slate-600">
        <strong className="text-slate-900">Why they can differ:</strong> LIME asks a different question: how would the estimate respond if an input
        were not this patient&apos;s value? So it can rank a condition the patient does not have, such as diabetes, near the top. When they differ, use
        SHAP: only SHAP adds up to the estimate. The main result uses SHAP too, starting from people of the same age and sex when it can.
      </p>

      <div className="overflow-x-auto rounded-[18px] border border-slate-200">
        <table className="w-full min-w-[820px] text-left text-sm">
          <thead className="bg-slate-50 text-xs text-slate-600">
            <tr>
              <th className="px-4 py-3 font-bold">Input</th>
              <th className="px-4 py-3 font-bold">SHAP (percentage points)</th>
              <th className="px-4 py-3 font-bold">LIME (local weight)</th>
              <th className="px-4 py-3 font-bold">Agree?</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {features.map((feature) => {
              const s = shap[feature] ?? 0;
              const l = lime[feature] ?? 0;
              const inTop = shapTop.includes(feature) || limeTop.includes(feature);
              const direction = compareDirection(s, l);
              return (
                <tr key={feature} className={inTop ? "" : "text-slate-400"}>
                  <td className="px-4 py-3">
                    <p className={`font-semibold ${inTop ? "text-slate-900" : ""}`}>{featureLabels[feature]}</p>
                    <p className="text-xs text-slate-500">{patientValues[feature] ?? "–"}</p>
                  </td>
                  <td className="px-4 py-3"><DivergingBar value={s} max={maxShap} label={signedNumber.format(s * 100)} highlight={shapTop.includes(feature)} /></td>
                  <td className="px-4 py-3"><DivergingBar value={l} max={maxLime} label={signedNumber.format(l)} highlight={limeTop.includes(feature)} /></td>
                  <td className="px-4 py-3">
                    {direction === "Match" || direction === "Conflict" ? (
                      <Badge tone={direction === "Match" ? "green" : "red"}>{direction === "Match" ? "Same direction" : "Conflict"}</Badge>
                    ) : (
                      <span className="text-xs text-slate-500">{s === 0 && l === 0 ? "Neutral" : direction}</span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-slate-500">Right bars raise the estimate and left bars lower it. Direction counts exclude pairs where either absolute value is below 0.005 (0.5 percentage points for SHAP).</p>
    </div>
  );
}

function Summary({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: "green" | "amber" | "red" }) {
  const color = tone === "green" ? "text-emerald-700" : tone === "amber" ? "text-amber-700" : tone === "red" ? "text-red-700" : "text-slate-950";
  return (
    <div className="rounded-2xl bg-slate-50 p-4" title={hint}>
      <p className="text-xs font-semibold text-slate-600">{label}</p>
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
      <span className={`min-w-16 text-right text-xs tabular-nums ${highlight ? "font-bold text-slate-900" : ""}`}>{label}</span>
    </div>
  );
}

function byFeature(contributions: FeatureContribution[]) {
  return Object.fromEntries(contributions.map((item) => [item.feature, item.value])) as Partial<Record<ModelInput, number>>;
}

function topFeatures(values: Partial<Record<ModelInput, number>>) {
  return (Object.keys(values) as ModelInput[]).filter((feature) => values[feature] !== 0)
    .sort((a, b) => Math.abs(values[b] ?? 0) - Math.abs(values[a] ?? 0)).slice(0, TOP_N);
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
  return va && vb ? cov / (va * vb) : null;
}
