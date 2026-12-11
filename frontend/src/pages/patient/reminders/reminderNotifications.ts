import type { ReminderRecord } from "./reminderApi";
import { latestOccurrence } from "./reminderDisplay";

/**
 * In-app reminder notifications while the app is open. Email reminders are sent by the server
 * (POST /api/reminders/process-due); this side only watches the patient's own reminder list.
 *
 * A reminder is shown once per occurrence, when that occurrence fell due in the last LOOKBACK_MS.
 * The lookback lets a patient who opens the app a few minutes late still see what just came due,
 * and covers background tabs, where browsers slow timers down to about once a minute.
 */
export const LOOKBACK_MS = 10 * 60 * 1000;

export type DueReminder = {
  /** `${reminder_id}@${occurrence ISO}`: one key per occurrence, so a daily reminder shows again tomorrow. */
  key: string;
  reminder: ReminderRecord;
  dueAt: Date;
};

export function occurrenceKey(reminderId: string, dueAt: Date) {
  return `${reminderId}@${dueAt.toISOString()}`;
}

/** Occurrences that fell due within the lookback window and have not been shown yet, oldest first. */
export function dueReminders(reminders: ReminderRecord[], shown: ReadonlySet<string>, now = Date.now()): DueReminder[] {
  const due: DueReminder[] = [];
  for (const reminder of reminders) {
    if (reminder.status !== "scheduled" || reminder.notification_channel === "none") continue;
    const dueAt = latestOccurrence(reminder, now);
    if (!dueAt || dueAt.getTime() <= now - LOOKBACK_MS) continue;
    const key = occurrenceKey(reminder.reminder_id, dueAt);
    if (!shown.has(key)) due.push({ key, reminder, dueAt });
  }
  return due.sort((a, b) => a.dueAt.getTime() - b.dueAt.getTime());
}

const MAX_SHOWN_KEYS = 200;
const shownStorageKey = (userId: string) => `cardioxai:shown-reminders:${userId}`;

/** Occurrences already shown to this user on this device; kept so a page reload doesn't show them again. */
export function loadShownKeys(userId: string): Set<string> {
  try {
    const stored = JSON.parse(localStorage.getItem(shownStorageKey(userId)) ?? "[]");
    return new Set(Array.isArray(stored) ? stored.filter((item) => typeof item === "string") : []);
  } catch {
    return new Set();
  }
}

export function saveShownKeys(userId: string, keys: Set<string>) {
  try {
    localStorage.setItem(shownStorageKey(userId), JSON.stringify([...keys].slice(-MAX_SHOWN_KEYS)));
  } catch {
    // Storage full or blocked (private mode): notifications still work for this session.
  }
}

export type BrowserNotificationState = NotificationPermission | "unsupported";

export function browserNotificationState(): BrowserNotificationState {
  return typeof window !== "undefined" && "Notification" in window ? Notification.permission : "unsupported";
}
