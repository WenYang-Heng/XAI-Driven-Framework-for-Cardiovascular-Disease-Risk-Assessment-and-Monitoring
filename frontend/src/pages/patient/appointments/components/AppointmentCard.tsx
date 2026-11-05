import { CalendarClock, Repeat } from "lucide-react";
import { Badge } from "../../../../components/ui/Badge";
import { Button } from "../../../../components/ui/Button";
import { formatLongDate, formatTimeRange } from "../../../../components/scheduling/format";
import { MODE_META, STATUS_META } from "../../../../components/scheduling/labels";
import type { Appointment } from "../../../../lib/appointments/appointmentsService";

type AppointmentCardProps = {
  appointment: Appointment;
  onReschedule?: () => void;
  onCancel?: () => void;
};

export function AppointmentCard({ appointment, onReschedule, onCancel }: AppointmentCardProps) {
  const mode = MODE_META[appointment.mode];
  const status = STATUS_META[appointment.status];
  const ModeIcon = mode.icon;

  return (
    <article className="rounded-2xl border border-slate-200 bg-white p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 gap-3">
          <span className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-cyan-50 text-cyan-700">
            <CalendarClock aria-hidden="true" className="h-5 w-5" />
          </span>
          <div className="min-w-0">
            <h3 className="font-semibold text-slate-950">{formatLongDate(appointment.starts_at)}</h3>
            <p className="text-sm text-slate-600">{formatTimeRange(appointment.starts_at, appointment.ends_at)}</p>
          </div>
        </div>
        <Badge tone={status.tone}>{status.label}</Badge>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-slate-600">
        <span className="inline-flex items-center gap-1.5">
          <ModeIcon aria-hidden="true" className="h-4 w-4 text-slate-400" />
          {mode.label}
        </span>
        <span className="min-w-0 break-words">{appointment.reason}</span>
        {appointment.rescheduled_from ? (
          <span className="inline-flex items-center gap-1.5 text-slate-500">
            <Repeat aria-hidden="true" className="h-4 w-4" />
            Rescheduled
          </span>
        ) : null}
      </div>

      {appointment.status === "cancelled" && appointment.cancel_reason ? (
        <p className="mt-2 text-sm text-slate-500">Cancellation note: {appointment.cancel_reason}</p>
      ) : null}

      {onReschedule || onCancel ? (
        <div className="mt-4 flex flex-wrap gap-2">
          {onReschedule ? (
            <Button variant="secondary" onClick={onReschedule}>
              Reschedule
            </Button>
          ) : null}
          {onCancel ? (
            <Button variant="ghost" onClick={onCancel} className="text-red-600! hover:bg-red-50! hover:text-red-700!">
              Cancel
            </Button>
          ) : null}
        </div>
      ) : null}
    </article>
  );
}
