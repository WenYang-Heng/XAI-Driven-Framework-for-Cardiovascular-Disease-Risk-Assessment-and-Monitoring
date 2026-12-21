import { API_BASE_URL } from "../../domain-expert/constants";
import { sessionHeaders } from "../../../lib/supabase";

export type ReminderStatus = "scheduled" | "completed";
export type ReminderRepeat =
  | "once"
  | "daily"
  | "weekly"
  | "custom"
  | "monday"
  | "tuesday"
  | "wednesday"
  | "thursday"
  | "friday"
  | "saturday"
  | "sunday";
export type ReminderCustomMode = "interval" | "selected_days";
export type ReminderCustomUnit = "minutes" | "hours" | "days" | "weeks";

export type ReminderRecord = {
  reminder_id: string;
  user_id: string;
  title: string;
  description?: string | null;
  reminder_time: string;
  linked_item?: string | null;
  repeat_interval: ReminderRepeat;
  custom_mode?: ReminderCustomMode | null;
  custom_interval?: number | null;
  custom_unit?: ReminderCustomUnit | null;
  selected_days?: ReminderRepeat[];
  status: ReminderStatus;
  email_enabled?: boolean;
  /** "none" turns off every notification for this reminder, including the in-app one. */
  notification_channel?: "email" | "in_app" | "none";
  /** IANA timezone the reminder repeats in (the browser's when it was saved). */
  timezone?: string | null;
  completed_at?: string | null;
  created_at?: string;
  updated_at?: string;
};

export type ReminderInput = {
  user_id: string;
  title: string;
  description?: string;
  reminder_time: string;
  linked_item?: string;
  repeat_interval: ReminderRepeat;
  custom_mode?: ReminderCustomMode;
  custom_interval?: number;
  custom_unit?: ReminderCustomUnit;
  selected_days?: ReminderRepeat[];
  /** Server default is true; appointment reminders let the patient opt in. */
  email_enabled?: boolean;
};

/**
 * The browser's timezone, sent with every save so the server's email processor repeats daily and weekday
 * reminders on the patient's local days (07:00 Monday in Malaysia is still Sunday in UTC).
 */
function browserTimezone(): string | undefined {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || undefined;
  } catch {
    return undefined;
  }
}

export async function fetchReminders(userId: string) {
  const response = await fetch(`${API_BASE_URL}/api/reminders/${encodeURIComponent(userId)}`, {
    headers: await sessionHeaders(),
  });
  if (!response.ok) {
    throw new Error("Unable to load reminders.");
  }
  const data = await response.json();
  return (data.items ?? []) as ReminderRecord[];
}

export async function createReminder(payload: ReminderInput) {
  const response = await fetch(`${API_BASE_URL}/api/reminders`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...await sessionHeaders() },
    body: JSON.stringify({ timezone: browserTimezone(), ...payload }),
  });
  if (!response.ok) {
    throw new Error("Unable to create reminder.");
  }
  const data = await response.json();
  return data.reminder as ReminderRecord;
}

export async function completeReminder(reminderId: string, userId: string) {
  const response = await fetch(`${API_BASE_URL}/api/reminders/${encodeURIComponent(reminderId)}?user_id=${encodeURIComponent(userId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...await sessionHeaders() },
    body: JSON.stringify({ status: "completed" }),
  });
  if (!response.ok) {
    throw new Error("Unable to complete reminder.");
  }
  const data = await response.json();
  return data.reminder as ReminderRecord;
}

export async function updateReminder(reminderId: string, userId: string, payload: Partial<ReminderInput> & { status?: ReminderStatus }) {
  const response = await fetch(`${API_BASE_URL}/api/reminders/${encodeURIComponent(reminderId)}?user_id=${encodeURIComponent(userId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...await sessionHeaders() },
    body: JSON.stringify({ timezone: browserTimezone(), ...payload }),
  });
  if (!response.ok) {
    throw new Error("Unable to update reminder.");
  }
  const data = await response.json();
  return data.reminder as ReminderRecord;
}

export async function deleteReminder(reminderId: string, userId: string) {
  const response = await fetch(`${API_BASE_URL}/api/reminders/${encodeURIComponent(reminderId)}?user_id=${encodeURIComponent(userId)}`, {
    method: "DELETE",
    headers: await sessionHeaders(),
  });
  if (!response.ok) {
    throw new Error("Unable to delete reminder.");
  }
}

export async function sendTestReminderEmail(reminderId: string, userId: string, toEmail?: string, recipientName?: string) {
  const response = await fetch(
    `${API_BASE_URL}/api/reminders/${encodeURIComponent(reminderId)}/send-test-email?user_id=${encodeURIComponent(userId)}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json", ...await sessionHeaders() },
      body: JSON.stringify({ to_email: toEmail || null, recipient_name: recipientName || null }),
    },
  );
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(data?.detail || "Unable to send test reminder email.");
  }
  return response.json() as Promise<{
    success: boolean;
    reminder_id: string;
    status: "sent";
    provider: string;
    message_id?: string | null;
    to: string;
    subject: string;
    body: string;
  }>;
}
