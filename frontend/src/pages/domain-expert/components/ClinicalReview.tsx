import { useMemo } from 'react';
import type { AssessmentDetail, EstimateContext, FeatureKey, ModelAgreement } from '../types';
import { featureMeta, modelLabels } from '../constants';
import { formatDate, formatFeatureValue, percent, riskPercent, withLabUnits } from '../utils';
import { riskDisplay } from '../safety';
import { explanationMatches } from '../explanations';
import { agreementText, buildEffects, effectTitle, limeSentence } from '../effects';
import { studyOf } from '../studies';
import { SafetyAlerts } from './Shared';
import { EffectChart } from './result/EffectChart';
import { EstimateSummary } from './result/EstimateSummary';
import { ReviewForm } from './result/ReviewForm';
import { Sheet, SheetSection } from './result/Sheet';
import { Readings, TechnicalDetails } from './result/TechnicalDetails';
import { TrackRecord } from './result/TrackRecord';

/** The result as one sheet: estimate, reasons, track record, review, then the technical details (docs/clinician-result-page.md). */
export function ClinicalReview({
  clinicianId,
  assessment,
  agreement,
  context,
  onAssessmentChange,
}: {
  clinicianId: string;
  assessment: AssessmentDetail;
  agreement: ModelAgreement | null;
  /** Null while it is loading. */
  context: EstimateContext | null;
  onAssessmentChange: (assessment: AssessmentDetail) => void;
}) {
  const patientValues = useMemo(() => {
    const inputs = assessment.input_features ?? {};
    return {
      ...Object.fromEntries(Object.entries(inputs).map(([key, value]) => [key, formatFeatureValue(key, value)])),
      earlier_disease: inputs.prevalent_chd === 1 || inputs.prevalent_stroke === 1 ? "Yes" : "No",
    };
  }, [assessment]);

  if (assessment.outcome !== "cvd_10y") {
    return <OtherOutcome clinicianId={clinicianId} assessment={assessment} onAssessmentChange={onAssessmentChange} />;
  }

  const shown = riskDisplay(assessment.risk_level, assessment.risk_score, assessment.safety);
  const study = studyOf(assessment.model_name);
  const scoreApplies = shown.source === "model" || shown.source === "guideline";
  const byModel = shown.source === "model";
  const effects = buildEffects(assessment, context);
  const cautions = inputCautions(assessment);

  return (
    <div className="space-y-6">
      <div className="hidden print:block">
        <p className="text-lg font-bold">CardioXAI · 10-year cardiovascular disease (CVD) risk report</p>
        <p className="text-xs text-slate-500">
          {assessment.patient ? `${assessment.patient.display_name || assessment.patient.patient_reference_id} · ` : ""}
          Assessed {formatDate(assessment.assessed_at)} · {modelLabels[assessment.model_name]}. Printed {formatDate(new Date().toISOString())}.
          Model estimate to support clinical judgement, not a diagnosis.
        </p>
      </div>

      <SafetyAlerts safety={assessment.safety} />

      <Sheet>
        <SheetSection>
          <NotADiagnosis />
          {byModel ? (
            <EstimateSummary
              risk={assessment.risk_score}
              level={assessment.risk_level}
              estimateOf={study.estimateOf}
              range={context?.model_range ?? null}
              models={agreementText(agreement, assessment.model_name)}
            />
          ) : !shown.level ? (
            <NoCategory />
          ) : (
            <GuidelineCategory>
              {scoreApplies
                ? `The model alone estimates a 10-year CVD risk of ${riskPercent(assessment.risk_score)}. Do not use this figure to rule out high risk for this patient.`
                : "The model's estimate and its explanation are hidden because they do not apply to this patient."}
            </GuidelineCategory>
          )}
          {scoreApplies && cautions.length ? (
            <ul className="mt-5 space-y-1 border-l-4 border-amber-400 pl-4 text-sm leading-6 text-amber-900">
              {cautions.map((caution) => <li key={caution}>{caution}</li>)}
            </ul>
          ) : null}
        </SheetSection>

        {scoreApplies ? <Reasons assessment={assessment} context={context} effects={effects} byModel={byModel} /> : null}

        {byModel && context?.available ? (
          <SheetSection title="How did similar estimates turn out?">
            <TrackRecord record={context.track_record} hadEvent={study.hadEvent} />
          </SheetSection>
        ) : null}

        <div className="hidden print:block">
          <SheetSection title="Readings used">
            <Readings assessment={assessment} patientValues={patientValues} />
          </SheetSection>
        </div>

        {/* An assessment entered in error can no longer be reviewed. */}
        {assessment.entered_in_error_at ? null : (
          <ReviewForm
            clinicianId={clinicianId}
            resultId={assessment.result_id}
            modelName={assessment.model_name}
            modelRisk={scoreApplies ? assessment.risk_level : null}
            guidelineRisk={byModel ? null : shown.level}
            existing={assessment.my_review}
            onSaved={(review) => onAssessmentChange({ ...assessment, my_review: review })}
          />
        )}

        <TechnicalDetails
          clinicianId={clinicianId}
          assessment={assessment}
          patientValues={patientValues}
          // Next to a guideline category, lower estimates from other models would look reassuring.
          agreement={byModel ? agreement : null}
          context={byModel || !context ? context : { ...context, model_range: null, track_record: null }}
          showEstimate={scoreApplies}
          showComparison={scoreApplies && explanationMatches(assessment.xai, assessment.risk_score, assessment.model_name)}
        />
      </Sheet>
    </div>
  );
}

const fallbackReasons: Partial<Record<NonNullable<EstimateContext["reason"]>, string>> = {
  age_outside_study: "The study has too few people of this age to compare with, so this starts from the average person in the study.",
  model_changed: "The model has been retrained since this assessment, so this uses the explanation saved at the time.",
  unavailable: "The same-age comparison could not be loaded, so this starts from the average person in the study.",
};

function Reasons({
  assessment,
  context,
  effects,
  byModel,
}: {
  assessment: AssessmentDetail;
  context: EstimateContext | null;
  effects: ReturnType<typeof buildEffects>;
  byModel: boolean;
}) {
  if (!context) {
    return (
      <SheetSection title={byModel ? "Why this estimate?" : "What drives the model's estimate?"}>
        <p role="status" className="mt-1 text-base leading-7 text-slate-600">Comparing with people of the same age…</p>
        <div aria-hidden="true" className="mt-5 h-64 rounded-lg bg-slate-100 motion-safe:animate-pulse" />
      </SheetSection>
    );
  }
  if (!effects) {
    return (
      <SheetSection title="Why this estimate?">
        <p className="mt-1 text-base leading-7 text-slate-700">
          {assessment.xai
            ? "The saved explanation is incomplete or inconsistent with this score. Run a new assessment to see the reasons."
            : "No explanation was stored for this assessment."}
        </p>
      </SheetSection>
    );
  }
  const fallback = effects.reference === "average" && context.reason ? fallbackReasons[context.reason] : null;
  return (
    <SheetSection title={byModel ? effectTitle(effects) : "What drives the model's estimate?"}>
      <EffectChart effects={effects} crossCheck={limeSentence(assessment)} />
      {fallback ? <p className="mt-2 text-sm leading-6 text-slate-600">{fallback}</p> : null}
    </SheetSection>
  );
}

/** Limits of the inputs that a clinician should see before relying on the number. */
function inputCautions(assessment: AssessmentDetail) {
  const outsideStudy = (assessment.explanation ?? []).filter((line) => /range of the training data|in the study were older/.test(line));
  const stale = (Object.keys(featureMeta) as FeatureKey[]).filter((key) => assessment.input_sources?.[key]?.stale);
  const names = stale.map((key) => featureMeta[key].label).map((label) => (/^[A-Z]{2}/.test(label) ? label : label.toLowerCase()));
  return [...outsideStudy, ...(names.length ? [`Out-of-date readings were used: ${names.join(", ")}.`] : [])];
}

/** On screen only: the printed report states this in its heading. */
function NotADiagnosis() {
  return <p className="mb-5 text-sm text-slate-600 print:hidden">This result supports clinical judgement. It is not a diagnosis.</p>;
}

/** Takes the place of the estimate when a guideline rule, not the model, sets the category. */
function GuidelineCategory({ children }: { children: string }) {
  return (
    <div className="border-l-4 border-red-600 pl-5">
      <p className="text-4xl font-semibold tracking-tight text-red-700">High risk</p>
      <p className="mt-1 text-base font-semibold text-slate-900">Set by guideline, not by the model</p>
      <p className="mt-3 max-w-[70ch] text-base leading-7 text-slate-700">{children}</p>
    </div>
  );
}

/** The alert above says why. A missing percentage must not read as a low one. */
function NoCategory() {
  return (
    <div className="border-l-4 border-slate-400 pl-5">
      <p className="text-4xl font-semibold tracking-tight text-slate-900">Not enough data</p>
      <p className="mt-3 max-w-[70ch] text-base leading-7 text-slate-700">
        No percentage or risk category is shown for this patient. This does not mean the risk is low.
      </p>
    </div>
  );
}

/** Assessments from before the 10-year CVD outcome: shown as they were stored, never explained as a current result. */
function OtherOutcome({
  clinicianId,
  assessment,
  onAssessmentChange,
}: {
  clinicianId: string;
  assessment: AssessmentDetail;
  onAssessmentChange: (assessment: AssessmentDetail) => void;
}) {
  const label = assessment.outcome === "cleveland_disease"
    ? "Cleveland heart disease classification"
    : "Historical prediction · outcome unverified";
  return (
    <Sheet>
      <SheetSection title={label}>
        <p className="mt-1 text-sm text-slate-600">{assessment.model_version ?? "Model version unavailable"}</p>
        <div className="mt-4 space-y-1 text-sm leading-6">
          <NotADiagnosis />
          <p>{assessment.patient?.display_name ?? assessment.patient?.patient_reference_id} · {formatDate(assessment.assessed_at)}</p>
          <p>Stored model output {percent(assessment.risk_score)} · {assessment.risk_level} band</p>
          {assessment.explanation?.map((line) => <p key={line}>{withLabUnits(line)}</p>)}
          {assessment.xai && (
            <details className="mt-4">
              <summary>Stored SHAP and LIME explanations</summary>
              {(["shap", "lime"] as const).map((method) => (
                <div key={method} className="mt-2">
                  <strong>{method.toUpperCase()}</strong>
                  <ul>{assessment.xai?.[method]?.contributions?.map((item) => (
                    <li key={item.feature}>{item.feature} · {item.value}</li>
                  ))}</ul>
                </div>
              ))}
            </details>
          )}
          <dl className="mt-4">{Object.entries(assessment.input_features ?? {}).map(([name, value]) => (
            <div key={name}><dt className="inline">{name} </dt><dd className="inline">{String(value)}</dd></div>
          ))}</dl>
        </div>
      </SheetSection>
      {!assessment.entered_in_error_at && (
        <ReviewForm
          clinicianId={clinicianId}
          resultId={assessment.result_id}
          modelName={assessment.model_name}
          modelRisk={assessment.risk_level}
          existing={assessment.my_review}
          onSaved={(review) => onAssessmentChange({ ...assessment, my_review: review })}
        />
      )}
    </Sheet>
  );
}
