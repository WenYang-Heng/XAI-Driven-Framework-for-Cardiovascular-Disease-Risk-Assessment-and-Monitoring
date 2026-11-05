import { useState, type ReactNode } from "react";
import { Badge } from "../../../../components/ui/Badge";
import { Button } from "../../../../components/ui/Button";
import { Dialog } from "../../../../components/ui/Dialog";
import { Notice } from "../../../../components/ui/Notice";
import { formatLongDate, formatTimeRange } from "../../../../components/scheduling/format";
import { MODE_META, RISK_META, STATUS_META } from "../../../../components/scheduling/labels";
import {
  errorMessage,
  type AppointmentUpdate,
  type ScheduleAppointment,
} from "../../../../lib/appointments/appointmentsService";

type AppointmentDrawerProps = {
  appointment: ScheduleAppointment | null;
  onClose: () => void;
  onUpdate: (appointment: ScheduleAppointment, update: AppointmentUpdate) => Promise<void>;
};

function Detail({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-1">
      <dt className="text-xs font-semibold uppercase tracking-wide text-slate-400">{label}</dt>
      <dd className="break-words text-sm text-slate-800">{children}</dd>
    </div>
  );
}

export function AppointmentDrawer({ appointment, onClose, onUpdate }: AppointmentDrawerProps) {
  return (
    <Dialog
      open={appointment !== null}
      onClose={onClose}
      placement="right"
      title={appointment?.patient_name ?? "Appointment"}
      description={appointment ? `${formatLongDate(appointment.starts_at)}, ${formatTimeRange(appointment.starts_at, appointment.ends_at)}` : undefined}
    >
      {appointment ? <DrawerBody key={appointment.appointment_id} appointment={appointment} onUpdate={onUpdate} /> : null}
    </Dialog>
  );
}

function DrawerBody({ appointment, onUpdate }: { appointment: ScheduleAppointment; onUpdate: AppointmentDrawerProps["onUpdate"] }) {
  const [notes, setNotes] = useState(appointment.doctor_notes ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const status = STATUS_META[appointment.status];
  const isScheduled = appointment.status === "scheduled";

  const run = async (update: AppointmentUpdate) => {
    setBusy(true);
    setError(null);
    try {
      await onUpdate(appointment, update);
      setConfirmCancel(false);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap gap-2">
        <Badge tone={status.tone}>{status.label}</Badge>
        {appointment.risk_level ? (
          <Badge tone={RISK_META[appointment.risk_level].tone}>{RISK_META[appointment.risk_level].label} (latest)</Badge>
        ) : (
          <Badge tone="slate">Risk not assessed</Badge>
        )}
      </div>

      <dl className="grid gap-4">
        <Detail label="Visit type">{MODE_META[appointment.mode].label}</Detail>
        <Detail label="Reason">{appointment.reason}</Detail>
        {appointment.patient_notes ? <Detail label="Patient notes">{appointment.patient_notes}</Detail> : null}
        {appointment.cancel_reason ? <Detail label="Cancellation note">{appointment.cancel_reason}</Detail> : null}
      </dl>

      {isScheduled ? (
        <div className="grid gap-2">
          <p className="text-sm font-semibold text-slate-700">Update status</p>
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => run({ status: "completed" })} disabled={busy}>
              Mark completed
            </Button>
            <Button variant="secondary" onClick={() => run({ status: "no_show" })} disabled={busy}>
              Mark no-show
            </Button>
            <Button variant="ghost" onClick={() => setConfirmCancel(true)} disabled={busy} className="text-red-600! hover:bg-red-50!">
              Cancel session
            </Button>
          </div>
          {confirmCancel ? (
            <Notice tone="warning" className="grid gap-3">
              <span>Cancel this session? The patient will see it as cancelled by the clinic.</span>
              <span className="flex flex-wrap gap-2">
                <Button onClick={() => run({ status: "cancelled" })} disabled={busy} className="bg-red-600! hover:bg-red-700!">
                  Yes, cancel session
                </Button>
                <Button variant="secondary" onClick={() => setConfirmCancel(false)} disabled={busy}>
                  Keep it
                </Button>
              </span>
            </Notice>
          ) : null}
        </div>
      ) : null}

      <label className="grid gap-2 text-sm font-semibold text-slate-700">
        Doctor notes
        <textarea
          value={notes}
          onChange={(event) => setNotes(event.target.value)}
          rows={5}
          maxLength={2000}
          className="rounded-2xl border border-slate-200 px-4 py-3 font-normal text-slate-950 focus:border-cyan-300 focus:outline-none focus:ring-4 focus:ring-cyan-100"
          placeholder="Notes for this session (not shown on the patient's appointments page)"
        />
      </label>
      <Button
        variant="secondary"
        className="justify-self-start"
        onClick={() => run({ doctor_notes: notes })}
        disabled={busy || notes === (appointment.doctor_notes ?? "")}
      >
        Save notes
      </Button>

      <div aria-live="assertive">{error ? <Notice tone="danger">{error}</Notice> : null}</div>
    </div>
  );
}
