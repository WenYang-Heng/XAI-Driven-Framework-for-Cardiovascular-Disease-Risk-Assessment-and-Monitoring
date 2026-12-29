import { useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { Users, X } from 'lucide-react';
import type { HistoryKey, Patient, PatientListItem } from '../types';
import { featureMeta, historyKeys } from '../constants';
import { ApiError, clinicianApi } from '../api';
import { formatDate, patientFacts, patientName } from '../utils';
import { Button } from '../../../components/ui/Button';
import { Card, CardHeader } from '../../../components/ui/Card';
import { DataTable, LinkRow, Segments } from '../../../components/workspace';
import { EmptyState, ErrorBanner, LoadingCard, ReviewStatusBadge, RiskPill, SearchBox, SelectField, TextField } from './Shared';

export function Patients({ clinicianId, onNewPatient }: { clinicianId: string; onNewPatient: () => void }) {
  const [query, setQuery] = useState("");
  const [showArchived, setShowArchived] = useState(false);
  const [patients, setPatients] = useState<PatientListItem[] | null>(null);
  const [error, setError] = useState<ApiError | null>(null);

  useEffect(() => {
    let current = true;
    // Debounce typing so every keystroke doesn't hit the API.
    const timer = window.setTimeout(() => {
      clinicianApi
        .listPatients(clinicianId, query.trim() || undefined, showArchived)
        .then((items) => {
          if (current) {
            setPatients(items);
            setError(null);
          }
        })
        .catch((caught: ApiError) => current && setError(caught));
    }, 250);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [clinicianId, query, showArchived]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <Segments
          label="Which patients"
          value={showArchived ? "archived" : "active"}
          options={[{ value: "active", label: "Active" }, { value: "archived", label: "Archived" }]}
          onChange={(view) => {
            setPatients(null);
            setShowArchived(view === "archived");
          }}
        />
        <SearchBox label="Search by name or reference" value={query} onChange={setQuery} />
      </div>

      {error ? <ErrorBanner message={error.message} details={error.details} /> : null}
      {!patients && !error ? <LoadingCard label="Loading patients…" /> : null}
      {patients && !patients.length ? (
        <EmptyState
          icon={Users}
          title={query ? "No matching patients" : showArchived ? "No archived patients" : "No patients yet"}
          description={
            query
              ? "Try a different name or reference."
              : showArchived
                ? "Patients you archive are kept here and can be restored."
                : "Add your first patient to start assessing their 10-year CVD risk."
          }
          actionLabel={query || showArchived ? undefined : "New patient"}
          onAction={query || showArchived ? undefined : onNewPatient}
        />
      ) : null}

      {patients?.length ? (
        <DataTable label="Patients" head={["Patient", "Latest risk", "Last assessed", "Review"]}>
          {patients.map((patient) => (
            <LinkRow key={patient.patient_case_id} to={`/patients/${patient.patient_case_id}`}>
              <td className="px-4 py-3.5">
                <Link to={`/patients/${patient.patient_case_id}`} className="font-semibold text-slate-950 hover:text-cyan-700 hover:underline">
                  {patientName(patient)}
                </Link>
                <span className="block text-xs text-slate-600">{patientFacts(patient)}</span>
              </td>
              <td className="px-4 py-3.5"><RiskPill level={patient.latest_risk_level} score={patient.latest_risk_score} safety={patient.latest_safety} /></td>
              <td className="px-4 py-3.5">{formatDate(patient.latest_assessed_at)}</td>
              <td className="px-4 py-3.5">
                {patient.latest_result_id ? <ReviewStatusBadge status={patient.latest_review_status} /> : "–"}
              </td>
            </LinkRow>
          ))}
        </DataTable>
      ) : null}
    </div>
  );
}

const yesNo: [string, string][] = [["1", "Yes"], ["0", "No"]];

export function NewPatientForm({
  clinicianId,
  onCancel,
  onCreated,
}: {
  clinicianId: string;
  onCancel: () => void;
  onCreated: (patient: Patient) => void;
}) {
  const [reference, setReference] = useState("");
  const [name, setName] = useState("");
  const [dob, setDob] = useState("");
  const [historySource, setHistorySource] = useState<"clinician" | "self_reported">("clinician");
  const [history, setHistory] = useState<Partial<Record<HistoryKey, string>>>({});
  const [error, setError] = useState<ApiError | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  const setField = (key: HistoryKey, value: string) =>
    setHistory((current) => ({
      ...current,
      [key]: value,
      // Non-smokers smoke zero cigarettes; keep the two fields consistent.
      ...(key === "current_smoker" && value === "0" ? { cigs_per_day: "0" } : {}),
    }));

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!dob || history.sex === undefined) {
      setError(new ApiError("Date of birth and sex are required."));
      return;
    }
    setIsSaving(true);
    setError(null);
    const numericHistory = Object.fromEntries(
      Object.entries(history)
        .filter(([, value]) => value !== "" && value !== undefined)
        .map(([key, value]) => [key, Number(value)]),
    ) as Partial<Record<HistoryKey, number>>;
    try {
      const patient = await clinicianApi.createPatient(clinicianId, {
        patient_reference_id: reference.trim() || undefined,
        display_name: name.trim() || undefined,
        date_of_birth: dob,
        history_source: historySource,
        ...numericHistory,
      });
      onCreated(patient);
    } catch (caught) {
      setError(caught as ApiError);
      setIsSaving(false);
    }
  }

  return (
    <Card className="p-6">
      <form onSubmit={submit}>
        <CardHeader
          title="Details"
          action={
            <Button type="button" variant="ghost" onClick={onCancel} aria-label="Close">
              <X className="h-4 w-4" />
            </Button>
          }
        />
        <div className="mt-6 grid gap-4 md:grid-cols-3">
          <TextField label="Name (optional)" value={name} onChange={setName} placeholder="Optional" />
          <TextField label="Patient reference (optional)" value={reference} onChange={setReference} placeholder="Auto-generated" />
          <TextField label="Date of birth" type="date" value={dob} onChange={setDob} />
        </div>

        <h3 className="mt-6 text-sm font-bold text-slate-900">Medical history</h3>
        <div className="mt-3 grid gap-4 md:grid-cols-4">
          <SelectField
            label="Sex"
            value={history.sex ?? ""}
            onChange={(value) => setField("sex", value)}
            options={[["1", "Male"], ["0", "Female"]]}
          />
          {historyKeys
            .filter((key) => key !== "sex" && key !== "cigs_per_day")
            .map((key) => (
              <SelectField
                key={key}
                label={featureMeta[key].label}
                value={history[key] ?? ""}
                onChange={(value) => setField(key, value)}
                options={yesNo}
              />
            ))}
          <TextField
            label="Cigarettes per day"
            type="number"
            value={history.cigs_per_day ?? ""}
            onChange={(value) => setField("cigs_per_day", value)}
            disabled={history.current_smoker === "0"}
          />
          <SelectField
            label="History reported by"
            value={historySource}
            onChange={(value) => setHistorySource(value as "clinician" | "self_reported")}
            options={[["clinician", "Clinician"], ["self_reported", "Patient (self-reported)"]]}
          />
        </div>

        {error ? <div className="mt-5"><ErrorBanner message={error.message} details={error.details} /></div> : null}

        <div className="mt-6 flex justify-end gap-3">
          <Button type="button" variant="secondary" onClick={onCancel}>Cancel</Button>
          <Button type="submit" disabled={isSaving}>{isSaving ? "Saving…" : "Create patient"}</Button>
        </div>
      </form>
    </Card>
  );
}
