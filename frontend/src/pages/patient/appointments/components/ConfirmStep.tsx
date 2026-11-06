import { CalendarCheck } from "lucide-react";
import { Button } from "../../../../components/ui/Button";
import { Card } from "../../../../components/ui/Card";
import { Notice } from "../../../../components/ui/Notice";
import { formatLongDate, formatTime } from "../../../../components/scheduling/format";
import type { Appointment, MyDoctor, Slot } from "../../../../lib/appointments/appointmentsService";
import { AppointmentSummary } from "./AppointmentSummary";
import type { VisitDetails } from "./visitDetails";

type ConfirmStepProps = {
  myDoctor: MyDoctor;
  details: VisitDetails;
  slot: Slot;
  original?: Appointment;
  submitting: boolean;
  error: string | null;
  onBack: () => void;
  onCancel: () => void;
  onConfirm: () => void;
};

/** Appointment-card style review: doctor header, details grid, actions in the footer. */
export function ConfirmStep({
  myDoctor,
  details,
  slot,
  original,
  submitting,
  error,
  onBack,
  onCancel,
  onConfirm,
}: ConfirmStepProps) {
  const { doctor, policy } = myDoctor;

  return (
    <Card className="w-full overflow-hidden">
      <AppointmentSummary
        doctor={doctor}
        mode={details.mode}
        startsAt={slot.starts_at}
        endsAt={slot.ends_at}
        durationMinutes={policy.slot_minutes}
        dateLabel={original ? "New date" : "Date"}
      >
        {original ? (
          <p className="mt-5 text-sm text-slate-500">
            Replaces{" "}
            <span className="line-through">
              {formatLongDate(original.starts_at)}, {formatTime(original.starts_at)}
            </span>
            . Your current booking is released once the new time is confirmed.
          </p>
        ) : (
          <p className="mt-5 text-sm text-slate-500">
            You can reschedule or cancel online up to {policy.cancel_cutoff_hours} hours before the session.
          </p>
        )}

        <div aria-live="assertive">{error ? <Notice tone="danger" className="mt-4">{error}</Notice> : null}</div>
      </AppointmentSummary>

      <div className="flex flex-col gap-2 p-5 sm:flex-row sm:items-center sm:gap-3 sm:p-6">
        <Button onClick={onConfirm} disabled={submitting} className="gap-2">
          <CalendarCheck aria-hidden="true" className="h-4 w-4" />
          {submitting ? "Confirming…" : original ? "Confirm new time" : "Confirm booking"}
        </Button>
        <Button variant="secondary" onClick={onBack} disabled={submitting}>
          Change time
        </Button>
        <button
          type="button"
          onClick={onCancel}
          disabled={submitting}
          className="min-h-11 rounded-2xl px-4 text-sm font-semibold text-red-700 transition hover:bg-red-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-red-100 disabled:opacity-50"
        >
          {original ? "Keep current booking" : "Cancel"}
        </button>
      </div>
    </Card>
  );
}
