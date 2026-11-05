import { Button } from "../../../../components/ui/Button";
import { Card } from "../../../../components/ui/Card";
import { Notice } from "../../../../components/ui/Notice";
import { formatLongDate, formatTimeRange } from "../../../../components/scheduling/format";
import { MODE_META } from "../../../../components/scheduling/labels";
import type { Appointment, MyDoctor, Slot } from "../../../../lib/appointments/appointmentsService";
import type { VisitDetails } from "./visitDetails";

type ConfirmStepProps = {
  myDoctor: MyDoctor;
  details: VisitDetails;
  slot: Slot;
  original?: Appointment;
  submitting: boolean;
  error: string | null;
  onBack: () => void;
  onConfirm: () => void;
};

export function ConfirmStep({ myDoctor, details, slot, original, submitting, error, onBack, onConfirm }: ConfirmStepProps) {
  const { doctor, policy } = myDoctor;
  const items = [
    { label: original ? "New date" : "Date", value: formatLongDate(slot.starts_at) },
    { label: "Time", value: `${formatTimeRange(slot.starts_at, slot.ends_at)} (${policy.slot_minutes} min)` },
    { label: "Doctor", value: `${doctor.full_name}, ${doctor.specialty}` },
    {
      label: "Where",
      value: details.mode === "video" ? "Video call" : `${doctor.clinic_name}, ${doctor.clinic_address}`,
    },
    { label: "Visit type", value: MODE_META[details.mode].label },
    { label: "Reason", value: details.reason.trim() },
    ...(details.patient_notes.trim() ? [{ label: "Your notes", value: details.patient_notes.trim() }] : []),
  ];

  return (
    <Card className="grid gap-6 p-5 sm:p-6">
      <dl className="grid gap-4 sm:grid-cols-2">
        {items.map((item) => (
          <div key={item.label} className="grid gap-1">
            <dt className="text-xs font-semibold uppercase tracking-wide text-slate-400">{item.label}</dt>
            <dd className="break-words text-sm font-medium text-slate-800">{item.value}</dd>
          </div>
        ))}
      </dl>

      <Notice>
        {original
          ? "Your current booking will be released once the new time is confirmed."
          : `You can reschedule or cancel online up to ${policy.cancel_cutoff_hours} hours before the session.`}
      </Notice>

      <div aria-live="assertive">{error ? <Notice tone="danger">{error}</Notice> : null}</div>

      <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <Button variant="secondary" onClick={onBack} disabled={submitting}>
          Change time
        </Button>
        <Button onClick={onConfirm} disabled={submitting}>
          {submitting ? "Confirming…" : original ? "Confirm new time" : "Confirm booking"}
        </Button>
      </div>
    </Card>
  );
}
