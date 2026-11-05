import { formatTime } from "../../../../components/scheduling/format";
import { MODE_META, RISK_META, STATUS_META } from "../../../../components/scheduling/labels";
import type { AppointmentStatus, ScheduleAppointment } from "../../../../lib/appointments/appointmentsService";

const STATUS_CLASSES: Record<AppointmentStatus, string> = {
  scheduled: "border-cyan-600 bg-cyan-50 text-cyan-900 hover:bg-cyan-100",
  completed: "border-emerald-500 bg-emerald-50 text-emerald-900 hover:bg-emerald-100",
  no_show: "border-amber-500 bg-amber-50 text-amber-900 hover:bg-amber-100",
  cancelled: "border-slate-300 bg-slate-50 text-slate-500 line-through hover:bg-slate-100",
};

const RISK_DOT: Record<string, string> = {
  low: "bg-emerald-500",
  moderate: "bg-amber-500",
  high: "bg-red-500",
};

type AppointmentBlockProps = {
  appointment: ScheduleAppointment;
  top: number;
  height: number;
  onSelect: (appointment: ScheduleAppointment) => void;
};

export function AppointmentBlock({ appointment, top, height, onSelect }: AppointmentBlockProps) {
  const mode = MODE_META[appointment.mode];
  const ModeIcon = mode.icon;
  const risk = appointment.risk_level ? RISK_META[appointment.risk_level].label : "Risk not assessed";

  return (
    <button
      type="button"
      onClick={() => onSelect(appointment)}
      style={{ top, height }}
      aria-label={`${appointment.patient_name}, ${formatTime(appointment.starts_at)}, ${mode.label}, ${STATUS_META[appointment.status].label}, ${risk}`}
      className={`absolute inset-x-1 overflow-hidden rounded-xl border-l-4 px-2 py-1 text-left text-xs shadow-sm transition focus:z-10 focus:outline-none focus:ring-4 focus:ring-cyan-100 ${STATUS_CLASSES[appointment.status]}`}
    >
      <span className="flex items-center gap-1.5 font-semibold">
        <span
          aria-hidden="true"
          className={`h-2 w-2 shrink-0 rounded-full ${appointment.risk_level ? RISK_DOT[appointment.risk_level] : "bg-slate-300"}`}
        />
        <span className="truncate">{appointment.patient_name}</span>
      </span>
      <span className="mt-0.5 flex items-center gap-1 opacity-80">
        <ModeIcon aria-hidden="true" className="h-3 w-3 shrink-0" />
        {formatTime(appointment.starts_at)}
      </span>
    </button>
  );
}
