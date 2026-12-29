import { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Check, ChevronRight, Search, UserPlus, Zap } from 'lucide-react';
import type { AssessmentRunResponse, FeatureKey, PatientDetail, PatientListItem } from '../types';
import { ApiError, clinicianApi } from '../api';
import { useClinician } from '../ClinicianContext';
import { formatDate, patientFacts, patientName } from '../utils';
import { Card, CardHeader } from '../../../components/ui/Card';
import { PageHeader } from '../../../components/workspace';
import { AssessmentForm } from '../components/AssessmentForm';
import { QuickAssessmentForm } from '../components/QuickAssessmentForm';
import { ErrorBanner, LoadingCard, RiskPill } from '../components/Shared';

/**
 * /assessments/new                 step 1: choose who is being assessed
 * /assessments/new?patient=:id     step 2: inputs for that patient (pre-filled from their record)
 * /assessments/new?mode=quick      step 2: every input by hand, no patient
 * Running the assessment goes to /assessments/:id (step 3).
 */
export function NewAssessmentPage() {
  const { clinicianId } = useClinician();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const patientId = params.get("patient");
  const quick = params.get("mode") === "quick";
  const [patient, setPatient] = useState<PatientDetail["patient"] | null>(null);

  useEffect(() => {
    let current = true;
    setPatient(null);
    if (patientId) {
      clinicianApi.patient(clinicianId, patientId).then((body) => current && setPatient(body.patient)).catch(() => undefined);
    }
    return () => {
      current = false;
    };
  }, [clinicianId, patientId]);

  const onCompleted = (result: AssessmentRunResponse) => navigate(`/assessments/${result.result_id}`, { replace: true });

  const step = patientId || quick ? 2 : 1;
  const who = quick ? "someone without a patient record" : patient ? patientName(patient) : null;

  return (
    <>
      <PageHeader
        title="New assessment"
        crumbs={[{ label: "Assessments", to: "/assessments" }, { label: "New" }]}
      />
      <Steps step={step} />

      {step === 1 ? (
        <ChoosePatient
          clinicianId={clinicianId}
          onPick={(id) => setParams({ patient: id })}
          onQuick={() => setParams({ mode: "quick" })}
        />
      ) : (
        <>
          <div className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-5 py-3">
            <p className="text-sm text-slate-600">
              Assessing <strong className="text-slate-950">{who ?? "…"}</strong>
              {patient ? <span className="block">{patientFacts(patient)}</span> : null}
            </p>
            <button type="button" onClick={() => setParams({})} className="text-sm font-semibold text-cyan-700 hover:text-cyan-800">
              Change
            </button>
          </div>
          {quick ? (
            <QuickAssessment clinicianId={clinicianId} onCompleted={onCompleted} onCancel={() => navigate(-1)} />
          ) : (
            <AssessmentForm
              key={patientId}
              clinicianId={clinicianId}
              patientCaseId={patientId as string}
              onCompleted={onCompleted}
              onCancel={() => navigate(-1)}
            />
          )}
        </>
      )}
    </>
  );
}

function QuickAssessment({ clinicianId, ...actions }: { clinicianId: string; onCompleted: (result: AssessmentRunResponse) => void; onCancel: () => void }) {
  const [inputs, setInputs] = useState<FeatureKey[] | null>(null);
  const [error, setError] = useState<ApiError | null>(null);

  useEffect(() => {
    let current = true;
    clinicianApi
      .assessmentInputs(clinicianId)
      .then((keys) => current && setInputs(keys))
      .catch((caught: ApiError) => current && setError(caught));
    return () => {
      current = false;
    };
  }, [clinicianId]);

  if (error) {
    return <ErrorBanner message={error.message} details={error.details} />;
  }
  return inputs ? <QuickAssessmentForm clinicianId={clinicianId} inputs={inputs} {...actions} /> : <LoadingCard label="Loading the form…" />;
}

function Steps({ step }: { step: number }) {
  const steps = ["Patient", "Inputs", "Result and review"];
  return (
    <ol aria-label="Steps" className="mb-6 flex flex-wrap items-center gap-2 text-sm">
      {steps.map((label, index) => {
        const number = index + 1;
        const done = number < step;
        const active = number === step;
        return (
          <li key={label} aria-current={active ? "step" : undefined} className="flex items-center gap-2">
            {index > 0 ? <ChevronRight className="h-4 w-4 text-slate-300" /> : null}
            <span
              className={`flex h-7 w-7 items-center justify-center rounded-full text-xs font-bold ${
                done ? "bg-emerald-500 text-white" : active ? "bg-cyan-600 text-white" : "bg-slate-200 text-slate-500"
              }`}
            >
              {done ? <Check className="h-4 w-4" /> : number}
            </span>
            <span className={active ? "font-bold text-slate-950" : "text-slate-600"}>{label}</span>
          </li>
        );
      })}
    </ol>
  );
}

function ChoosePatient({ clinicianId, onPick, onQuick }: { clinicianId: string; onPick: (id: string) => void; onQuick: () => void }) {
  const [query, setQuery] = useState("");
  const [patients, setPatients] = useState<PatientListItem[] | null>(null);
  const [error, setError] = useState<ApiError | null>(null);

  useEffect(() => {
    let current = true;
    const timer = window.setTimeout(() => {
      clinicianApi
        .listPatients(clinicianId, query.trim() || undefined)
        .then((items) => current && setPatients(items))
        .catch((caught: ApiError) => current && setError(caught));
    }, 200);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [clinicianId, query]);

  return (
    <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_320px] items-start">
      <Card className="p-6">
        <CardHeader title="Select patient" />
        <label className="mt-5 flex min-h-12 items-center gap-3 rounded-2xl border border-slate-200 px-4 focus-within:border-cyan-400 focus-within:ring-4 focus-within:ring-cyan-100">
          <Search className="h-4 w-4 text-slate-400" />
          <input
            autoFocus
            className="w-full bg-transparent text-sm outline-none"
            placeholder="Search by name or patient reference"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>
        <div className="mt-3 divide-y divide-slate-100">
          {error ? <ErrorBanner message={error.message} details={error.details} /> : null}
          {!patients && !error ? <LoadingCard label="Loading patients…" /> : null}
          {patients && !patients.length ? (
            <p className="rounded-2xl bg-slate-50 p-4 text-sm text-slate-600">{query ? "No matches." : "No patients yet."}</p>
          ) : null}
          {patients?.map((patient) => (
            <button
              key={patient.patient_case_id}
              type="button"
              onClick={() => onPick(patient.patient_case_id)}
              className="-mx-3 flex w-[calc(100%+1.5rem)] items-center justify-between gap-3 rounded-lg px-3 py-3 text-left transition hover:bg-cyan-50/60 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
            >
              <span className="min-w-0">
                <span className="block truncate font-semibold text-slate-950">{patientName(patient)}</span>
                <span className="block text-sm text-slate-600">
                  {[patientFacts(patient), patient.latest_assessed_at ? `Last assessed ${formatDate(patient.latest_assessed_at)}` : "Not assessed yet"].filter(Boolean).join(". ")}
                </span>
              </span>
              {patient.latest_risk_level ? <RiskPill level={patient.latest_risk_level} score={patient.latest_risk_score} safety={patient.latest_safety} /> : null}
            </button>
          ))}
        </div>
      </Card>

      <div className="space-y-4">
        <Link
          to="/patients/new?then=assess"
          className="flex items-start gap-4 rounded-[var(--card-radius)] border border-slate-200 bg-white p-5 transition hover:border-cyan-200"
        >
          <span className="mt-0.5 text-cyan-700"><UserPlus className="h-5 w-5" aria-hidden="true" /></span>
          <span>
            <span className="block font-semibold text-slate-950">New patient</span>
            <span className="mt-1 block text-sm text-slate-600">Create the record, then assess them</span>
          </span>
        </Link>
        <button
          type="button"
          onClick={onQuick}
          className="flex w-full items-start gap-4 rounded-[var(--card-radius)] border border-slate-200 bg-white p-5 text-left transition hover:border-cyan-200"
        >
          <span className="mt-0.5 text-cyan-700"><Zap className="h-5 w-5" aria-hidden="true" /></span>
          <span>
            <span className="block font-semibold text-slate-950">Quick assessment</span>
            <span className="mt-1 block text-sm text-slate-600">Without a patient record. You can link one later</span>
          </span>
        </button>
      </div>
    </div>
  );
}
