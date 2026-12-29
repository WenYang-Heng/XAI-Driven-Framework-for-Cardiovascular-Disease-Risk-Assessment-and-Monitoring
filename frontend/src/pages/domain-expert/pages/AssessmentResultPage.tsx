import { useEffect, useState } from 'react';
import { Link, useLocation, useParams } from 'react-router-dom';
import { Ban, Link2, PenLine, Printer, Search } from 'lucide-react';
import type { AssessmentDetail, EstimateContext, ModelAgreement, PatientListItem } from '../types';
import { modelLabels } from '../constants';
import { ApiError, clinicianApi } from '../api';
import { useClinician } from '../ClinicianContext';
import { formatDate } from '../utils';
import { Badge } from '../../../components/ui/Badge';
import { Button } from '../../../components/ui/Button';
import { Card, CardHeader } from '../../../components/ui/Card';
import { PageHeader, type Crumb } from '../../../components/workspace';
import { ClinicalReview } from '../components/ClinicalReview';
import { REVIEW_SECTION_ID } from '../components/result/reviewSection';
import { ErrorBanner, LoadingCard, ReasonPanel, ReviewStatusBadge } from '../components/Shared';

/** /assessments/:assessmentId — the result, its explanations and the clinician's review. */
export function AssessmentResultPage() {
  const { assessmentId = "" } = useParams();
  const { clinicianId } = useClinician();
  // Discard model tabs, reviews, agreement scores and the comparison before rendering another assessment.
  return <AssessmentResult key={`${clinicianId}:${assessmentId}`} clinicianId={clinicianId} assessmentId={assessmentId} />;
}

function AssessmentResult({ clinicianId, assessmentId }: { clinicianId: string; assessmentId: string }) {
  const location = useLocation();
  const passedAgreement = (location.state as { agreement?: ModelAgreement } | null)?.agreement ?? null;
  const [assessment, setAssessment] = useState<AssessmentDetail | null>(null);
  const [agreement, setAgreement] = useState<ModelAgreement | null>(passedAgreement);
  const [context, setContext] = useState<EstimateContext | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [isLinking, setIsLinking] = useState(false);
  const [isMarking, setIsMarking] = useState(false);

  useEffect(() => {
    let current = true;
    setAssessment(null);
    setAgreement(passedAgreement);
    setContext(null);
    setError(null);
    clinicianApi
      .assessment(clinicianId, assessmentId)
      .then((body) => current && setAssessment(body))
      .catch((caught: ApiError) => current && setError(caught));
    clinicianApi
      .context(clinicianId, assessmentId)
      .then((body) => current && setContext(body))
      .catch(() => current && setContext({ available: false, reason: "unavailable", peers: null, model_range: null, track_record: null }));
    if (!passedAgreement) {
      clinicianApi.agreement(clinicianId, assessmentId).then((body) => current && setAgreement(body)).catch(() => undefined);
    }
    return () => {
      current = false;
    };
  }, [clinicianId, assessmentId, passedAgreement]);

  const patient = assessment?.patient ?? null;
  const name = patient ? patient.display_name || patient.patient_reference_id : "Quick assessment";
  const crumbs: Crumb[] = patient
    ? [{ label: "Patients", to: "/patients" }, { label: name, to: `/patients/${patient.patient_case_id}` }, { label: assessment ? formatDate(assessment.assessed_at) : "Assessment" }]
    : [{ label: "Assessments", to: "/assessments" }, { label: assessment ? formatDate(assessment.assessed_at) : "Assessment" }];

  const header = (
    <PageHeader
      title={assessment ? name : "Assessment"}
      subtitle={
        assessment ? (
          <span className="flex flex-wrap items-center gap-2">
            <span>
              Assessed {formatDate(assessment.assessed_at)}
              {assessment.visit_label ? ` (${assessment.visit_label})` : ""} with the {modelLabels[assessment.model_name]}
            </span>
            {assessment.entered_in_error_at ? (
              <Badge tone="red">Entered in error</Badge>
            ) : (
              <ReviewStatusBadge status={assessment.my_review?.review_status ?? "unreviewed"} />
            )}
            {!patient ? <Badge tone="amber">No patient</Badge> : null}
          </span>
        ) : undefined
      }
      crumbs={crumbs}
      actions={
        assessment ? (
          <>
            {!patient ? (
              <Button variant="secondary" onClick={() => setIsLinking(true)}>
                <Link2 className="h-4 w-4" />
                Link to patient
              </Button>
            ) : null}
            <Button variant="secondary" onClick={() => window.print()}>
              <Printer className="h-4 w-4" />
              Print report
            </Button>
            {!assessment.entered_in_error_at && assessment.my_review?.review_status !== "signed_off" ? (
              // Scrolls without changing the address: a new address would load the result again.
              <Button onClick={() => document.getElementById(REVIEW_SECTION_ID)?.scrollIntoView()}>
                <PenLine className="h-4 w-4" aria-hidden="true" />
                {assessment.my_review ? "Finish your review" : "Go to your review"}
              </Button>
            ) : null}
          </>
        ) : undefined
      }
    />
  );

  if (error) {
    return <>{header}<ErrorBanner message={error.message} details={error.details} /></>;
  }
  if (!assessment) {
    return <>{header}<LoadingCard label="Loading assessment…" /></>;
  }

  return (
    <>
      {header}
      {assessment.entered_in_error_at ? (
        <div className="mb-6 flex gap-3 rounded-2xl border border-red-200 bg-red-50 px-5 py-4 text-sm leading-6 text-red-800">
          <Ban className="mt-0.5 h-5 w-5 shrink-0" />
          <div>
            <p className="font-semibold">Entered in error on {formatDate(assessment.entered_in_error_at)}: {assessment.entered_in_error_reason}</p>
            <p>
              Kept in the patient record for audit. It is not used in the worklist, the risk trend or the next pre-fill,
              and it can no longer be reviewed. Run a new assessment with the correct values.
            </p>
          </div>
        </div>
      ) : null}
      {isLinking ? (
        <LinkPatientPanel
          clinicianId={clinicianId}
          resultId={assessment.result_id}
          onCancel={() => setIsLinking(false)}
          onLinked={(updated) => {
            setAssessment(updated);
            setIsLinking(false);
          }}
        />
      ) : null}
      <ClinicalReview clinicianId={clinicianId} assessment={assessment} agreement={agreement} context={context} onAssessmentChange={setAssessment} />
      {isMarking ? (
        <ReasonPanel
          title="Mark this assessment as entered in error"
          description="Use this for a mistake, such as a wrong reading or the wrong patient. The assessment stays in the record, struck through; nothing is deleted."
          placeholder="e.g. Systolic BP typed as 190 instead of 130"
          confirmLabel="Mark as entered in error"
          onCancel={() => setIsMarking(false)}
          onConfirm={async (reason) => {
            setAssessment(await clinicianApi.markEnteredInError(clinicianId, assessment.result_id, reason));
            setIsMarking(false);
          }}
        />
      ) : !assessment.entered_in_error_at ? (
        <p className="mt-6 flex flex-wrap items-center gap-x-2 text-sm text-slate-600 print:hidden">
          Wrong reading or wrong patient?
          <button type="button" className="min-h-11 font-semibold text-slate-800 underline underline-offset-2 hover:text-red-700" onClick={() => setIsMarking(true)}>
            Mark as entered in error
          </button>
        </p>
      ) : null}
    </>
  );
}

function LinkPatientPanel({
  clinicianId,
  resultId,
  onCancel,
  onLinked,
}: {
  clinicianId: string;
  resultId: string;
  onCancel: () => void;
  onLinked: (assessment: AssessmentDetail) => void;
}) {
  const [query, setQuery] = useState("");
  const [patients, setPatients] = useState<PatientListItem[]>([]);
  const [error, setError] = useState<ApiError | null>(null);

  useEffect(() => {
    let current = true;
    const timer = window.setTimeout(() => {
      clinicianApi.listPatients(clinicianId, query.trim() || undefined).then((items) => current && setPatients(items)).catch(() => undefined);
    }, 200);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [clinicianId, query]);

  async function link(patientCaseId: string) {
    setError(null);
    try {
      onLinked(await clinicianApi.linkAssessment(clinicianId, resultId, patientCaseId));
    } catch (caught) {
      setError(caught as ApiError);
    }
  }

  return (
    <Card className="mb-6 p-6 print:hidden">
      <CardHeader
        title="Link to a patient"
        subtitle="The assessment will appear in the patient's history and risk trend."
        action={<Button variant="ghost" onClick={onCancel}>Cancel</Button>}
      />
      <label className="mt-5 flex min-h-11 items-center gap-3 rounded-2xl border border-slate-200 px-4 focus-within:border-cyan-400">
        <Search className="h-4 w-4 text-slate-400" />
        <input autoFocus className="w-full bg-transparent text-sm outline-none" placeholder="Search patients" value={query} onChange={(event) => setQuery(event.target.value)} />
      </label>
      <div className="mt-3 max-h-72 space-y-2 overflow-y-auto">
        {patients.map((patient) => (
          <button
            key={patient.patient_case_id}
            type="button"
            onClick={() => link(patient.patient_case_id)}
            className="flex w-full items-center justify-between rounded-2xl border border-slate-200 p-3 text-left text-sm hover:border-cyan-200 hover:bg-cyan-50/40"
          >
            <span className="font-semibold text-slate-900">{patient.display_name || patient.patient_reference_id}</span>
            <span className="text-xs text-slate-500">{patient.patient_reference_id}</span>
          </button>
        ))}
        {!patients.length ? (
          <p className="text-sm text-slate-500">
            No patients found. <Link to="/patients/new" className="font-semibold text-cyan-700">Create one</Link> first.
          </p>
        ) : null}
      </div>
      {error ? <div className="mt-4"><ErrorBanner message={error.message} details={error.details} /></div> : null}
    </Card>
  );
}
