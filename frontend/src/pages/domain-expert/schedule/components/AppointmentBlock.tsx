import { formatTime } from "../../../../components/scheduling/format";
import { RISK_META, STATUS_META } from "../../../../components/scheduling/labels";
import type { ScheduleAppointment } from "../../../../lib/appointments/appointmentsService";

type Palette = { card: string; bar: string };

// Tinted card with a coloured bar on the left; colour encodes the visit type (reason).
const PALETTES: Palette[] = [
  { card: "bg-cyan-100/80 text-cyan-950 hover:bg-cyan-100", bar: "bg-cyan-600" },
  { card: "bg-violet-100/80 text-violet-950 hover:bg-violet-100", bar: "bg-violet-500" },
  { card: "bg-pink-100/80 text-pink-950 hover:bg-pink-100", bar: "bg-pink-500" },
  { card: "bg-emerald-100/80 text-emerald-950 hover:bg-emerald-100", bar: "bg-emerald-600" },
  { card: "bg-sky-100/80 text-sky-950 hover:bg-sky-100", bar: "bg-sky-500" },
  { card: "bg-amber-100/80 text-amber-950 hover:bg-amber-100", bar: "bg-amber-500" },
  { card: "bg-lime-100/80 text-lime-950 hover:bg-lime-100", bar: "bg-lime-600" },
  { card: "bg-indigo-100/80 text-indigo-950 hover:bg-indigo-100", bar: "bg-indigo-500" },
];

const REASON_PALETTE: Record<string, number> = {
  "Follow-up on risk assessment": 0,
  "Blood pressure review": 1,
  "Cholesterol results discussion": 2,
  "Discuss action plan progress": 3,
  "Annual heart check": 4,
  "Diet and lifestyle review": 5,
  "Exercise plan check-in": 6,
  "General consultation": 7,
};

const CANCELLED: Palette = { card: "bg-slate-100 text-slate-500 hover:bg-slate-200/70", bar: "bg-slate-400" };

/** Known visit types get a fixed colour; anything else gets a stable colour from its text. */
function paletteFor(appointment: ScheduleAppointment): Palette {
  if (appointment.status === "cancelled") return CANCELLED;
  const known = REASON_PALETTE[appointment.reason];
  if (known !== undefined) return PALETTES[known];
  const hash = [...appointment.reason].reduce((total, char) => (total * 31 + char.charCodeAt(0)) >>> 0, 7);
  return PALETTES[hash % PALETTES.length];
}

type AppointmentBlockProps = {
  appointment: ScheduleAppointment;
  top: number;
  height: number;
  /** Session has already ended: drawn faded and struck through. */
  past: boolean;
  onSelect: (appointment: ScheduleAppointment) => void;
};

export function AppointmentBlock({ appointment, top, height, past, onSelect }: AppointmentBlockProps) {
  const risk = appointment.risk_level ? RISK_META[appointment.risk_level].label : "Risk not assessed";
  const style = paletteFor(appointment);
  const struck = past || appointment.status === "cancelled";
  const noShow = appointment.status === "no_show";

  return (
    <button
      type="button"
      onClick={() => onSelect(appointment)}
      style={{ top, height }}
      title={appointment.reason}
      aria-label={`${appointment.patient_name}, ${formatTime(appointment.starts_at)}, ${appointment.reason}, ${STATUS_META[appointment.status].label}, ${risk}${past ? ", past session" : ""}`}
      className={`absolute inset-x-1.5 flex overflow-hidden rounded-lg text-left text-xs transition hover:z-10 hover:shadow-md hover:shadow-slate-900/10 focus:z-10 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-200 motion-safe:duration-150 motion-safe:hover:-translate-y-px ${style.card} ${past ? "opacity-55 hover:opacity-80" : ""}`}
    >
      <span aria-hidden="true" className={`my-1 ml-1 w-1 shrink-0 rounded-full ${style.bar}`} />
      <span className={`min-w-0 px-2 py-1 ${struck ? "line-through" : ""}`}>
        <span className="block truncate text-[13px] font-semibold leading-5">{appointment.patient_name}</span>
        <span className="block truncate text-xs leading-4 opacity-70">
          {formatTime(appointment.starts_at)}
          {noShow ? " · No-show" : ""}
        </span>
      </span>
    </button>
  );
}
