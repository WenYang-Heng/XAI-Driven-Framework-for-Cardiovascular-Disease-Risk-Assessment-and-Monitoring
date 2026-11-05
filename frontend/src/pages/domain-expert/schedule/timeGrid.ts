import { addDays, addMinutes, eachDayOfInterval, format, startOfDay, startOfWeek } from "date-fns";
import { formatInTimeZone } from "date-fns-tz";
import {
  getWorkingRanges,
  type AvailabilityException,
  type AvailabilityRule,
  type ScheduleAppointment,
} from "../../../lib/appointments/appointmentsService";

// Layout maths for the doctor's day/week time grid. Times render in the browser's timezone.

export type ScheduleView = "day" | "week";
export type Range = { start: number; end: number };

export const SLOT_MINUTES = 30;
export const PX_PER_MINUTE = 1.6; // 48px per 30-minute row, which keeps blocks at least 44px tall
const DEFAULT_START_HOUR = 8;
const DEFAULT_END_HOUR = 18;

export function visibleDays(view: ScheduleView, anchor: Date) {
  const start = view === "week" ? startOfWeek(anchor, { weekStartsOn: 1 }) : startOfDay(anchor);
  return eachDayOfInterval({ start, end: addDays(start, view === "week" ? 6 : 0) });
}

export function rangeLabel(view: ScheduleView, days: Date[]) {
  if (view === "day") return format(days[0], "EEEE, d MMMM yyyy");
  const first = days[0];
  const last = days[days.length - 1];
  return first.getMonth() === last.getMonth()
    ? `${format(first, "d")} – ${format(last, "d MMMM yyyy")}`
    : `${format(first, "d MMM")} – ${format(last, "d MMM yyyy")}`;
}

/** Working ranges that fall on one local (browser) day, clipped to that day. */
export function workingRangesForDay(
  day: Date,
  rules: AvailabilityRule[],
  exceptions: AvailabilityException[],
  timeZone: string,
): Range[] {
  const dayStart = startOfDay(day).getTime();
  const dayEnd = addDays(startOfDay(day), 1).getTime();
  const clinicDates = new Set(
    [dayStart, dayEnd - 1].map((instant) => formatInTimeZone(instant, timeZone, "yyyy-MM-dd")),
  );
  return [...clinicDates]
    .flatMap((dateKey) => getWorkingRanges(dateKey, rules, exceptions, timeZone))
    .map((range) => ({ start: Math.max(range.start, dayStart), end: Math.min(range.end, dayEnd) }))
    .filter((range) => range.end > range.start);
}

/** Hour span to draw: defaults to 08:00–18:00, widened to fit working hours and sessions. */
export function hourBounds(days: Date[], ranges: Range[][], appointments: ScheduleAppointment[]) {
  let start = DEFAULT_START_HOUR;
  let end = DEFAULT_END_HOUR;
  days.forEach((day, index) => {
    const dayStart = startOfDay(day).getTime();
    const spans = [
      ...ranges[index],
      ...appointments.map((item) => ({ start: new Date(item.starts_at).getTime(), end: new Date(item.ends_at).getTime() })),
    ].filter((span) => span.start >= dayStart && span.start < dayStart + 86_400_000);
    for (const span of spans) {
      start = Math.min(start, Math.floor((span.start - dayStart) / 3_600_000));
      end = Math.max(end, Math.ceil((span.end - dayStart) / 3_600_000));
    }
  });
  return { startHour: Math.max(0, start), endHour: Math.min(24, end) };
}

/** Pixel offset from the top of the grid for an instant on `day`. */
export function offsetFor(day: Date, instant: number, startHour: number) {
  return ((instant - startOfDay(day).getTime()) / 60_000 - startHour * 60) * PX_PER_MINUTE;
}

export function hourLabels(startHour: number, endHour: number) {
  return Array.from({ length: endHour - startHour }, (_, index) =>
    format(addMinutes(startOfDay(new Date()), (startHour + index) * 60), "h a"),
  );
}
