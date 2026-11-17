import { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Check, ChevronRight, Search, UserPlus, Zap } from 'lucide-react';
import type { AssessmentRunResponse, PatientDetail, PatientListItem, ScoreCard } from '../types';
import { ApiError, clinicianApi, modelApi } from '../api';
import { useClinician } from '../ClinicianContext';
import { formatDate } from '../utils';
import { Card, CardHeader } from '../../../components/ui/Card';
import { PageHeader } from '../components/Layout';
import { AssessmentForm } from '../components/AssessmentForm';
import { QuickAssessmentForm } from '../components/QuickAssessmentForm';
import { ErrorBanner, LoadingCard, RiskPill } from '../components/Shared';

/**
 * /assessments/new                 step 1: choose who is being assessed
 * /assessments/new?patient=:id     step 2: inputs for that patient (pre-filled from their record)
 * /assessments/new?mode=quick      step 2: all inputs by hand, no patient
 * Running the assessment goes to /assessments/:id (step 3).
 */
export function NewAssessmentPage() {
  const { clinicianId } = useClinician();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const patientId = params.get("patient");
  const quick = params.get("mode") === "quick";
  const [scoreCard, setScoreCard] = useState<ScoreCard | null>(null);
  const [patient, setPatient] = useState<PatientDetail["patient"] | null>(null);

  useEffect(() => {
    modelApi.scoreCard().then(setScoreCard).catch(() => setScoreCard(null));
  }, []);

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

  const onCompleted = (result: AssessmentRunResponse) =>
    // The model agreement is returned with the run; pass it on so the result page shows it immediately.
    navigate(`/assessments/${result.result_id}`, { replace: true, state: { agreement: result.model_agreement } });

  const step = patientId || quick ? 2 : 1;
  const who = quick ? "Quick assessment" : patient ? patient.display_name || patient.patient_reference_id : null;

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
          <div className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-[22px] border border-slate-200 bg-white px-5 py-4 shadow-soft">
            <p className="text-sm text-slate-600">
              Assessing <strong className="text-slate-950">{who ?? "…"}</strong>
              {patient ? <span className="text-slate-500"> · {patient.patient_reference_id}</span> : null}
            </p>
            <button type="button" onClick={() => setParams({})} className="text-sm font-semibold text-cyan-700 hover:text-cyan-800">
              Change
            </button>
          </div>
          {quick ? (
            <QuickAssessmentForm clinicianId={clinicianId} scoreCard={scoreCard} onCompleted={onCompleted} onCancel={() => navigate(-1)} />
          ) : (
            <AssessmentForm
              key={patientId}
              clinicianId={clinicianId}
              patientCaseId={patientId as string}
              scoreCard={scoreCard}
              onCompleted={onCompleted}
              onCancel={() => navigate(-1)}
            />
          )}
        </>
      )}
    </>
  );
}

function Steps({ step }: { step: number }) {
  const steps = ["Patient", "Inputs", "Result & review"];
  return (
    <ol className="mb-6 flex flex-wrap items-center gap-2 text-sm">
      {steps.map((label, index) => {
        const number = index + 1;
        const done = number < step;
        const active = number === step;
        return (
          <li key={label} className="flex items-center gap-2">
            {index > 0 ? <ChevronRight className="h-4 w-4 text-slate-300" /> : null}
            <span
              className={`flex h-7 w-7 items-center justify-center rounded-full text-xs font-bold ${
                done ? "bg-emerald-500 text-white" : active ? "bg-cyan-600 text-white" : "bg-slate-200 text-slate-500"
              }`}
            >
              {done ? <Check className="h-4 w-4" /> : number}
            </span>
            <span className={active ? "font-bold text-slate-950" : "text-slate-500"}>{label}</span>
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
    <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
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
        <div className="mt-4 space-y-2">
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
              className="flex w-full items-center justify-between gap-3 rounded-2xl border border-slate-200 p-4 text-left transition hover:border-cyan-200 hover:bg-cyan-50/40"
            >
              <span className="min-w-0">
                <span className="block truncate font-semibold text-slate-900">{patient.display_name || patient.patient_reference_id}</span>
                <span className="block text-xs text-slate-500">
                  {patient.patient_reference_id}
                  {patient.latest_assessed_at ? ` · last assessed ${formatDate(patient.latest_assessed_at)}` : " · not assessed yet"}
                </span>
              </span>
              {patient.latest_risk_level ? <RiskPill level={patient.latest_risk_level} score={patient.latest_risk_score} points={patient.latest_total_points} /> : null}
            </button>
          ))}
        </div>
      </Card>

      <div className="space-y-4">
        <Link
          to="/patients/new?then=assess"
          className="flex items-start gap-4 rounded-[22px] border border-slate-200 bg-white p-5 shadow-soft transition hover:border-cyan-200"
        >
          <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-cyan-50 text-cyan-700"><UserPlus className="h-5 w-5" /></span>
          <span>
            <span className="block font-bold text-slate-950">New patient</span>

          </span>
        </Link>
        <button
          type="button"
          onClick={onQuick}
          className="flex w-full items-start gap-4 rounded-[22px] border border-slate-200 bg-white p-5 text-left shadow-soft transition hover:border-cyan-200"
        >
          <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-amber-50 text-amber-600"><Zap className="h-5 w-5" /></span>
          <span>
            <span className="block font-bold text-slate-950">Quick assessment</span>
            <span className="mt-1 block text-sm text-slate-500">Without a patient record</span>
          </span>
        </button>
      </div>
    </div>
  );
}
