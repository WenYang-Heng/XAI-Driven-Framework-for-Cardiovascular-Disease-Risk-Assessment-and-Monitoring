// Reminder repeat rules for the scheduled email processor. Kept free of Deno APIs so it can be tested
// with Node. Mirrors _next_reminder_time() in server-api/app/services/storage.py.

export type ReminderSchedule = {
  reminder_time: string;
  repeat_interval?: string | null;
  custom_mode?: string | null;
  custom_interval?: number | null;
  custom_unit?: string | null;
  selected_days?: string[] | string | null;
  timezone?: string | null;
};

const WEEKDAY_INDEX: Record<string, number> = {
  sunday: 0,
  monday: 1,
  tuesday: 2,
  wednesday: 3,
  thursday: 4,
  friday: 5,
  saturday: 6,
};

const SHORT_WEEKDAY: Record<string, number> = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 };

/** The reminder's own timezone, else the default (reminders saved before the column existed), else UTC. */
export function reminderZone(reminder: ReminderSchedule, defaultZone = "Asia/Kuala_Lumpur") {
  for (const zone of [reminder.timezone, defaultZone]) {
    if (!zone) continue;
    try {
      new Intl.DateTimeFormat("en-US", { timeZone: zone });
      return zone;
    } catch {
      // Unknown zone name: try the next one.
    }
  }
  return "UTC";
}

type LocalParts = { year: number; month: number; day: number; hour: number; minute: number; second: number; weekday: number };

function localParts(date: Date, zone: string): LocalParts {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-US", {
      timeZone: zone,
      hourCycle: "h23",
      year: "numeric",
      month: "numeric",
      day: "numeric",
      hour: "numeric",
      minute: "numeric",
      second: "numeric",
      weekday: "short",
    })
      .formatToParts(date)
      .map((part) => [part.type, part.value]),
  );
  return {
    year: Number(parts.year),
    month: Number(parts.month),
    day: Number(parts.day),
    hour: Number(parts.hour),
    minute: Number(parts.minute),
    second: Number(parts.second),
    weekday: SHORT_WEEKDAY[parts.weekday],
  };
}

/** Milliseconds the zone's clock is ahead of UTC at this instant. */
function zoneOffset(date: Date, zone: string) {
  const p = localParts(date, zone);
  const wallAsUtc = Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second);
  return wallAsUtc - (date.getTime() - date.getUTCMilliseconds());
}

/** The same local time of day, `days` local days later (keeps 07:00 at 07:00 across DST changes). */
function addLocalDays(date: Date, days: number, zone: string) {
  const p = localParts(date, zone);
  const wallAsUtc = Date.UTC(p.year, p.month - 1, p.day + days, p.hour, p.minute, p.second, date.getUTCMilliseconds());
  let instant = wallAsUtc - zoneOffset(new Date(wallAsUtc), zone);
  instant = wallAsUtc - zoneOffset(new Date(instant), zone);
  return new Date(instant);
}

function nextWeekday(date: Date, weekday: number, zone: string) {
  let daysAhead = (weekday - localParts(date, zone).weekday + 7) % 7;
  if (daysAhead === 0) daysAhead = 7;
  return addLocalDays(date, daysAhead, zone);
}

function addInterval(date: Date, amount: number, unit: string, zone: string) {
  // Minutes and hours are elapsed time; days and weeks keep the local time of day.
  if (unit === "minutes") return new Date(date.getTime() + amount * 60_000);
  if (unit === "hours") return new Date(date.getTime() + amount * 3_600_000);
  return addLocalDays(date, unit === "weeks" ? amount * 7 : amount, zone);
}

function selectedDays(value: ReminderSchedule["selected_days"]): string[] {
  if (Array.isArray(value)) return value;
  if (typeof value === "string") {
    try {
      const parsed = JSON.parse(value);
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  }
  return [];
}

function nextAfter(reminder: ReminderSchedule, repeat: string, current: Date, zone: string): Date | null {
  if (repeat === "daily") return addLocalDays(current, 1, zone);
  if (repeat === "weekly") return addLocalDays(current, 7, zone);
  if (repeat in WEEKDAY_INDEX) return nextWeekday(current, WEEKDAY_INDEX[repeat], zone);
  if (repeat === "custom" && reminder.custom_mode === "interval") {
    return addInterval(current, intervalAmount(reminder), reminder.custom_unit ?? "days", zone);
  }
  if (repeat === "custom" && reminder.custom_mode === "selected_days") {
    const candidates = selectedDays(reminder.selected_days)
      .filter((day) => day in WEEKDAY_INDEX)
      .map((day) => nextWeekday(current, WEEKDAY_INDEX[day], zone));
    if (candidates.length) {
      return candidates.sort((left, right) => left.getTime() - right.getTime())[0];
    }
  }
  return null;
}

function intervalAmount(reminder: ReminderSchedule) {
  return Math.max(Math.trunc(reminder.custom_interval || 1), 1);
}

/** Minute and hour intervals are fixed elapsed steps, in milliseconds; other repeats have none. */
function elapsedStep(reminder: ReminderSchedule, repeat: string): number | null {
  if (repeat !== "custom" || reminder.custom_mode !== "interval") return null;
  if (reminder.custom_unit === "minutes") return intervalAmount(reminder) * 60_000;
  if (reminder.custom_unit === "hours") return intervalAmount(reminder) * 3_600_000;
  return null;
}

/** Upper bound on repeat steps when skipping missed occurrences (about 27 years of daily repeats). */
const MAX_SKIPPED_OCCURRENCES = 10_000;

/**
 * The occurrence after reminder_time as an ISO string, or null for a one-time reminder.
 * With `now`, occurrences at or before `now` are skipped, so a reminder that repeats faster than the
 * processor runs (or that was missed while the project was paused) sends one email, not one per missed
 * occurrence, and its next time is always in the future.
 */
export function nextReminderTime(reminder: ReminderSchedule, defaultZone?: string, now?: Date): string | null {
  const repeat = reminder.repeat_interval ?? "once";
  if (repeat === "once" || repeat === "none") return null;
  const zone = reminderZone(reminder, defaultZone);
  let next = nextAfter(reminder, repeat, new Date(reminder.reminder_time), zone);
  if (!next) return null;
  if (now) {
    const step = elapsedStep(reminder, repeat);
    if (step && next.getTime() <= now.getTime()) {
      const skipped = Math.floor((now.getTime() - next.getTime()) / step) + 1;
      next = new Date(next.getTime() + skipped * step);
    }
    for (let i = 0; i < MAX_SKIPPED_OCCURRENCES && next.getTime() <= now.getTime(); i += 1) {
      const following = nextAfter(reminder, repeat, next, zone);
      if (!following) break;
      next = following;
    }
  }
  return next.toISOString();
}

/** The reminder time on the patient's clock, e.g. "Monday, 7 December 2026, 7:00 AM". */
export function formatLocalTime(reminder: ReminderSchedule, defaultZone?: string) {
  const zone = reminderZone(reminder, defaultZone);
  const date = new Date(reminder.reminder_time);
  const day = new Intl.DateTimeFormat("en-GB", { timeZone: zone, weekday: "long", day: "numeric", month: "long", year: "numeric" }).format(date);
  const time = new Intl.DateTimeFormat("en-US", { timeZone: zone, hour: "numeric", minute: "2-digit" }).format(date);
  return `${day.replace(/^(\w+) /, "$1, ")}, ${time}`;
}
