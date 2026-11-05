import { format, parseISO } from "date-fns";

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
