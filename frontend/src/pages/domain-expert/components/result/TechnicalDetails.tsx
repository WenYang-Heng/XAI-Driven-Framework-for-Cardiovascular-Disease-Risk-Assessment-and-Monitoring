import type { ReactNode } from 'react';
import { ChevronDown } from 'lucide-react';
import type { AssessmentDetail, EstimateContext, FeatureKey, ModelAgreement } from '../../types';
import { featureMeta, modelLabels } from '../../constants';
import { studyOf, TEHRAN_MODEL, type Study } from '../../studies';
import { riskLabel, riskPercent, withLabUnits } from '../../utils';
import { SourceTag } from '../Shared';
import { ExplanationComparison } from '../ExplanationComparison';

/** Closed until asked for: everything a reviewer may want to check, none of it needed to read the result. */
export function TechnicalDetails({
  clinicianId,
  assessment,
  patientValues,
  agreement,
  context,
  showEstimate,
  showComparison,
}: {
  clinicianId: string;
  assessment: AssessmentDetail;
  patientValues: Record<string, string>;
  agreement: ModelAgreement | null;
  context: EstimateContext | null;
  /** False when the score does not apply to this patient: then only the readings are listed. */
  showEstimate: boolean;
  showComparison: boolean;
}) {
  return (
    <details className="group print:hidden">
      <summary className="flex cursor-pointer list-none items-center justify-between gap-4 px-5 py-5 font-semibold hover:bg-slate-50 sm:px-8 [&::-webkit-details-marker]:hidden">
        {showEstimate ? "All readings and technical details" : "All readings"}
        <ChevronDown aria-hidden="true" className="h-5 w-5 shrink-0 text-slate-400 motion-safe:transition group-open:rotate-180" />
      </summary>
      <div className="space-y-9 px-5 pb-8 pt-2 sm:px-8">
        <Part title="Readings used"><Readings assessment={assessment} patientValues={patientValues} /></Part>
        {showEstimate && assessment.explanation?.length ? (
          <Part title="Notes on the readings">
            <ul className="list-disc space-y-1 pl-5 text-sm leading-6 text-slate-700">
              {assessment.explanation.map((line) => <li key={line}>{withLabUnits(line)}</li>)}
            </ul>
          </Part>
        ) : null}
        {showEstimate && agreement?.available ? <Part title="Each model's estimate"><ModelTable agreement={agreement} /></Part> : null}
        {showEstimate && context?.available ? <Part title="How these numbers were worked out"><Methods context={context} study={studyOf(assessment.model_name)} /></Part> : null}
        {showComparison ? (
          <Part title="Technical comparison: SHAP and LIME">
            <ExplanationComparison clinicianId={clinicianId} assessment={assessment} patientValues={patientValues} />
          </Part>
        ) : null}
      </div>
    </details>
  );
}

/** Older assessments were never asked for these, so they are left out instead of shown as blanks. */
const addedInputs: FeatureKey[] = ["prevalent_chd", "hdl"];

export function Readings({ assessment, patientValues }: { assessment: AssessmentDetail; patientValues: Record<string, string> }) {
  return (
    <dl className="grid gap-x-8 sm:grid-cols-2 lg:grid-cols-3 print:grid-cols-3">
      {(Object.keys(featureMeta) as FeatureKey[]).filter((key) => patientValues[key] || !addedInputs.includes(key)).map((key) => {
        const source = assessment.input_sources?.[key];
        return (
          <div key={key} className="border-b border-slate-100 py-2.5">
            <dt className="text-xs text-slate-500">{featureMeta[key].label}</dt>
            <dd className="text-sm font-medium text-slate-900">{patientValues[key] ?? "–"}</dd>
            <dd><SourceTag source={source?.source} stale={source?.stale} /></dd>
          </div>
        );
      })}
    </dl>
  );
}

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <h3 className="mb-3 text-base font-semibold text-slate-950">{title}</h3>
      {children}
    </div>
  );
}

function ModelTable({ agreement }: { agreement: ModelAgreement }) {
  return (
    <>
    <table className="w-full max-w-md text-left text-sm">
      <thead className="text-xs text-slate-500">
        <tr>
          <th className="pb-2 font-medium">Model</th>
          <th className="pb-2 font-medium">Band</th>
          <th className="pb-2 text-right font-medium">Estimate</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-slate-100 border-t border-slate-200">
        {agreement.scores.map((score) => (
          <tr key={score.model_name}>
            <td className="py-2">{modelLabels[score.model_name]}{score.is_selected ? " (used)" : ""}</td>
            <td className="py-2">{riskLabel(score.risk_level)}</td>
            <td className="py-2 text-right">{riskPercent(score.risk_score)}</td>
          </tr>
        ))}
      </tbody>
    </table>
    {agreement.scores.some((score) => score.model_name === TEHRAN_MODEL) ? (
      <p className="mt-3 max-w-[80ch] text-sm leading-6 text-slate-600">
        The Tehran model and the other four come from different studies. The Tehran model counts more kinds of heart disease, so it often
        reads higher.
      </p>
    ) : null}
    </>
  );
}

function Methods({ context, study }: { context: EstimateContext; study: Study }) {
  const { peers, model_range: range, track_record: record } = context;
  return (
    <ul className="list-disc space-y-1 pl-5 text-sm leading-6 text-slate-700">
      {peers ? (
        <li>
          Typical person: the average estimate for {peers.count} study participants of the same sex and a similar age, each given this
          patient&apos;s exact age. The points are SHAP values for groups of inputs, and add up from that person to this patient.
        </li>
      ) : null}
      <li>LIME cross-check: SHAP and LIME for each input, both starting from the general study sample and not the same-age group. Only the direction is compared.</li>
      {range ? (
        <li>
          Model range: the middle 95% of estimates after fitting the model {range.refits} times on resampled study participants. It covers
          uncertainty in the model, not everything that is unknown about one patient.
        </li>
      ) : null}
      {record ? <li>Similar estimates: made by models that had not seen those participants. The outcome is {study.outcome}.</li> : null}
      <li>{study.setting}</li>
      {study.credit ? <li>{study.credit}</li> : null}
    </ul>
  );
}
