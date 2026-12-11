import { differenceInCalendarDays, format, parseISO } from "date-fns";

// Display helpers. All times are shown in the browser's timezone.

export type DayPart = "morning" | "afternoon" | "evening";

export const toDateKey = (date: Date) => format(date, "yyyy-MM-dd");
export const fromDateKey = (dateKey: string) => parseISO(dateKey);

export const formatTime = (iso: string) => format(new Date(iso), "h:mm a");
export const formatTimeRange = (startIso: string, endIso: string) => `${formatTime(startIso)} – ${formatTime(endIso)}`;
export const formatLongDate = (value: string | Date) =>
  format(typeof value === "string" ? new Date(value) : value, "EEEE, d MMMM yyyy");
export const formatShortDate = (value: string | Date) =>
  format(typeof value === "string" ? new Date(value) : value, "EEE, d MMM");
export const formatDateKeyLong = (dateKey: string) => format(parseISO(dateKey), "EEEE, d MMMM yyyy");

const toDate = (value: string | Date) => (typeof value === "string" ? new Date(value) : value);

/** Patient-facing date, used across Appointments, Reminders and Action Plan: "26 Nov 2026". */
export const formatDate = (value: string | Date) => format(toDate(value), "d MMM yyyy");
/** Same date with the weekday, where the day matters (booking, a session card): "Thu, 26 Nov 2026". */
export const formatDayDate = (value: string | Date) => format(toDate(value), "EEE, d MMM yyyy");

/** "Today", "Tomorrow", "In 5 days", "In 3 weeks" for a future date; null for past dates. */
export function relativeDay(iso: string, now = new Date()): string | null {
  const start = new Date(iso);
  const days = differenceInCalendarDays(start, now);
  if (days < 0) return null;
  if (days === 0) return "Today";
  if (days === 1) return "Tomorrow";
  if (days < 14) return `In ${days} days`;
  return `In ${Math.round(days / 7)} weeks`;
}

/** "Now", "in 25 min", "in 2 h 10 min" until a start time; null once it has started. */
export function startsIn(iso: string, now = new Date()): string | null {
  const minutes = Math.ceil((new Date(iso).getTime() - now.getTime()) / 60000);
  if (minutes <= 0) return null;
  if (minutes < 60) return `in ${minutes} min`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest ? `in ${hours} h ${rest} min` : `in ${hours} h`;
}

export function dayPart(iso: string): DayPart {
  const hour = new Date(iso).getHours();
  if (hour < 12) return "morning";
  if (hour < 17) return "afternoon";
  return "evening";
}

/** e.g. "GMT+8" or "GMT+5:30" for the browser's current offset. */
export function gmtLabel(date = new Date()) {
  const offset = -date.getTimezoneOffset();
  const sign = offset >= 0 ? "+" : "-";
  const hours = Math.floor(Math.abs(offset) / 60);
  const minutes = Math.abs(offset) % 60;
  return `GMT${sign}${hours}${minutes ? `:${String(minutes).padStart(2, "0")}` : ""}`;
}

export function initials(name: string) {
  return name
    .replace(/^Dr\.?\s+/i, "")
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("");
}
