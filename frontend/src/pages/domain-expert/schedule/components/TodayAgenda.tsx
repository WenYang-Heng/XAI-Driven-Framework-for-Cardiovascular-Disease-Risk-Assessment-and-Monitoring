import { Badge } from "../../../../components/ui/Badge";
import { Card, CardHeader } from "../../../../components/ui/Card";
import { formatTimeRange } from "../../../../components/scheduling/format";
import { MODE_META, RISK_META, STATUS_META } from "../../../../components/scheduling/labels";
import type { ScheduleAppointment } from "../../../../lib/appointments/appointmentsService";

type TodayAgendaProps = {
  appointments: ScheduleAppointment[];
  now: Date;
  onSelect: (appointment: ScheduleAppointment) => void;
};

export function TodayAgenda({ appointments, now, onSelect }: TodayAgendaProps) {
  const next = appointments.find((item) => item.status === "scheduled" && new Date(item.ends_at) > now);

  return (
    <Card className="p-5">
      <CardHeader title="Today" subtitle={`${appointments.length} session${appointments.length === 1 ? "" : "s"}`} />
      {appointments.length === 0 ? (
        <p className="mt-4 rounded-2xl border border-dashed border-slate-200 px-4 py-6 text-center text-sm text-slate-500">
          No sessions today.
        </p>
      ) : (
        <ol className="mt-4 grid gap-2">
          {appointments.map((appointment) => {
            const isNext = appointment.appointment_id === next?.appointment_id;
            const status = STATUS_META[appointment.status];
            const ModeIcon = MODE_META[appointment.mode].icon;
            return (
              <li key={appointment.appointment_id}>
                <button
                  type="button"
                  onClick={() => onSelect(appointment)}
                  aria-current={isNext ? "true" : undefined}
                  className={`w-full rounded-2xl border p-3 text-left transition focus:outline-none focus:ring-4 focus:ring-cyan-100 ${
                    isNext ? "border-cyan-300 bg-cyan-50" : "border-slate-200 hover:border-cyan-200"
                  }`}
                >
                  <span className="flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-slate-950">
                      {formatTimeRange(appointment.starts_at, appointment.ends_at)}
                    </span>
                    {isNext ? <Badge tone="cyan">Next</Badge> : <Badge tone={status.tone}>{status.label}</Badge>}
                  </span>
                  <span className="mt-1 flex items-center gap-2 text-sm text-slate-700">
                    <ModeIcon aria-hidden="true" className="h-4 w-4 shrink-0 text-slate-400" />
                    <span className="truncate">{appointment.patient_name}</span>
                    {appointment.risk_level ? (
                      <Badge tone={RISK_META[appointment.risk_level].tone} className="ml-auto shrink-0">
                        {RISK_META[appointment.risk_level].label}
                      </Badge>
                    ) : null}
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
      )}
    </Card>
  );
}
