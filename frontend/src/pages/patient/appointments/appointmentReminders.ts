import type { AppointmentReminder, ReminderOffset } from "../../../lib/appointments/appointmentsService";

/**
 * Reminder options for the booking form. server-api creates, moves and removes the reminders themselves (rows in
 * public.reminders with linked_item = "appointment:<id>") in the same transaction as booking, rescheduling and
 * cancelling, so this file only describes the choices and the result.
 */

const HOUR_MS = 60 * 60 * 1000;

export type { ReminderOffset };

export const REMINDER_OFFSETS: { id: ReminderOffset; label: string; ms: number }[] = [
  { id: "day", label: "1 day before", ms: 24 * HOUR_MS },
  { id: "hour", label: "1 hour before", ms: HOUR_MS },
];

export type ReminderPrefs = {
  offsets: ReminderOffset[];
  email: boolean;
};

export const DEFAULT_REMINDER_PREFS: ReminderPrefs = { offsets: ["day", "hour"], email: false };

/** Reminders need at least this much lead time; the server skips any that would be sooner. */
const MIN_LEAD_MS = 2 * 60 * 1000;

export function offsetFitsBefore(startsAt: string, offset: ReminderOffset, now = Date.now()) {
  const ms = REMINDER_OFFSETS.find((item) => item.id === offset)?.ms ?? 0;
  return new Date(startsAt).getTime() - ms > now + MIN_LEAD_MS;
}

/** "1 day before and 1 hour before", or null when there are none. */
export function reminderSummary(reminders: AppointmentReminder[]): string | null {
  return reminders.length ? reminders.map((reminder) => reminder.label).join(" and ") : null;
}
