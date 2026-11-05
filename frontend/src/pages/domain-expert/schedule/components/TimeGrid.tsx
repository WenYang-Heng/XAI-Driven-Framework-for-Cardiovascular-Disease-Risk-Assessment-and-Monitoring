import { format, isSameDay, isToday } from "date-fns";
import type { ScheduleAppointment } from "../../../../lib/appointments/appointmentsService";
import { hourBounds, hourLabels, offsetFor, PX_PER_MINUTE, SLOT_MINUTES, type Range } from "../timeGrid";
import { AppointmentBlock } from "./AppointmentBlock";

type TimeGridProps = {
  days: Date[];
  appointments: ScheduleAppointment[];
  /** Working ranges per entry in `days`, drawn as a light background. */
  workingRanges: Range[][];
  now: Date;
  onSelect: (appointment: ScheduleAppointment) => void;
  minColumnWidth?: number;
};

const HOUR_HEIGHT = 60 * PX_PER_MINUTE;
const ROW_HEIGHT = SLOT_MINUTES * PX_PER_MINUTE;

/** Time grid with 30-minute rows, working-hours shading, a current-time line and positioned sessions. */
export function TimeGrid({ days, appointments, workingRanges, now, onSelect, minColumnWidth = 0 }: TimeGridProps) {
  const { startHour, endHour } = hourBounds(days, workingRanges, appointments);
  const height = (endHour - startHour) * HOUR_HEIGHT;
  const columns = `3.5rem repeat(${days.length}, minmax(${minColumnWidth}px, 1fr))`;

  return (
    <div className="max-h-[70vh] overflow-auto rounded-2xl border border-slate-200 bg-white">
      <div style={{ minWidth: minColumnWidth ? days.length * minColumnWidth + 56 : undefined }}>
        <div className="sticky top-0 z-20 grid border-b border-slate-200 bg-white" style={{ gridTemplateColumns: columns }}>
          <span />
          {days.map((day) => (
            <div key={day.toISOString()} className="px-2 py-2 text-center">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">{format(day, "EEE")}</p>
              <p
                className={`mx-auto mt-0.5 grid h-8 w-8 place-items-center rounded-full text-sm font-bold ${
                  isToday(day) ? "bg-cyan-600 text-white" : "text-slate-900"
                }`}
              >
                {format(day, "d")}
              </p>
            </div>
          ))}
        </div>

        <div className="grid" style={{ gridTemplateColumns: columns }}>
          <div className="relative" style={{ height }} aria-hidden="true">
            {hourLabels(startHour, endHour).map((label, index) => (
              <span key={label} className="absolute right-2 -translate-y-1/2 text-[11px] text-slate-400" style={{ top: index * HOUR_HEIGHT }}>
                {index === 0 ? "" : label}
              </span>
            ))}
          </div>

          {days.map((day, index) => {
            const dayAppointments = appointments.filter((item) => isSameDay(new Date(item.starts_at), day));
            const nowOffset = offsetFor(day, now.getTime(), startHour);
            return (
              <div
                key={day.toISOString()}
                role="group"
                aria-label={`${format(day, "EEEE d MMMM")}: ${dayAppointments.length} session${dayAppointments.length === 1 ? "" : "s"}`}
                className="relative border-l border-slate-100"
                style={{
                  height,
                  backgroundImage: `repeating-linear-gradient(to bottom, transparent 0, transparent ${ROW_HEIGHT - 1}px, rgb(241 245 249) ${ROW_HEIGHT - 1}px, rgb(241 245 249) ${ROW_HEIGHT}px)`,
                }}
              >
                {workingRanges[index].map((range) => (
                  <div
                    key={range.start}
                    aria-hidden="true"
                    className="absolute inset-x-0 bg-cyan-50/70"
                    style={{
                      top: offsetFor(day, range.start, startHour),
                      height: ((range.end - range.start) / 60_000) * PX_PER_MINUTE,
                    }}
                  />
                ))}

                {dayAppointments.map((appointment) => {
                  const start = new Date(appointment.starts_at).getTime();
                  const end = new Date(appointment.ends_at).getTime();
                  return (
                    <AppointmentBlock
                      key={appointment.appointment_id}
                      appointment={appointment}
                      top={offsetFor(day, start, startHour)}
                      height={Math.max(((end - start) / 60_000) * PX_PER_MINUTE - 2, 44)}
                      onSelect={onSelect}
                    />
                  );
                })}

                {isToday(day) && nowOffset >= 0 && nowOffset <= height ? (
                  <div aria-hidden="true" className="absolute inset-x-0 z-10 flex items-center" style={{ top: nowOffset }}>
                    <span className="-ml-1 h-2 w-2 rounded-full bg-red-500" />
                    <span className="h-px flex-1 bg-red-500" />
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
