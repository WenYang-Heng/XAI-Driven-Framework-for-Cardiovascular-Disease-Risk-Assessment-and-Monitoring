import { formatLongDate, formatTime } from "../../../components/scheduling/format";
import type { Appointment, Doctor } from "../../../lib/appointments/appointmentsService";
import {
  createReminder,
  deleteReminder,
  fetchReminders,
  updateReminder,
  type ReminderRecord,
} from "../reminders/reminderApi";

/**
 * Appointment reminders are real reminders (server-api) linked to a demo appointment through
 * `linked_item = "appointment:<id>"`. Booking creates them, rescheduling moves them and
 * cancelling removes them. Appointments themselves still live in demo mode (this browser).
 */

const HOUR_MS = 60 * 60 * 1000;
const LINK_PREFIX = "appointment:";

export type ReminderOffset = "day" | "hour";

export const REMINDER_OFFSETS: { id: ReminderOffset; label: string; ms: number }[] = [
  { id: "day", label: "1 day before", ms: 24 * HOUR_MS },
  { id: "hour", label: "1 hour before", ms: HOUR_MS },
];

export type ReminderPrefs = {
  offsets: ReminderOffset[];
  email: boolean;
};

export const DEFAULT_REMINDER_PREFS: ReminderPrefs = { offsets: ["day", "hour"], email: false };

/** Reminders need at least this much lead time so they are not created in the past. */
const MIN_LEAD_MS = 2 * 60 * 1000;

export function offsetFitsBefore(startsAt: string, offset: ReminderOffset, now = Date.now()) {
  const ms = REMINDER_OFFSETS.find((item) => item.id === offset)?.ms ?? 0;
  return new Date(startsAt).getTime() - ms > now + MIN_LEAD_MS;
}

const linkFor = (appointmentId: string) => `${LINK_PREFIX}${appointmentId}`;

function details(appointment: Appointment, doctor: Doctor, label: string) {
  return {
    title: `Appointment with ${doctor.full_name}`,
    description: `${label}: ${formatLongDate(appointment.starts_at)} at ${formatTime(appointment.starts_at)}, ${doctor.clinic_name}.`,
  };
}

/** Creates the chosen reminders. Returns the labels of the ones created (offsets in the past are skipped). */
export async function createAppointmentReminders(
  userId: string,
  appointment: Appointment,
  doctor: Doctor,
  prefs: ReminderPrefs,
): Promise<string[]> {
  const created: string[] = [];
  for (const offset of REMINDER_OFFSETS) {
    if (!prefs.offsets.includes(offset.id) || !offsetFitsBefore(appointment.starts_at, offset.id)) continue;
    await createReminder({
      user_id: userId,
      ...details(appointment, doctor, offset.label),
      reminder_time: new Date(new Date(appointment.starts_at).getTime() - offset.ms).toISOString(),
      linked_item: linkFor(appointment.appointment_id),
      repeat_interval: "once",
      email_enabled: prefs.email,
    });
    created.push(offset.label);
  }
  return created;
}

async function linkedReminders(userId: string, appointmentId: string): Promise<ReminderRecord[]> {
  const reminders = await fetchReminders(userId);
  return reminders.filter((reminder) => reminder.linked_item === linkFor(appointmentId) && reminder.status === "scheduled");
}

/**
 * Moves reminders from the old appointment to its replacement, keeping the same lead time
 * and email setting. A reminder whose new time has already passed is removed.
 */
export async function moveAppointmentReminders(
  userId: string,
  original: Appointment,
  replacement: Appointment,
  doctor: Doctor,
): Promise<string[]> {
  const moved: string[] = [];
  for (const reminder of await linkedReminders(userId, original.appointment_id)) {
    const lead = new Date(original.starts_at).getTime() - new Date(reminder.reminder_time).getTime();
    const nextTime = new Date(replacement.starts_at).getTime() - lead;
    if (nextTime <= Date.now() + MIN_LEAD_MS) {
      await deleteReminder(reminder.reminder_id, userId);
      continue;
    }
    const label = REMINDER_OFFSETS.find((offset) => Math.abs(offset.ms - lead) < 60 * 1000)?.label ?? "Reminder";
    await updateReminder(reminder.reminder_id, userId, {
      ...details(replacement, doctor, label),
      reminder_time: new Date(nextTime).toISOString(),
      linked_item: linkFor(replacement.appointment_id),
    });
    moved.push(label);
  }
  return moved;
}

export async function removeAppointmentReminders(userId: string, appointmentId: string) {
  for (const reminder of await linkedReminders(userId, appointmentId)) {
    await deleteReminder(reminder.reminder_id, userId);
  }
}

/**
 * Removes future reminders for appointments this browser knows are no longer happening
 * (e.g. the doctor cancelled the visit). Only appointments in `ended` are touched: in demo
 * mode another device cannot see this browser's bookings, so "not found" must not mean "gone".
 * Returns true when anything was removed.
 */
export async function removeStaleAppointmentReminders(userId: string, ended: Appointment[]) {
  const stale = new Set(
    ended.filter((appointment) => appointment.status !== "scheduled").map((appointment) => linkFor(appointment.appointment_id)),
  );
  if (!stale.size) return false;
  const now = Date.now();
  const toRemove = (await fetchReminders(userId)).filter(
    (reminder) =>
      reminder.status === "scheduled" &&
      reminder.linked_item !== null &&
      reminder.linked_item !== undefined &&
      stale.has(reminder.linked_item) &&
      new Date(reminder.reminder_time).getTime() > now,
  );
  for (const reminder of toRemove) {
    await deleteReminder(reminder.reminder_id, userId);
  }
  return toRemove.length > 0;
}
