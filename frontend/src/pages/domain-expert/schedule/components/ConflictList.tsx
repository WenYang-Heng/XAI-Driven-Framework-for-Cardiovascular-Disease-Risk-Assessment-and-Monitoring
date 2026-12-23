import { Button } from "../../../../components/ui/Button";
import { Notice } from "../../../../components/ui/Notice";
import { formatShortDate, formatTime } from "../../../../components/scheduling/format";
import type { ScheduleAppointment } from "../../../../lib/appointments/appointmentsService";

type ConflictListProps = {
  conflicts: ScheduleAppointment[];
  busy: boolean;
  confirmLabel: string;
  onConfirm: () => void;
  onCancel: () => void;
};

/** Booked sessions a change would leave outside working hours. They are never moved automatically. */
export function ConflictList({ conflicts, busy, confirmLabel, onConfirm, onCancel }: ConflictListProps) {
  return (
    <Notice tone="warning" role="alert" className="grid gap-3">
      <p className="font-semibold">
        {conflicts.length} booked session{conflicts.length === 1 ? "" : "s"} would fall outside your hours
      </p>
      <p>These sessions stay booked. Contact the patients if they need to move.</p>
      <ul className="grid gap-1">
        {conflicts.map((item) => (
          <li key={item.appointment_id}>
            {formatShortDate(item.starts_at)}, {formatTime(item.starts_at)} — {item.patient_name}
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap gap-2">
        <Button onClick={onConfirm} disabled={busy}>
          {confirmLabel}
        </Button>
        <Button variant="secondary" onClick={onCancel} disabled={busy}>
          Go back
        </Button>
      </div>
    </Notice>
  );
}
