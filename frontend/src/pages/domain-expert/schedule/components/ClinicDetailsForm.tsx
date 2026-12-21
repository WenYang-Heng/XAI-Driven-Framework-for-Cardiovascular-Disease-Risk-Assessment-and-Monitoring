import { useEffect, useState } from "react";
import { Button } from "../../../../components/ui/Button";
import { Notice } from "../../../../components/ui/Notice";
import {
  errorMessage,
  updateDoctorProfile,
  type DoctorProfile,
  type DoctorProfileInput,
} from "../../../../lib/appointments/appointmentsService";

type ClinicDetailsFormProps = {
  doctorUserId: string;
  initial: DoctorProfile;
  onSaved: () => void;
  onDirtyChange: (dirty: boolean) => void;
};

const field =
  "min-h-11 rounded-xl border border-slate-200 bg-white px-3 font-normal text-slate-950 focus:border-cyan-300 focus:outline-none focus:ring-4 focus:ring-cyan-100";

const toInput = ({ specialty, clinic_name, clinic_address, timezone, accepting_new_patients }: DoctorProfile): DoctorProfileInput => ({
  specialty,
  clinic_name,
  clinic_address,
  timezone,
  accepting_new_patients,
});

/** What patients see about the clinic, and whether new patients are assigned here. The time zone is shown, not edited:
 * changing it would shift every weekly hour. */
export function ClinicDetailsForm({ doctorUserId, initial, onSaved, onDirtyChange }: ClinicDetailsFormProps) {
  const [baseline, setBaseline] = useState(() => toInput(initial));
  const [draft, setDraft] = useState(baseline);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const dirty = JSON.stringify(draft) !== JSON.stringify(baseline);

  useEffect(() => onDirtyChange(dirty), [dirty, onDirtyChange]);

  const edit = (patch: Partial<DoctorProfileInput>) => {
    setDraft({ ...draft, ...patch });
    setSaved(false);
  };

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const next = toInput(await updateDoctorProfile(doctorUserId, draft));
      setBaseline(next);
      setDraft(next);
      setSaved(true);
      onSaved();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form
      className="grid gap-5"
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <div>
        <h3 className="font-semibold text-slate-950">Clinic details</h3>
        <p className="mt-1 text-sm leading-6 text-slate-500">Patients see these when they book and on their appointments.</p>
      </div>

      <label className="grid gap-2 text-sm font-semibold text-slate-700">
        Clinic name
        <input value={draft.clinic_name} maxLength={120} onChange={(event) => edit({ clinic_name: event.target.value })} className={field} placeholder="e.g. Heart Health Clinic" />
      </label>
      <label className="grid gap-2 text-sm font-semibold text-slate-700">
        Address
        <textarea
          value={draft.clinic_address}
          maxLength={300}
          rows={3}
          onChange={(event) => edit({ clinic_address: event.target.value })}
          className={`${field} py-2`}
          placeholder="Street, city, postcode"
        />
      </label>
      <label className="grid gap-2 text-sm font-semibold text-slate-700">
        Specialty
        <input value={draft.specialty} maxLength={80} onChange={(event) => edit({ specialty: event.target.value })} className={field} placeholder="e.g. Cardiology" />
      </label>

      <div className="grid gap-1 text-sm">
        <span className="font-semibold text-slate-700">Time zone</span>
        <span className="text-slate-950">{draft.timezone}</span>
        <span className="text-xs text-slate-500">Weekly hours and time off use this time zone.</span>
      </div>

      <label className="flex items-start gap-3 rounded-2xl border border-slate-200 p-4 text-sm">
        <input
          type="checkbox"
          checked={draft.accepting_new_patients}
          onChange={(event) => edit({ accepting_new_patients: event.target.checked })}
          className="mt-0.5 h-5 w-5 accent-cyan-600"
        />
        <span>
          <span className="block font-semibold text-slate-950">Accepting new patients</span>
          <span className="block text-slate-500">
            Patients without a doctor are assigned to you when they first book. Your current patients are not affected.
          </span>
        </span>
      </label>

      <div aria-live="polite">
        {error ? <Notice tone="danger">{error}</Notice> : null}
        {saved ? <Notice tone="success">Clinic details saved.</Notice> : null}
      </div>

      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={busy || !dirty}>
          {busy ? "Saving…" : "Save clinic details"}
        </Button>
        <Button type="button" variant="secondary" onClick={() => setDraft(baseline)} disabled={busy || !dirty}>
          Discard changes
        </Button>
      </div>
    </form>
  );
}
