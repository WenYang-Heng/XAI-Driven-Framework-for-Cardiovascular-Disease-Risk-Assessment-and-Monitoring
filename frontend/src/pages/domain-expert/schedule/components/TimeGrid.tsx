import { useEffect, useRef } from "react";
import { format, isSameDay, isToday, isWeekend } from "date-fns";
import type { ScheduleAppointment } from "../../../../lib/appointments/appointmentsService";
import { hourBounds, hourLabels, offsetFor, PX_PER_MINUTE, type Range } from "../timeGrid";
import { AppointmentBlock } from "./AppointmentBlock";

type TimeGridProps = {
  days: Date[];
  appointments: ScheduleAppointment[];
  /** Working ranges per entry in `days`; drawn white on the grey grid. */
  workingRanges: Range[][];
  now: Date;
  onSelect: (appointment: ScheduleAppointment) => void;
  minColumnWidth?: number;
};

const HOUR_HEIGHT = 60 * PX_PER_MINUTE;
const GUTTER = 64;
const MIN_BLOCK_HEIGHT = 44;

/** Full-height week/day grid: hourly lines, working hours in white, a current-time line, positioned sessions. */
export function TimeGrid({ days, appointments, workingRanges, now, onSelect, minColumnWidth = 0 }: TimeGridProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const { startHour, endHour } = hourBounds(days, workingRanges, appointments);
  const height = (endHour - startHour) * HOUR_HEIGHT;
  const columns = `${GUTTER}px repeat(${days.length}, minmax(${minColumnWidth}px, 1fr))`;
  const todayIndex = days.findIndex((day) => isToday(day));
  const nowOffset = todayIndex >= 0 ? offsetFor(days[todayIndex], now.getTime(), startHour) : -1;
  const showNow = nowOffset >= 0 && nowOffset <= height;
  const daysKey = days.map((day) => day.toDateString()).join();

  // On opening a range, scroll to the current time (today) or the first working hour.
  useEffect(() => {
    const container = scrollRef.current;
    if (!container) return;
    const workStarts = workingRanges.flatMap((ranges, index) => ranges.map((range) => offsetFor(days[index], range.start, startHour)));
    const target = showNow ? nowOffset : Math.min(...workStarts, height);
    container.scrollTop = Math.max(0, target - HOUR_HEIGHT);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only when the visible range changes
  }, [daysKey]);

  return (
    <div ref={scrollRef} className="h-full overflow-auto rounded-2xl border border-slate-200 bg-slate-50">
      <div style={{ minWidth: minColumnWidth ? days.length * minColumnWidth + GUTTER : undefined }}>
        <div className="sticky top-0 z-30 grid border-b border-slate-200 bg-slate-50/95 backdrop-blur" style={{ gridTemplateColumns: columns }}>
          <span className="sticky left-0 bg-slate-50/95" />
          {days.map((day) => {
            const today = isToday(day);
            return (
              <div
                key={day.toISOString()}
                aria-current={today ? "date" : undefined}
                className={`flex items-center justify-center gap-1.5 py-3 text-sm ${today ? "border-b-2 border-cyan-600 bg-cyan-50" : ""}`}
              >
                <span className={today ? "font-semibold text-cyan-700" : "text-muted"}>{format(day, "EEE")}</span>
                <span
                  className={
                    today
                      ? "grid h-6 min-w-6 place-items-center rounded-md bg-cyan-600 px-1 text-xs font-bold text-white shadow-sm shadow-cyan-600/30"
                      : "text-muted"
                  }
                >
                  {format(day, "d")}
                </span>
              </div>
            );
          })}
        </div>

        <div className="relative grid" style={{ gridTemplateColumns: columns }}>
          <div className="sticky left-0 z-20 bg-slate-50" style={{ height }} aria-hidden="true">
            {hourLabels(startHour, endHour).map((label, index) =>
              // Skip the first label and any label the current-time marker would overlap.
              index === 0 || (showNow && Math.abs(index * HOUR_HEIGHT - nowOffset) < 14) ? null : (
                <span key={label} className="absolute right-3 -translate-y-1/2 text-xs text-muted" style={{ top: index * HOUR_HEIGHT }}>
                  {label}
                </span>
              ),
            )}
            {showNow ? (
              <span className="absolute right-1 z-10 -translate-y-1/2 whitespace-nowrap bg-slate-50 px-1 text-[11px] font-semibold text-red-500" style={{ top: nowOffset }}>
                {format(now, "h:mm a").toLowerCase()}
              </span>
            ) : null}
          </div>

          {days.map((day, index) => {
            const dayAppointments = appointments.filter((item) => isSameDay(new Date(item.starts_at), day));
            const weekend = isWeekend(day);
            const today = isToday(day);
            return (
              <div
                key={day.toISOString()}
                role="group"
                aria-label={`${today ? "Today, " : ""}${format(day, "EEEE d MMMM")}: ${dayAppointments.length} session${dayAppointments.length === 1 ? "" : "s"}`}
                className={`relative border-l border-slate-200 ${weekend ? "bg-slate-100" : "bg-white"}`}
                style={{ height }}
              >
                {/* Light cyan wash over today's whole column, under the hour lines and sessions. */}
                {today ? <div aria-hidden="true" className="pointer-events-none absolute inset-0 bg-cyan-50/60" /> : null}
                {/* Weekdays are white throughout; on weekends, lighten only the working hours. */}
                {(weekend ? workingRanges[index] : []).map((range) => (
                  <div
                    key={range.start}
                    aria-hidden="true"
                    className="absolute inset-x-0 bg-slate-50"
                    style={{
                      top: offsetFor(day, range.start, startHour),
                      height: ((range.end - range.start) / 60_000) * PX_PER_MINUTE,
                    }}
                  />
                ))}
                <div
                  aria-hidden="true"
                  className="pointer-events-none absolute inset-0"
                  style={{
                    backgroundImage: `repeating-linear-gradient(to bottom, rgb(226 232 240) 0, rgb(226 232 240) 1px, transparent 1px, transparent ${HOUR_HEIGHT}px)`,
                  }}
                />

                {dayAppointments.map((appointment) => {
                  const start = new Date(appointment.starts_at).getTime();
                  const end = new Date(appointment.ends_at).getTime();
                  return (
                    <AppointmentBlock
                      key={appointment.appointment_id}
                      appointment={appointment}
                      top={offsetFor(day, start, startHour) + 1}
                      height={Math.max(((end - start) / 60_000) * PX_PER_MINUTE - 3, MIN_BLOCK_HEIGHT)}
                      past={end <= now.getTime()}
                      onSelect={onSelect}
                    />
                  );
                })}
              </div>
            );
          })}

          {showNow ? (
            <div
              aria-hidden="true"
              className="pointer-events-none absolute right-0 z-10 h-px bg-red-400/70"
              style={{ top: nowOffset, left: GUTTER }}
            >
              <span
                className="absolute -top-px h-[2px] bg-red-500"
                style={{ left: `${(todayIndex / days.length) * 100}%`, width: `${100 / days.length}%` }}
              />
              <span
                className="absolute -top-[5px] h-[11px] w-[3px] rounded-full bg-red-500"
                style={{ left: `${(todayIndex / days.length) * 100}%` }}
              />
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
