import { addDays, addHours, addMinutes, addWeeks, differenceInCalendarDays } from "date-fns";
import { Activity, Bell, CalendarDays, ClipboardList, Footprints, HeartPulse, Pill, Utensils } from "lucide-react";
import type { ReminderRecord, ReminderRepeat } from "./reminderApi";

/** What a reminder is about; drives its icon, tint and which actions make sense. */
export type ReminderKind = "appointment" | "reassessment" | "activity" | "blood_pressure" | "medication" | "diet" | "action_plan" | "general";

export const KIND_META: Record<ReminderKind, { label: string; icon: typeof Bell; tint: string }> = {
  appointment: { label: "Appointment", icon: CalendarDays, tint: "bg-cyan-50 text-cyan-800 ring-cyan-100" },
  reassessment: { label: "Risk re-check", icon: HeartPulse, tint: "bg-rose-50 text-rose-700 ring-rose-100" },
  activity: { label: "Activity", icon: Footprints, tint: "bg-emerald-50 text-emerald-800 ring-emerald-100" },
  blood_pressure: { label: "Blood pressure", icon: Activity, tint: "bg-rose-50 text-rose-700 ring-rose-100" },
  medication: { label: "Medication", icon: Pill, tint: "bg-violet-50 text-violet-700 ring-violet-100" },
  diet: { label: "Diet", icon: Utensils, tint: "bg-amber-50 text-amber-800 ring-amber-100" },
  action_plan: { label: "Action plan", icon: ClipboardList, tint: "bg-indigo-50 text-indigo-700 ring-indigo-100" },
  general: { label: "Reminder", icon: Bell, tint: "bg-slate-100 text-slate-700 ring-slate-200" },
};

const KEYWORDS: [ReminderKind, RegExp][] = [
  ["medication", /\b(medic\w*|pills?|tablets?|dose|statin)\b/i],
  ["blood_pressure", /\b(blood pressure|bp)\b/i],
  ["activity", /\b(walk\w*|run\w*|jog\w*|exercis\w*|steps?|swim\w*|cycl\w*|bike|yoga|stretch\w*|workout|active)\b/i],
  ["diet", /\b(eat\w*|diet|meals?|salt|sugar|water|fruits?|veg\w*|food|breakfast|lunch|dinner|snacks?)\b/i],
];

export function reminderKind(reminder: ReminderRecord): ReminderKind {
  const link = reminder.linked_item ?? "";
  if (link.startsWith("appointment:")) return "appointment";
  if (link.startsWith("reassessment:")) return "reassessment";
  // The title decides first; the description only breaks a tie. Action reminders' descriptions start
  // "Next step: …", so that prefix is dropped before matching (otherwise "step" reads as activity).
  const description = (reminder.description ?? "").replace(/^next step:\s*/i, "");
  const match =
    KEYWORDS.find(([, pattern]) => pattern.test(reminder.title)) ?? KEYWORDS.find(([, pattern]) => pattern.test(description));
  if (match) return match[0];
  if (link.startsWith("action_item:")) return "action_plan";
  return "general";
}

/** A minute of grace so a reminder that is firing right now isn't shown as overdue. */
const GRACE_MS = 60 * 1000;

export function splitReminders(reminders: ReminderRecord[], now = Date.now()) {
  const time = (reminder: ReminderRecord) => new Date(reminder.reminder_time).getTime();
  const scheduled = reminders.filter((reminder) => reminder.status === "scheduled");
  return {
    overdue: scheduled.filter((reminder) => time(reminder) < now - GRACE_MS).sort((a, b) => time(b) - time(a)),
    upcoming: scheduled.filter((reminder) => time(reminder) >= now - GRACE_MS).sort((a, b) => time(a) - time(b)),
    done: reminders
      .filter((reminder) => reminder.status === "completed")
      .sort((a, b) => (b.completed_at ?? b.updated_at ?? "").localeCompare(a.completed_at ?? a.updated_at ?? "")),
  };
}

/** Badge for an upcoming reminder, only when it says something the list doesn't: "In 25 min", "Today", "Tomorrow". */
export function soonLabel(iso: string, now = new Date()): string | null {
  const start = new Date(iso);
  const minutes = Math.round((start.getTime() - now.getTime()) / 60000);
  if (minutes >= 0 && minutes < 60) return minutes <= 1 ? "Now" : `In ${minutes} min`;
  const days = differenceInCalendarDays(start, now);
  if (days === 0) return "Today";
  if (days === 1) return "Tomorrow";
  return null;
}

const WEEKDAYS: ReminderRepeat[] = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];
const SHORT_DAY: Partial<Record<ReminderRepeat, string>> = {
  monday: "Mon", tuesday: "Tue", wednesday: "Wed", thursday: "Thu", friday: "Fri", saturday: "Sat", sunday: "Sun",
};

export function repeatText(reminder: ReminderRecord): string {
  const repeat = reminder.repeat_interval;
  if (repeat === "once") return "One-time";
  if (repeat === "daily") return "Every day";
  if (repeat === "weekly") return "Every week";
  if (repeat === "custom") {
    if (reminder.custom_mode === "selected_days" && reminder.selected_days?.length) {
      return reminder.selected_days.map((day) => SHORT_DAY[day] ?? day).join(", ");
    }
    const n = reminder.custom_interval ?? 1;
    const unit = reminder.custom_unit ?? "days";
    return n === 1 ? `Every ${unit.replace(/s$/, "")}` : `Every ${n} ${unit}`;
  }
  return `Every ${repeat.charAt(0).toUpperCase()}${repeat.slice(1)}`;
}

/** The next time strictly after `from` on the given weekdays (0 = Sunday), keeping the time of day. */
function nextOnWeekdays(from: Date, weekdays: number[]): Date | null {
  if (!weekdays.length) return null;
  for (let step = 1; step <= 7; step += 1) {
    const candidate = addDays(from, step);
    if (weekdays.includes(candidate.getDay())) return candidate;
  }
  return null;
}

function nextAfter(reminder: ReminderRecord, from: Date): Date | null {
  const repeat = reminder.repeat_interval;
  if (repeat === "daily") return addDays(from, 1);
  if (repeat === "weekly") return addWeeks(from, 1);
  if (WEEKDAYS.includes(repeat)) return nextOnWeekdays(from, [WEEKDAYS.indexOf(repeat)]);
  if (repeat === "custom") {
    if (reminder.custom_mode === "selected_days") {
      return nextOnWeekdays(from, (reminder.selected_days ?? []).map((day) => WEEKDAYS.indexOf(day)).filter((index) => index >= 0));
    }
    const n = Math.max(1, reminder.custom_interval ?? 1);
    const unit = reminder.custom_unit ?? "days";
    if (unit === "minutes") return addMinutes(from, n);
    if (unit === "hours") return addHours(from, n);
    if (unit === "weeks") return addWeeks(from, n);
    return addDays(from, n);
  }
  return null;
}

/**
 * For a repeating reminder: its first occurrence after now (same schedule and time of day).
 * Null for one-time reminders. Mirrors the server's recurrence rules in services/storage.py.
 */
export function nextOccurrence(reminder: ReminderRecord, now = Date.now()): Date | null {
  let next = nextAfter(reminder, new Date(reminder.reminder_time));
  for (let guard = 0; next && next.getTime() <= now && guard < 5000; guard += 1) {
    next = nextAfter(reminder, next);
  }
  return next && next.getTime() > now ? next : null;
}

/**
 * The most recent occurrence at or before `now`: the reminder time itself for a one-time reminder, or the
 * last repeat that has already come round. Null when the reminder's first time is still in the future.
 */
export function latestOccurrence(reminder: ReminderRecord, now = Date.now()): Date | null {
  let latest = new Date(reminder.reminder_time);
  if (Number.isNaN(latest.getTime()) || latest.getTime() > now) return null;
  for (let guard = 0; guard < 5000; guard += 1) {
    const next = nextAfter(reminder, latest);
    if (!next || next.getTime() > now) break;
    latest = next;
  }
  return latest;
}

const APPOINTMENT_OFFSETS: { pattern: RegExp; ms: number }[] = [
  { pattern: /^1 hour before/i, ms: 60 * 60 * 1000 },
  { pattern: /^1 day before/i, ms: 24 * 60 * 60 * 1000 },
];

/**
 * Appointment reminders are created 1 day or 1 hour before the session (appointments/appointmentReminders.ts)
 * with a description starting "1 hour before: …". Recover the session time from that lead time, so the row can
 * show the session's own date and time, which matches the Appointments page exactly.
 */
export function appointmentSession(reminder: ReminderRecord): { startsAt: Date; leadLabel: string } | null {
  const description = reminder.description ?? "";
  const offset = APPOINTMENT_OFFSETS.find((item) => item.pattern.test(description));
  if (!offset) return null;
  return {
    startsAt: new Date(new Date(reminder.reminder_time).getTime() + offset.ms),
    leadLabel: description.split(":")[0],
  };
}

/** Clinic named in an appointment reminder's description ("…, Universiti Malaya Medical Centre."), if any. */
export function appointmentPlace(reminder: ReminderRecord): string | null {
  const match = /,\s*([^,]+?)\.?$/.exec(reminder.description ?? "");
  return match ? match[1] : null;
}

/** Suggests a repeat schedule when the title says so, e.g. "Daily walk" or "Every Monday weigh-in". */
export function suggestedRepeat(title: string): ReminderRepeat | null {
  if (/\b(daily|every ?day|each day)\b/i.test(title)) return "daily";
  if (/\b(weekly|every ?week|each week)\b/i.test(title)) return "weekly";
  const day = /\b(?:every|each) (monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b/i.exec(title);
  return day ? (day[1].toLowerCase() as ReminderRepeat) : null;
}
