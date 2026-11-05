import { useState } from "react";
import { Button } from "../../../../components/ui/Button";
import { Dialog } from "../../../../components/ui/Dialog";
import { Notice } from "../../../../components/ui/Notice";
import { formatLongDate, formatTimeRange } from "../../../../components/scheduling/format";
import { errorMessage, type Appointment } from "../../../../lib/appointments/appointmentsService";

type CancelDialogProps = {
  appointment: Appointment | null;
  onClose: () => void;
  onConfirm: (appointment: Appointment, reason: string) => Promise<void>;
};

export function CancelDialog({ appointment, onClose, onConfirm }: CancelDialogProps) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const close = () => {
    setReason("");
    setError(null);
    onClose();
  };

  const submit = async () => {
    if (!appointment) return;
    setSubmitting(true);
    setError(null);
    try {
      await onConfirm(appointment, reason);
      setReason("");
    } catch (reasonError) {
      setError(errorMessage(reasonError));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog
      open={appointment !== null}
      onClose={close}
      title="Cancel this appointment?"
      description={
        appointment
          ? `${formatLongDate(appointment.starts_at)}, ${formatTimeRange(appointment.starts_at, appointment.ends_at)}`
          : undefined
      }
    >
      <label className="grid gap-2 text-sm font-semibold text-slate-700">
        Reason (optional)
        <textarea
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          maxLength={300}
          rows={3}
          className="rounded-2xl border border-slate-200 px-4 py-3 font-normal text-slate-950 focus:border-cyan-300 focus:outline-none focus:ring-4 focus:ring-cyan-100"
          placeholder="e.g. I'm travelling that week"
        />
      </label>

      <div aria-live="assertive">
        {error ? (
          <Notice tone="danger" className="mt-4">
            {error}
          </Notice>
        ) : null}
      </div>

      <div className="mt-6 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <Button variant="secondary" onClick={close}>
          Keep appointment
        </Button>
        <Button onClick={submit} disabled={submitting} className="bg-red-600! shadow-red-600/20! hover:bg-red-700!">
          {submitting ? "Cancelling…" : "Cancel appointment"}
        </Button>
      </div>
    </Dialog>
  );
}
