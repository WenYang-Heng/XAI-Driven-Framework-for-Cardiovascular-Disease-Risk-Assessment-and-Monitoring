import { useState } from 'react';
import { CheckCircle2, Lock } from 'lucide-react';
import type { ClinicalAction, FeatureKey, ModelKey, Review, ReviewInput, RiskLevel } from '../../types';
import { clinicalActionLabels, featureMeta } from '../../constants';
import { driversOf } from '../../studies';
import { ApiError, clinicianApi } from '../../api';
import { formatDate, riskLabel } from '../../utils';
import { Button } from '../../../../components/ui/Button';
import { ErrorBanner, SelectField } from '../Shared';
import { REVIEW_SECTION_ID } from './reviewSection';
import { SheetSection } from './Sheet';

/** The clinician's own judgement. It starts empty, so the model's answer is not suggested as theirs. */
export function ReviewForm({
  clinicianId,
  resultId,
  modelName,
  modelRisk,
  guidelineRisk = null,
  existing,
  onSaved,
}: {
  clinicianId: string;
  resultId: string;
  modelName: ModelKey;
  /** Null when the model's score does not apply to this patient. */
  modelRisk: RiskLevel | null;
  /** Set when a guideline rule decides the category instead of the model. */
  guidelineRisk?: RiskLevel | null;
  existing: Review | null;
  onSaved: (review: Review) => void;
}) {
  const [riskLevel, setRiskLevel] = useState<RiskLevel | null>(existing?.clinician_risk_level ?? null);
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
      <SheetSection title="Your review">
        <p className="mt-1 text-sm text-slate-600">Signed off{existing.signed_off_at ? ` on ${formatDate(existing.signed_off_at)}` : ""}</p>
        <dl className="mt-5 grid gap-4 text-sm md:grid-cols-4 print:grid-cols-4">
          <div>
            <dt className="text-xs text-slate-500">Your risk judgement</dt>
            <dd className="mt-1 font-semibold text-slate-900">
              {riskLabel(existing.clinician_risk_level)}
              {existing.clinician_risk_level && modelRisk && existing.clinician_risk_level !== modelRisk ? " (overrode model)" : ""}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-slate-500">Action taken</dt>
            <dd className="mt-1 font-semibold text-slate-900">{existing.clinical_action ? clinicalActionLabels[existing.clinical_action] : "–"}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-500">Follow-up</dt>
            <dd className="mt-1 font-semibold text-slate-900">{existing.follow_up_on ? formatDate(existing.follow_up_on) : "None set"}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-500">Drivers flagged as clinically wrong</dt>
            <dd className="mt-1 font-semibold text-slate-900">
              {existing.flagged_features?.length ? existing.flagged_features.map((key) => featureMeta[key]?.label ?? key).join(", ") : "None"}
            </dd>
          </div>
        </dl>
        {existing.feedback_comment ? <p className="mt-5 border-l-2 border-slate-300 pl-4 text-sm leading-6 text-slate-700">{existing.feedback_comment}</p> : null}
      </SheetSection>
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
    <SheetSection id={REVIEW_SECTION_ID} title="Your review" className="print:hidden">
      <fieldset className="mt-4">
        <legend className="text-sm font-semibold text-slate-700">Your risk judgement</legend>
        <div className="mt-2 flex flex-wrap gap-2">
          {(["low", "moderate", "high"] as RiskLevel[]).map((level) => (
            <label
              key={level}
              className="flex min-h-11 cursor-pointer items-center rounded-lg border border-slate-300 px-5 text-sm font-semibold text-slate-700 transition hover:bg-slate-50 has-checked:border-slate-900 has-checked:bg-slate-900 has-checked:text-white has-focus-visible:ring-4 has-focus-visible:ring-cyan-200"
            >
              <input
                type="radio"
                name="risk-judgement"
                className="sr-only"
                value={level}
                checked={riskLevel === level}
                onChange={() => setRiskLevel(level)}
              />
              {riskLabel(level)}
              {level === guidelineRisk ? " (by guideline)" : ""}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="mt-6 grid gap-4 md:grid-cols-2">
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
        <p className="text-sm font-semibold text-slate-700">Follow up</p>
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
        {driversOf(modelName).map((key) => (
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
        {!riskLevel || !action ? <span className="text-sm text-slate-500">Choose your risk judgement and the action taken to sign off.</span> : null}
        <Button disabled={isSaving || !riskLevel || !action} onClick={() => save(true)}>
          <Lock className="h-4 w-4" />
          Sign off
        </Button>
      </div>
    </SheetSection>
  );
}

function monthsFromNow(months: number) {
  const date = new Date();
  date.setMonth(date.getMonth() + months);
  return date.toISOString().slice(0, 10);
}
