import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Archive, ArchiveRestore, ArrowRight, CalendarClock, ClipboardPlus, History } from 'lucide-react';
import type { AssessmentListItem, FeatureKey, PatientDetail, ScoreCard } from '../types';
import { featureMeta } from '../constants';
import { ApiError, clinicianApi, modelApi } from '../api';
import { useClinician } from '../ClinicianContext';
import { formatDate, formatFeatureValue } from '../utils';
import { Button } from '../../../components/ui/Button';
import { Card, CardHeader } from '../../../components/ui/Card';
import { PageHeader } from '../components/Layout';
import { PatientPage } from '../components/PatientPage';
import { applyScoreCard } from '../components/ScoreCard';
import { ErrorBanner, LoadingCard, ReasonPanel, RiskPill } from '../components/Shared';

export function PatientDetailPage() {
  const { patientId = "" } = useParams();
  const { clinicianId } = useClinician();
  const navigate = useNavigate();
  const [detail, setDetail] = useState<PatientDetail | null>(null);
  const [card, setCard] = useState<ScoreCard | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [isArchiving, setIsArchiving] = useState(false);
  const [restoreError, setRestoreError] = useState<ApiError | null>(null);

  useEffect(() => {
    let current = true;
    setDetail(null);
    clinicianApi
      .patient(clinicianId, patientId)
      .then((body) => current && setDetail(body))
      .catch((caught: ApiError) => current && setError(caught));
    modelApi.scoreCard().then((body) => current && setCard(body)).catch(() => undefined);
    return () => {
      current = false;
    };
  }, [clinicianId, patientId]);

  const name = detail ? detail.patient.display_name || detail.patient.patient_reference_id : "Patient";
  const isArchived = detail?.patient.case_status === "archived";
  const newAssessment = () => navigate(`/assessments/new?patient=${patientId}`);
  const setPatient = (patient: PatientDetail["patient"]) => setDetail((current) => (current ? { ...current, patient } : current));

  async function restore() {
    setRestoreError(null);
    try {
      setPatient(await clinicianApi.restorePatient(clinicianId, patientId));
    } catch (caught) {
      setRestoreError(caught as ApiError);
    }
  }
  const header = (
    <PageHeader
      title={name}
      subtitle={
        detail
          ? `${detail.patient.patient_reference_id}${detail.patient.date_of_birth ? ` · born ${formatDate(detail.patient.date_of_birth)}` : ""}`
          : undefined
      }
      crumbs={[{ label: "Patients", to: "/patients" }, { label: name }]}
      actions={
        !detail ? undefined : isArchived ? (
          <Button variant="secondary" onClick={restore}>
            <ArchiveRestore className="h-4 w-4" />
            Restore patient
          </Button>
        ) : (
          <>
            <Button onClick={newAssessment}>
              <ClipboardPlus className="h-4 w-4" />
              New assessment
            </Button>
            <Button variant="ghost" onClick={() => setIsArchiving(true)}>
              <Archive className="h-4 w-4" />
              Archive
            </Button>
          </>
        )
      }
    />
  );

  if (error) {
    return <>{header}<ErrorBanner message={error.message} details={error.details} /></>;
  }
  if (!detail) {
    return <>{header}<LoadingCard label="Loading patient…" /></>;
  }

  // Assessments entered in error stay in the history table but are left out of comparisons.
  const [latest, previous] = detail.assessments.filter((row) => !row.entered_in_error_at);
  return (
    <>
      {header}
      {restoreError ? <div className="mb-6"><ErrorBanner message={restoreError.message} details={restoreError.details} /></div> : null}
      {isArchived ? (
        <div className="mb-6 flex gap-3 rounded-2xl border border-slate-200 bg-slate-50 px-5 py-4 text-sm leading-6 text-slate-700">
          <Archive className="mt-0.5 h-5 w-5 shrink-0 text-slate-500" />
          <p>
            <span className="font-semibold">Archived{detail.patient.archived_at ? ` on ${formatDate(detail.patient.archived_at)}` : ""}</span>
            {detail.patient.archive_reason ? `: ${detail.patient.archive_reason}` : ""}. The record is kept; restore the patient to run new
            assessments or show them in your lists again.
          </p>
        </div>
      ) : null}
      {isArchiving ? (
        <ReasonPanel
          title="Archive this patient"
          description="The patient leaves your patient list, worklist and overview. Their record and assessments are kept, and you can restore them at any time."
          placeholder="e.g. Duplicate record, transferred to another clinic"
          confirmLabel="Archive patient"
          onCancel={() => setIsArchiving(false)}
          onConfirm={async (reason) => {
            setPatient(await clinicianApi.archivePatient(clinicianId, patientId, reason));
            setIsArchiving(false);
          }}
        />
      ) : null}
      <PatientPage detail={detail} onNewAssessment={isArchived ? undefined : newAssessment} onOpenAssessment={(resultId) => navigate(`/assessments/${resultId}`)}>
        {latest?.follow_up_on && !isArchived ? <FollowUpBanner latest={latest} onAssess={newAssessment} /> : null}
        {latest && previous ? <SinceLastVisit latest={latest} previous={previous} card={card} /> : null}
      </PatientPage>
    </>
  );
}

function FollowUpBanner({ latest, onAssess }: { latest: AssessmentListItem; onAssess: () => void }) {
  const days = Math.ceil((Date.parse(latest.follow_up_on as string) - Date.now()) / 86_400_000);
  const overdue = days < 0;
  return (
    <div className={`flex flex-col gap-3 rounded-[22px] border p-5 sm:flex-row sm:items-center sm:justify-between ${overdue ? "border-red-200 bg-red-50" : "border-amber-200 bg-amber-50"}`}>
      <p className={`flex items-center gap-2 text-sm font-semibold ${overdue ? "text-red-800" : "text-amber-800"}`}>
        <CalendarClock className="h-5 w-5" />
        Follow-up {overdue ? "was due" : "due"} {formatDate(latest.follow_up_on)}
        {overdue ? ` (${-days} days overdue)` : days === 0 ? " (today)" : ` (in ${days} days)`}
      </p>
      <Button variant="secondary" onClick={onAssess}>Start follow-up assessment</Button>
    </div>
  );
}

/** What changed between the two most recent assessments, and (with the score card) exactly why the score moved. */
function SinceLastVisit({ latest, previous, card }: { latest: AssessmentListItem; previous: AssessmentListItem; card: ScoreCard | null }) {
  const now = latest.input_features ?? {};
  const before = previous.input_features ?? {};
  const changed = (Object.keys(featureMeta) as FeatureKey[]).filter(
    (key) => now[key] !== undefined && before[key] !== undefined && now[key] !== before[key],
  );
  const change = latest.risk_score - previous.risk_score;
  const pointChange =
    latest.total_points !== null && latest.total_points !== undefined && previous.total_points !== null && previous.total_points !== undefined
      ? latest.total_points - previous.total_points
      : null;

  const cardNow = card ? applyScoreCard(card, now) : null;
  const cardBefore = card ? applyScoreCard(card, before) : null;
  const ruleChanges = cardNow && cardBefore
    ? cardNow.lines.filter((line, index) => line.applies !== cardBefore.lines[index].applies)
    : [];

  return (
    <Card className="p-6">
      <CardHeader
        title="Since last visit"
        subtitle={`${formatDate(previous.assessed_at)} → ${formatDate(latest.assessed_at)}`}
        action={<History className="h-5 w-5 text-slate-400" />}
      />
      <div className="mt-5 grid gap-6 lg:grid-cols-[260px_minmax(0,1fr)]">
        <div className="rounded-2xl bg-slate-50 p-5">
          <p className="text-xs font-bold uppercase text-slate-500">Risk</p>
          <div className="mt-3 flex items-center gap-3">
            <RiskPill level={previous.risk_level} score={previous.risk_score} points={previous.total_points} />
            <ArrowRight className="h-4 w-4 text-slate-400" />
            <RiskPill level={latest.risk_level} score={latest.risk_score} points={latest.total_points} />
          </div>
          {pointChange !== null ? (
            <p className={`mt-3 text-sm font-bold ${pointChange > 0 ? "text-red-600" : pointChange < 0 ? "text-emerald-600" : "text-slate-600"}`}>
              {pointChange === 0 ? "Same score" : `${pointChange > 0 ? "+" : ""}${pointChange} points`}
            </p>
          ) : (
            <p className={`mt-3 text-sm font-bold ${change > 0 ? "text-red-600" : change < 0 ? "text-emerald-600" : "text-slate-600"}`}>
              {change > 0 ? "+" : ""}{(change * 100).toFixed(1)} percentage points
            </p>
          )}
        </div>
        <div className="space-y-4">
          {ruleChanges.length ? (
            <div>
              <p className="text-sm font-semibold text-slate-700">Score card lines that changed</p>
              <ul className="mt-2 space-y-1.5 text-sm">
                {ruleChanges.map((line) => (
                  <li key={`${line.feature}-${line.threshold}`} className={line.applies ? "text-red-700" : "text-emerald-700"}>
                    {line.applies ? `+${line.points}` : `−${line.points}`} points: {line.applies ? "now" : "no longer"} {line.label.toLowerCase()}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          <div>
            <p className="text-sm font-semibold text-slate-700">Inputs that changed</p>
            {changed.length ? (
              <ul className="mt-2 grid gap-2 sm:grid-cols-2">
                {changed.map((key) => (
                  <li key={key} className="rounded-xl border border-slate-200 px-3 py-2 text-sm">
                    <span className="font-semibold text-slate-900">{featureMeta[key].label}:</span>{" "}
                    <span className="text-slate-600">{formatFeatureValue(key, before[key])} → {formatFeatureValue(key, now[key])}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-sm text-slate-500">No inputs changed between these visits.</p>
            )}
          </div>
        </div>
      </div>
    </Card>
  );
}
