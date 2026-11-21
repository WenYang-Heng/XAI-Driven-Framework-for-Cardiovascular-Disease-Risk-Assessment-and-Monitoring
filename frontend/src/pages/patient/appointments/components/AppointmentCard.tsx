import { CalendarClock, Clock3, Repeat, Stethoscope, X } from "lucide-react";
import { Badge } from "../../../../components/ui/Badge";
import { Button } from "../../../../components/ui/Button";
import { formatLongDate, formatShortDate, formatTimeRange, relativeDay } from "../../../../components/scheduling/format";
import { STATUS_META } from "../../../../components/scheduling/labels";
import type { Appointment } from "../../../../lib/appointments/appointmentsService";

type AppointmentCardProps = {
  appointment: Appointment;
  onReschedule?: () => void;
  onCancel?: () => void;
};

/** Upcoming session: full date, time and reason on the left; actions side by side on the right. */
export function AppointmentCard({ appointment, onReschedule, onCancel }: AppointmentCardProps) {
  const soon = relativeDay(appointment.starts_at);
  const isSoon = soon === "Today" || soon === "Tomorrow";

  return (
    <article className="rounded-[20px] border border-l-4 border-slate-200 border-l-cyan-500 bg-white p-4 shadow-sm shadow-slate-900/[0.02] hover:shadow-md hover:shadow-cyan-900/5 motion-safe:animate-rise-in motion-safe:transition motion-safe:duration-200 motion-safe:hover:-translate-y-0.5 sm:p-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            {soon ? (
              <span
                className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ${
                  isSoon ? "bg-cyan-600 text-white ring-cyan-600" : "bg-cyan-50 text-cyan-700 ring-cyan-100"
                }`}
              >
                {soon}
              </span>
            ) : null}
            {appointment.rescheduled_from ? (
              <span className="inline-flex items-center gap-1 text-xs font-medium text-slate-500">
                <Repeat aria-hidden="true" className="h-3.5 w-3.5" />
                Rescheduled
              </span>
            ) : null}
          </div>
          <h3 className="mt-2 text-lg font-semibold tracking-tight text-slate-950">{formatLongDate(appointment.starts_at)}</h3>
          <div className="mt-1.5 flex flex-wrap gap-x-5 gap-y-1 text-sm text-slate-600">
            <span className="inline-flex items-center gap-1.5">
              <Clock3 aria-hidden="true" className="h-4 w-4 shrink-0 text-slate-400" />
              {formatTimeRange(appointment.starts_at, appointment.ends_at)}
            </span>
            <span className="inline-flex min-w-0 items-center gap-1.5">
              <Stethoscope aria-hidden="true" className="h-4 w-4 shrink-0 text-slate-400" />
              <span className="break-words">{appointment.reason}</span>
            </span>
          </div>
        </div>

        {onReschedule || onCancel ? (
          <div className="flex shrink-0 flex-wrap justify-end gap-2">
            {onReschedule ? (
              <Button variant="secondary" onClick={onReschedule}>
                <CalendarClock aria-hidden="true" className="h-4 w-4" />
                Reschedule
              </Button>
            ) : null}
            {onCancel ? (
              <Button variant="ghost" onClick={onCancel} className="text-red-600! hover:bg-red-50! hover:text-red-700!">
                <X aria-hidden="true" className="h-4 w-4" />
                Cancel
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>
    </article>
  );
}

/** Compact one-line row for past and cancelled sessions. */
export function AppointmentHistoryRow({ appointment }: { appointment: Appointment }) {
  const status = STATUS_META[appointment.status];
  const note =
    appointment.status === "cancelled" && appointment.cancel_reason
      ? `Cancellation note: ${appointment.cancel_reason}`
      : appointment.rescheduled_from
        ? "Rescheduled booking"
        : null;

  return (
    <li className="flex items-center gap-3 py-3 first:pt-0 last:pb-0">
      <div className="min-w-0 flex-1">
        <p className={`truncate text-sm font-semibold ${appointment.status === "cancelled" ? "text-slate-500" : "text-slate-800"}`}>
          {formatShortDate(appointment.starts_at)}, {new Date(appointment.starts_at).getFullYear()}
          <span className="font-normal text-slate-500"> · {formatTimeRange(appointment.starts_at, appointment.ends_at)}</span>
        </p>
        <p className="truncate text-xs text-slate-500">
          {appointment.reason}
          {note ? ` · ${note}` : ""}
        </p>
      </div>
      <Badge tone={status.tone} className="shrink-0">
        {status.label}
      </Badge>
    </li>
  );
}
