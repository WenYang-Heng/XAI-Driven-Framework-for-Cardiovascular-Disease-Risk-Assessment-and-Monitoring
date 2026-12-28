import { useEffect, useId, useState } from "react";
import { Building2, MapPin, Stethoscope, UserRoundSearch, UserRoundX } from "lucide-react";
import { EmptyState } from "../../../../components/scheduling/EmptyState";
import { initials } from "../../../../components/scheduling/format";
import { Button } from "../../../../components/ui/Button";
import { Notice } from "../../../../components/ui/Notice";
import { SURFACE } from "../../../../components/ui/surface";
import { errorMessage, listCliniciansToChoose, type MyDoctor } from "../../../../lib/appointments/appointmentsService";
import { clinicAddress, clinicName, specialty } from "./doctorDetails";

type ClinicianOptionsProps = {
  clinicians: MyDoctor[];
  selectedId: string | null;
  onSelect: (doctorId: string) => void;
  disabled?: boolean;
};

/** One radio card per clinician. */
export function ClinicianOptions({ clinicians, selectedId, onSelect, disabled = false }: ClinicianOptionsProps) {
  const name = useId();
  return (
    <fieldset disabled={disabled} className="grid gap-3">
      <legend className="sr-only">Clinicians taking new patients</legend>
      {clinicians.map(({ doctor }) => {
        const selected = doctor.doctor_id === selectedId;
        const address = clinicAddress(doctor);
        return (
          <label
            key={doctor.doctor_id}
            className={`flex cursor-pointer items-start gap-4 rounded-[20px] border bg-white p-4 transition focus-within:ring-4 focus-within:ring-cyan-100 sm:p-5 ${
              selected ? "border-cyan-600 bg-cyan-50/50 ring-1 ring-cyan-600" : "border-slate-200 hover:border-cyan-200 hover:bg-cyan-50/40"
            }`}
          >
            <span
              aria-hidden="true"
              className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-cyan-50 font-bold text-cyan-800 ring-1 ring-cyan-200"
            >
              {initials(doctor.full_name)}
            </span>
            <span className="grid min-w-0 flex-1 gap-1.5 text-sm text-slate-600">
              <span className="break-words text-base font-semibold text-slate-950">{doctor.full_name}</span>
              {specialty(doctor) ? (
                <span className="flex items-start gap-2">
                  <Stethoscope aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
                  {specialty(doctor)}
                </span>
              ) : null}
              <span className="flex items-start gap-2">
                <Building2 aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
                {clinicName(doctor)}
              </span>
              {address ? (
                <span className="flex items-start gap-2">
                  <MapPin aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
                  {address}
                </span>
              ) : null}
            </span>
            <input
              type="radio"
              name={name}
              value={doctor.doctor_id}
              checked={selected}
              onChange={() => onSelect(doctor.doctor_id)}
              className="mt-1 h-5 w-5 shrink-0 accent-cyan-700"
            />
          </label>
        );
      })}
    </fieldset>
  );
}

type ChooseClinicianProps = {
  userId: string;
  /** Text of the button that takes the choice further. */
  actionLabel: string;
  onChoose: (clinician: MyDoctor) => void;
  busy?: boolean;
  error?: string | null;
};

/** Loads the clinicians taking new patients and lets a patient without a doctor pick one. Saves nothing itself. */
export function ChooseClinician({ userId, actionLabel, onChoose, busy = false, error = null }: ChooseClinicianProps) {
  const [clinicians, setClinicians] = useState<MyDoctor[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    listCliniciansToChoose(userId)
      .then((items) => {
        if (!active) return;
        setClinicians(items);
        setLoadError(null);
      })
      .catch((reason: unknown) => {
        if (active) setLoadError(errorMessage(reason, "We couldn't load the clinicians."));
      });
    return () => {
      active = false;
    };
  }, [userId, attempt]);

  if (loadError) {
    return (
      <Notice tone="danger" role="alert">
        {loadError}{" "}
        <button type="button" onClick={() => setAttempt((value) => value + 1)} className="font-semibold underline">
          Try again
        </button>
      </Notice>
    );
  }
  if (!clinicians) {
    return (
      <div role="status" className="grid gap-3">
        <span className="sr-only">Loading clinicians</span>
        {[0, 1].map((item) => (
          <div key={item} aria-hidden="true" className="h-28 animate-pulse rounded-[20px] bg-slate-100" />
        ))}
      </div>
    );
  }
  if (clinicians.length === 0) {
    return (
      <EmptyState icon={UserRoundX} title="No clinicians are taking new patients right now">
        Please check back later.
      </EmptyState>
    );
  }

  const selected = clinicians.find(({ doctor }) => doctor.doctor_id === selectedId);
  return (
    <div className="grid gap-5">
      <ClinicianOptions clinicians={clinicians} selectedId={selectedId} onSelect={setSelectedId} disabled={busy} />
      {error ? (
        <Notice tone="danger" role="alert">
          {error}
        </Notice>
      ) : null}
      <Button disabled={!selected || busy} onClick={() => selected && onChoose(selected)} className="w-full sm:w-auto sm:justify-self-end">
        {actionLabel}
      </Button>
    </div>
  );
}

/** Takes the doctor card's place until the patient has a doctor. */
export function NoDoctorCard({ onChoose }: { onChoose: () => void }) {
  return (
    <section aria-labelledby="no-doctor-title" className={`${SURFACE} grid justify-items-start gap-3 p-5 sm:p-6`}>
      <span aria-hidden="true" className="grid h-12 w-12 place-items-center rounded-2xl bg-cyan-50 text-cyan-700 ring-1 ring-cyan-100">
        <UserRoundSearch className="h-6 w-6" />
      </span>
      <h3 id="no-doctor-title" className="text-lg font-semibold text-slate-950">
        Choose your clinician
      </h3>
      <p className="text-sm leading-6 text-slate-600">
        Pick who you&apos;d like to see, then choose a time. They become your doctor in this app when you book.
      </p>
      <Button onClick={onChoose} className="mt-1 w-full">
        Choose a clinician
      </Button>
    </section>
  );
}
