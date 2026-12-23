import { addDays, format, parseISO } from "date-fns";
import { formatInTimeZone, fromZonedTime } from "date-fns-tz";
import type {
  Appointment,
  AvailabilityDay,
  AvailabilityException,
  AvailabilityRule,
  ScheduleSettings,
  Slot,
} from "./types";

// Pure availability maths: no store access, so it can be tested and reused by the real API later.

type Rule = Pick<AvailabilityRule, "weekday" | "start_time" | "end_time">;
type Exception = Pick<AvailabilityException, "date" | "kind" | "start_time" | "end_time">;
type Booking = Pick<Appointment, "starts_at" | "ends_at" | "status">;
type Range = { start: number; end: number };

const MINUTE = 60_000;
const DAY = 24 * 60 * MINUTE;

export type GenerateSlotsArgs = {
  rules: Rule[];
  exceptions: Exception[];
  appointments: Booking[];
  settings: Pick<ScheduleSettings, "slot_minutes" | "buffer_minutes" | "min_notice_minutes" | "booking_window_days">;
  /** Doctor's timezone: rules and exceptions are wall-clock times there. */
  timeZone: string;
  from: Date | string;
  to: Date | string;
  now: Date | string;
  /** Timezone used to group slots into calendar dates. Defaults to `timeZone`. */
  displayTimeZone?: string;
};

const toMs = (value: Date | string) => new Date(value).getTime();
const toInstant = (dateKey: string, time: string, timeZone: string) =>
  fromZonedTime(`${dateKey}T${time}:00`, timeZone).getTime();

export function dateKeysBetween(fromKey: string, toKey: string) {
  const keys: string[] = [];
  for (let day = parseISO(fromKey); format(day, "yyyy-MM-dd") <= toKey; day = addDays(day, 1)) {
    keys.push(format(day, "yyyy-MM-dd"));
  }
  return keys;
}

function mergeRanges(ranges: Range[]) {
  const sorted = [...ranges].filter((range) => range.end > range.start).sort((a, b) => a.start - b.start);
  return sorted.reduce<Range[]>((merged, range) => {
    const last = merged[merged.length - 1];
    if (last && range.start <= last.end) last.end = Math.max(last.end, range.end);
    else merged.push({ ...range });
    return merged;
  }, []);
}

function subtractRange(ranges: Range[], cut: Range) {
  return ranges.flatMap((range) => {
    if (cut.end <= range.start || cut.start >= range.end) return [range];
    return [
      { start: range.start, end: cut.start },
      { start: cut.end, end: range.end },
    ].filter((part) => part.end > part.start);
  });
}

/** Working ranges (epoch ms) for one calendar date in the doctor's timezone, after exceptions. */
export function getWorkingRanges(dateKey: string, rules: Rule[], exceptions: Exception[], timeZone: string): Range[] {
  const weekday = parseISO(dateKey).getDay();
  const dayExceptions = exceptions.filter((exception) => exception.date === dateKey);
  const timed = (start: string | null, end: string | null) =>
    start && end ? { start: toInstant(dateKey, start, timeZone), end: toInstant(dateKey, end, timeZone) } : null;

  if (dayExceptions.some((exception) => exception.kind === "unavailable" && !exception.start_time)) {
    return mergeRanges(
      dayExceptions
        .filter((exception) => exception.kind === "extra")
        .flatMap((exception) => timed(exception.start_time, exception.end_time) ?? []),
    );
  }

  const open = mergeRanges([
    ...rules.filter((rule) => rule.weekday === weekday).flatMap((rule) => timed(rule.start_time, rule.end_time) ?? []),
    ...dayExceptions
      .filter((exception) => exception.kind === "extra")
      .flatMap((exception) => timed(exception.start_time, exception.end_time) ?? []),
  ]);

  return dayExceptions
    .filter((exception) => exception.kind === "unavailable")
    .flatMap((exception) => timed(exception.start_time, exception.end_time) ?? [])
    .reduce(subtractRange, open);
}

export function generateSlots({
  rules,
  exceptions,
  appointments,
  settings,
  timeZone,
  from,
  to,
  now,
  displayTimeZone = timeZone,
}: GenerateSlotsArgs): AvailabilityDay[] {
  const fromMs = toMs(from);
  const toMsValue = toMs(to);
  const earliest = toMs(now) + settings.min_notice_minutes * MINUTE;
  const latest = toMs(now) + settings.booking_window_days * DAY;
  const slotLength = settings.slot_minutes * MINUTE;
  const buffer = settings.buffer_minutes * MINUTE;
  if (slotLength <= 0 || toMsValue <= fromMs) return [];

  const busy = appointments
    .filter((appointment) => appointment.status === "scheduled")
    .map((appointment) => ({ start: toMs(appointment.starts_at) - buffer, end: toMs(appointment.ends_at) + buffer }));

  // One extra day each side so slots near midnight in another display timezone are not lost.
  const dateKeys = dateKeysBetween(
    formatInTimeZone(fromMs - DAY, timeZone, "yyyy-MM-dd"),
    formatInTimeZone(toMsValue + DAY, timeZone, "yyyy-MM-dd"),
  );

  const starts = new Set<number>();
  for (const dateKey of dateKeys) {
    for (const range of getWorkingRanges(dateKey, rules, exceptions, timeZone)) {
      for (let start = range.start; start + slotLength <= range.end; start += slotLength + buffer) {
        const end = start + slotLength;
        const clashes = busy.some((booking) => start < booking.end && booking.start < end);
        const inWindow = start >= earliest && start <= latest && start >= fromMs && start < toMsValue;
        if (inWindow && !clashes) starts.add(start);
      }
    }
  }

  const days = new Map<string, Slot[]>();
  for (const start of [...starts].sort((a, b) => a - b)) {
    const dateKey = formatInTimeZone(start, displayTimeZone, "yyyy-MM-dd");
    const slot = { starts_at: new Date(start).toISOString(), ends_at: new Date(start + slotLength).toISOString() };
    days.set(dateKey, [...(days.get(dateKey) ?? []), slot]);
  }
  return [...days].map(([date, slots]) => ({ date, slots }));
}

/** True when the whole booking sits inside the doctor's working ranges for its date. */
export function isWithinWorkingHours(
  booking: Pick<Appointment, "starts_at" | "ends_at">,
  rules: Rule[],
  exceptions: Exception[],
  timeZone: string,
) {
  const start = toMs(booking.starts_at);
  const end = toMs(booking.ends_at);
  const dateKey = formatInTimeZone(start, timeZone, "yyyy-MM-dd");
  return getWorkingRanges(dateKey, rules, exceptions, timeZone).some((range) => range.start <= start && end <= range.end);
}
