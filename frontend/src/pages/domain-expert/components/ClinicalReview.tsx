import { useMemo, useState } from 'react';
import { AlertTriangle, ArrowDown, ArrowUp, CalendarClock, CheckCircle2, Lock, Scale } from 'lucide-react';
import type {
  AssessmentDetail,
  ClinicalAction,
  FeatureKey,
  ModelAgreement,
  Review,
  ReviewInput,
  RiskLevel,
} from '../types';
import { clinicalActionLabels, featureMeta, modelLabels } from '../constants';
import { ApiError, clinicianApi } from '../api';
import { formatDate, formatFeatureValue, percent, riskLabel, riskPercent, sortedByMagnitude, withLabUnits } from '../utils';
import { Badge } from '../../../components/ui/Badge';
import { Button } from '../../../components/ui/Button';
import { Card, CardHeader } from '../../../components/ui/Card';
import { ErrorBanner, RiskBandLegend, RiskGauge, SafetyAlerts, SelectField, SourceTag } from './Shared';
import { riskDisplay } from '../safety';
import { deriveAgreement, explanationMatches } from '../explanations';
import { ExplanationComparison } from './ExplanationComparison';

export function ClinicalReview({
  clinicianId,
  assessment,
  agreement,
  onAssessmentChange,
}: {
  clinicianId: string;
  assessment: AssessmentDetail;
  agreement: ModelAgreement | null;
  onAssessmentChange: (assessment: AssessmentDetail) => void;
}) {
  const patientValues = useMemo(
    () =>
      Object.fromEntries(
        Object.entries(assessment.input_features ?? {}).map(([key, value]) => [key, formatFeatureValue(key, value)]),
      ),
    [assessment],
  );

  if (assessment.outcome !== "cvd_10y") {
    const label = assessment.outcome === "cleveland_disease"
      ? "Cleveland heart disease classification"
      : "Historical prediction · outcome unverified";
    return (
      <div className="space-y-6">
        <NotADiagnosis />
        <Card className="p-6">
          <CardHeader title={label} subtitle={assessment.model_version ?? "Model version unavailable"} />
          <p>{assessment.patient?.display_name ?? assessment.patient?.patient_reference_id} · {formatDate(assessment.assessed_at)}</p>
          <p>Stored model output {percent(assessment.risk_score)} · {assessment.risk_level} band</p>
          {assessment.explanation?.map((line) => <p key={line}>{line}</p>)}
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
        </Card>
        {!assessment.entered_in_error_at && <VerdictForm clinicianId={clinicianId} resultId={assessment.result_id}
          modelRisk={assessment.risk_level} existing={assessment.my_review}
          onSaved={(review) => onAssessmentChange({ ...assessment, my_review: review })} />}
      </div>
    );
  }

  const xai = explanationMatches(assessment.xai, assessment.risk_score) ? assessment.xai : null;
  const drivers = sortedByMagnitude(xai?.shap.contributions).filter((item) => item.value !== 0).slice(0, 6);
  const xaiAgreement = xai ? deriveAgreement(xai) : null;
  const shown = riskDisplay(assessment.risk_level, assessment.risk_score, assessment.safety);
  const scoreApplies = shown.source !== "not_applicable";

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

      <NotADiagnosis />
      <SafetyAlerts safety={assessment.safety} />

      {scoreApplies ? (
      <div className="grid gap-6 xl:grid-cols-[380px_minmax(0,1fr)]">
        {shown.source === "guideline" ? (
          <Card className="p-6">
            <GuidelineCategory level={shown.level} />
            <p className="mt-5 rounded-2xl bg-slate-50 p-4 text-sm leading-6 text-slate-600">
              The model alone estimates a 10-year CVD risk of {riskPercent(assessment.risk_score)}. Do not use this figure to
              rule out high risk for this patient.
            </p>
          </Card>
        ) : (
          <Card className="p-6">
            <RiskGauge riskScore={assessment.risk_score} riskLevel={assessment.risk_level} />
            <p className="mt-5 text-center text-sm leading-6 text-slate-600">
              Estimated 10-year CVD risk {riskPercent(assessment.risk_score)} (model prediction)
            </p>
            <div className="mt-5"><RiskBandLegend /></div>
            {agreement?.available ? <ModelCheck agreement={agreement} /> : null}
          </Card>
        )}

        <Card className="p-6">
          <CardHeader
            title={shown.source === "guideline" ? "What's driving the model estimate" : "What's driving this estimate"}
          />
          {drivers.length ? (
            <ul className="mt-5 space-y-3">
              {drivers.map((driver) => {
                const meta = featureMeta[driver.feature as FeatureKey];
                const raises = driver.value > 0;
                const points = Math.abs(driver.value) * 100;
                return (
                  <li key={driver.feature} className="flex items-center justify-between gap-4 rounded-2xl border border-slate-200 p-4">
                    <div className="flex items-center gap-3">
                      <span className={`flex h-9 w-9 items-center justify-center rounded-xl ${raises ? "bg-orange-50 text-orange-600" : "bg-emerald-50 text-emerald-600"}`}>
                        {raises ? <ArrowUp className="h-4 w-4" /> : <ArrowDown className="h-4 w-4" />}
                      </span>
                      <div>
                        <p className="font-semibold text-slate-900">
                          {meta?.label ?? driver.feature}: {patientValues[driver.feature] ?? "–"}
                        </p>
                        <p className="text-xs text-slate-500">
                          {raises ? "Adds" : "Takes off"} {points < 0.1 ? "less than 0.1" : `about ${points.toFixed(1)}`} percentage points
                        </p>
                      </div>
                    </div>
                    {meta?.modifiable ? <Badge tone="cyan">Modifiable</Badge> : null}
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="mt-5 rounded-2xl bg-slate-50 p-4 text-sm text-slate-600">
              {xai ? "All SHAP contributions are zero at the reported precision."
                : assessment.xai ? "The saved explanation is incomplete or inconsistent with this score. Run a new assessment to verify the drivers."
                : "No explanation was stored for this assessment."}
            </p>
          )}
          {assessment.explanation?.length ? (
            <ul className="mt-5 space-y-2 rounded-2xl bg-slate-50 p-4 text-sm leading-6 text-slate-700">
              {assessment.explanation.map((line) => <li key={line}>• {withLabUnits(line)}</li>)}
            </ul>
          ) : null}
          {xaiAgreement && xaiAgreement.level === "Low" ? (
            <p className="mt-4 flex items-start gap-2 text-sm text-amber-700">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              SHAP and LIME disagree on many drivers for this patient. Treat the explanation with caution.
            </p>
          ) : null}
        </Card>
      </div>
      ) : (
        <Card className="p-6">
          <GuidelineCategory level={shown.level} />
          <p className="mt-5 text-center text-sm leading-6 text-slate-600">
            The model's estimate and its explanation are hidden because they do not apply to this patient.
          </p>
        </Card>
      )}

      {xai && scoreApplies ? <ExplanationComparison clinicianId={clinicianId} assessment={assessment} patientValues={patientValues} /> : null}

      <Card className="p-6">
        <CardHeader title="Inputs used" />
        <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {(Object.keys(featureMeta) as FeatureKey[]).map((key) => {
            const source = assessment.input_sources?.[key];
            return (
              <div key={key} className={`rounded-2xl p-4 ${source?.stale ? "bg-amber-50" : "bg-slate-50"}`}>
                <p className="text-xs font-bold uppercase text-slate-500">{featureMeta[key].label}</p>
                <p className="mt-1 font-semibold text-slate-900">{patientValues[key] ?? "–"}</p>
                <SourceTag source={source?.source} stale={source?.stale} />
              </div>
            );
          })}
        </div>
      </Card>

      {/* An assessment entered in error can no longer be reviewed. */}
      {assessment.entered_in_error_at ? null : (
        <VerdictForm
          clinicianId={clinicianId}
          resultId={assessment.result_id}
          modelRisk={scoreApplies ? assessment.risk_level : null}
          guidelineRisk={shown.source === "model" ? null : shown.level}
          existing={assessment.my_review}
          onSaved={(review) => onAssessmentChange({ ...assessment, my_review: review })}
        />
      )}
    </div>
  );
}

/** On screen only: the printed report states this in its heading. */
function NotADiagnosis() {
  return <p className="text-sm text-slate-600 print:hidden">This result supports clinical judgement. It is not a diagnosis.</p>;
}

/** Takes the place of the gauge when a guideline rule, not the model, sets the category. */
function GuidelineCategory({ level }: { level: RiskLevel }) {
  return (
    <div className="rounded-2xl border border-red-200 bg-red-50 p-6 text-center">
      <p className="text-3xl font-bold text-red-700">{riskLabel(level)} risk</p>
      <p className="mt-1 text-sm font-semibold text-red-900">Set by guideline, not by the model</p>
    </div>
  );
}

/** The ML classifiers' verdicts next to the score: high risk yes/no and each model's probability. */
function ModelCheck({ agreement }: { agreement: ModelAgreement }) {
  const classifiers = agreement.scores;
  const yes = classifiers.filter((score) => score.risk_level === "high").length;
  return (
    <div className="mt-6 border-t border-slate-100 pt-5">
      <p className="flex items-center justify-between text-sm font-bold text-slate-900">
        <span className="flex items-center gap-2"><Scale className="h-4 w-4" />Model check</span>
        <span className="text-xs font-semibold text-slate-500">{yes} of {classifiers.length} flag high risk</span>
      </p>
      <table className="mt-3 w-full text-sm">
        <thead className="text-left text-xs uppercase text-slate-500">
          <tr>
            <th className="pb-2 font-bold">Model</th>
            <th className="pb-2 font-bold">High risk</th>
            <th className="pb-2 text-right font-bold">Est. risk</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {classifiers.map((score) => (
            <tr key={score.model_name}>
              <td className="py-2 text-slate-700">{modelLabels[score.model_name]}</td>
              <td className="py-2">
                <Badge tone={score.risk_level === "high" ? "red" : "green"}>{score.risk_level === "high" ? "Yes" : "No"}</Badge>
              </td>
              <td className="py-2 text-right tabular-nums text-slate-700">{riskPercent(score.risk_score)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-xs text-slate-500">High risk = estimated risk ≥ 20%</p>
    </div>
  );
}

function VerdictForm({
  clinicianId,
  resultId,
  modelRisk,
  guidelineRisk = null,
  existing,
  onSaved,
}: {
  clinicianId: string;
  resultId: string;
  /** Null when the model's score does not apply to this patient. */
  modelRisk: RiskLevel | null;
  /** Set when a guideline rule decides the category instead of the model. */
  guidelineRisk?: RiskLevel | null;
  existing: Review | null;
  onSaved: (review: Review) => void;
}) {
  const [riskLevel, setRiskLevel] = useState<RiskLevel>(existing?.clinician_risk_level ?? guidelineRisk ?? modelRisk ?? "high");
  const [flagged, setFlagged] = useState<FeatureKey[]>(existing?.flagged_features ?? []);
  const [action, setAction] = useState<ClinicalAction | "">(existing?.clinical_action ?? "");
  const [confidence, setConfidence] = useState(String(existing?.confidence_level ?? ""));
  const [comment, setComment] = useState(existing?.feedback_comment ?? "");
  const [forRetraining, setForRetraining] = useState(existing?.use_for_future_retraining ?? false);
  const [followUp, setFollowUp] = useState(existing?.follow_up_on ?? "");
  const [error, setError] = useState<ApiError | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [savedDraft, setSavedDraft] = useState(false);

  if (existing?.review_status === "signed_off") {
    return (
      <Card className="p-6">
        <CardHeader title="Your review" subtitle="Signed off" />
        <dl className="mt-5 grid gap-4 text-sm md:grid-cols-4">
          <div>
            <dt className="text-xs font-bold uppercase text-slate-500">Your risk judgement</dt>
            <dd className="mt-1 font-semibold text-slate-900">
              {riskLabel(existing.clinician_risk_level)}
              {existing.clinician_risk_level && modelRisk && existing.clinician_risk_level !== modelRisk ? " (overrode model)" : ""}
            </dd>
          </div>
          <div>
            <dt className="text-xs font-bold uppercase text-slate-500">Action taken</dt>
            <dd className="mt-1 font-semibold text-slate-900">{existing.clinical_action ? clinicalActionLabels[existing.clinical_action] : "–"}</dd>
          </div>
          <div>
            <dt className="text-xs font-bold uppercase text-slate-500">Follow-up</dt>
            <dd className="mt-1 font-semibold text-slate-900">{existing.follow_up_on ? formatDate(existing.follow_up_on) : "None set"}</dd>
          </div>
          <div>
            <dt className="text-xs font-bold uppercase text-slate-500">Drivers flagged as clinically wrong</dt>
            <dd className="mt-1 font-semibold text-slate-900">
              {existing.flagged_features?.length ? existing.flagged_features.map((key) => featureMeta[key]?.label ?? key).join(", ") : "None"}
            </dd>
          </div>
        </dl>
        {existing.feedback_comment ? <p className="mt-4 rounded-2xl bg-slate-50 p-4 text-sm text-slate-700">{existing.feedback_comment}</p> : null}
      </Card>
    );
  }

  async function save(signOff: boolean) {
    setIsSaving(true);
    setError(null);
    setSavedDraft(false);
    const payload: ReviewInput = {
      clinician_risk_level: riskLevel,
      confidence_level: confidence ? Number(confidence) : null,
      flagged_features: flagged,
      clinical_action: action || null,
      feedback_comment: comment.trim() || null,
      use_for_future_retraining: forRetraining,
      follow_up_on: followUp || null,
      sign_off: signOff,
    };
    try {
      const review = await clinicianApi.review(clinicianId, resultId, payload);
      onSaved(review);
      setSavedDraft(!signOff);
    } catch (caught) {
      setError(caught as ApiError);
    } finally {
      setIsSaving(false);
    }
  }

  const toggleFlag = (key: FeatureKey) =>
    setFlagged((current) => (current.includes(key) ? current.filter((item) => item !== key) : [...current, key]));

  return (
    <Card className="p-6 print:hidden">
      <CardHeader
        title="Your review"
      />
      <div className="mt-6 grid gap-4 md:grid-cols-3">
        <SelectField
          label="Your risk judgement"
          value={riskLevel}
          onChange={(value) => setRiskLevel(value as RiskLevel)}
          options={(["low", "moderate", "high"] as RiskLevel[]).map((level) => [
            level,
            `${riskLabel(level)}${level === guidelineRisk ? " (by guideline)" : level === modelRisk ? " (agrees with model)" : ""}`,
          ])}
        />
        <SelectField
          label="Action taken"
          value={action}
          onChange={(value) => setAction(value as ClinicalAction)}
          options={Object.entries(clinicalActionLabels) as [string, string][]}
          placeholder="Choose before signing off"
        />
        <SelectField
          label="Confidence"
          value={confidence}
          onChange={setConfidence}
          options={[["1", "1 · Very unsure"], ["2", "2"], ["3", "3 · Moderate"], ["4", "4"], ["5", "5 · Very confident"]]}
          placeholder="Optional"
        />
      </div>

      <div className="mt-6">
        <p className="flex items-center gap-2 text-sm font-semibold text-slate-700">
          <CalendarClock className="h-4 w-4" />
          Follow up
        </p>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          {[1, 3, 6, 12].map((months) => {
            const date = monthsFromNow(months);
            return (
              <button
                key={months}
                type="button"
                onClick={() => setFollowUp(date)}
                className={`rounded-full px-3 py-1.5 text-xs font-semibold ring-1 transition ${
                  followUp === date ? "bg-cyan-50 text-cyan-700 ring-cyan-200" : "bg-white text-slate-600 ring-slate-200 hover:bg-slate-50"
                }`}
              >
                In {months} month{months === 1 ? "" : "s"}
              </button>
            );
          })}
          <input
            type="date"
            className="min-h-9 rounded-xl border border-slate-200 px-3 text-sm"
            value={followUp}
            min={new Date().toISOString().slice(0, 10)}
            onChange={(event) => setFollowUp(event.target.value)}
            aria-label="Follow-up date"
          />
          {followUp ? (
            <button type="button" onClick={() => setFollowUp("")} className="text-xs font-semibold text-slate-500 hover:text-slate-800">
              Clear
            </button>
          ) : null}
        </div>
      </div>

      <p className="mt-6 text-sm font-semibold text-slate-700">Flag drivers that don't make clinical sense</p>
      <div className="mt-3 flex flex-wrap gap-2">
        {(Object.keys(featureMeta) as FeatureKey[]).map((key) => (
          <button
            key={key}
            type="button"
            onClick={() => toggleFlag(key)}
            className={`rounded-full px-3 py-1.5 text-xs font-semibold ring-1 transition ${
              flagged.includes(key) ? "bg-red-50 text-red-700 ring-red-200" : "bg-white text-slate-600 ring-slate-200 hover:bg-slate-50"
            }`}
          >
            {featureMeta[key].label}
          </button>
        ))}
      </div>

      <label className="mt-6 block">
        <span className="text-sm font-semibold text-slate-700">Notes</span>
        <textarea
          className="mt-2 min-h-24 w-full rounded-2xl border border-slate-200 p-4 text-sm outline-none focus:border-cyan-400 focus:ring-4 focus:ring-cyan-100"
          value={comment}
          onChange={(event) => setComment(event.target.value)}
          placeholder="Notes"
        />
      </label>
      <label className="mt-4 flex items-center gap-3 text-sm text-slate-700">
        <input type="checkbox" className="h-4 w-4 accent-cyan-600" checked={forRetraining} onChange={(event) => setForRetraining(event.target.checked)} />
        Allow use for model evaluation
      </label>

      {error ? <div className="mt-5"><ErrorBanner message={error.message} details={error.details} /></div> : null}

      <div className="mt-6 flex flex-wrap items-center justify-end gap-3">
        {savedDraft ? <span className="flex items-center gap-1 text-sm text-emerald-700"><CheckCircle2 className="h-4 w-4" />Draft saved</span> : null}
        <Button variant="secondary" disabled={isSaving} onClick={() => save(false)}>Save draft</Button>
        <Button disabled={isSaving || !action} onClick={() => save(true)} title={action ? undefined : "Choose the action taken first"}>
          <Lock className="h-4 w-4" />
          Sign off
        </Button>
      </div>
    </Card>
  );
}

function monthsFromNow(months: number) {
  const date = new Date();
  date.setMonth(date.getMonth() + months);
  return date.toISOString().slice(0, 10);
}
