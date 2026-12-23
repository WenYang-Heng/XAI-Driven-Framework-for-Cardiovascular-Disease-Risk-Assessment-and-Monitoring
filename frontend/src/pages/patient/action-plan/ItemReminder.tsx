import { useState } from "react";
import { addDays, format } from "date-fns";
import { BellPlus, BellRing, Check, Loader2 } from "lucide-react";
import { formatDayDate, formatTime } from "../../../components/scheduling/format";
import { Button } from "../../../components/ui/Button";
import { createReminder, deleteReminder, type ReminderInput, type ReminderRecord, type ReminderRepeat } from "../reminders/reminderApi";
import { daysLabel } from "./progress";
import type { PlanItem, Weekday } from "./types";

type RepeatChoice = "suggested" | "once" | "daily" | "weekdays" | "weekly";

const REPEAT_OPTIONS: { value: RepeatChoice; label: string }[] = [
  { value: "daily", label: "Every day" },
  { value: "weekdays", label: "Weekdays" },
  { value: "weekly", label: "Once a week" },
  { value: "once", label: "Just once" },
];

const WEEKDAYS: ReminderRepeat[] = ["monday", "tuesday", "wednesday", "thursday", "friday"];

export const actionItemLink = (itemId: string) => `action_item:${itemId}`;

/** Default reminder time of day for reminders set automatically. */
const DEFAULT_REMINDER_TIME = "08:00";

/**
 * The reminder set automatically when reminders are on by default: from tomorrow morning, on the action's
 * suggested days (a one-off task gets a single reminder). Email stays off; the user can change or remove it.
 */
export function defaultReminderFor(item: PlanItem, userId: string): ReminderInput {
  const start = new Date(`${format(addDays(new Date(), 1), "yyyy-MM-dd")}T${DEFAULT_REMINDER_TIME}`);
  const days = item.goal?.suggestedDays ?? [];
  return {
    user_id: userId,
    title: item.title.slice(0, 160),
    description: `Next step: ${item.nextStep}`.slice(0, 500),
    reminder_time: start.toISOString(),
    linked_item: actionItemLink(item.id),
    email_enabled: false,
    ...(days.length
      ? { repeat_interval: "custom" as const, custom_mode: "selected_days" as const, selected_days: days }
      : { repeat_interval: "once" as ReminderRepeat }),
  };
}

/** Scheduled reminders linked to an action (created with "Remind me"). */
export function remindersFor(reminders: ReminderRecord[], itemId: string) {
  return reminders.filter((reminder) => reminder.linked_item === actionItemLink(itemId) && reminder.status === "scheduled");
}

function describe(reminder: ReminderRecord) {
  const time = formatTime(reminder.reminder_time);
  if (reminder.repeat_interval === "daily") return `Every day at ${time}`;
  if (reminder.repeat_interval === "weekly") return `Weekly on ${format(new Date(reminder.reminder_time), "EEEE")} at ${time}`;
  if (reminder.repeat_interval === "custom" && reminder.selected_days?.length) {
    const days = reminder.selected_days as Weekday[];
    return reminder.selected_days.length === 5 && !days.includes("saturday") && !days.includes("sunday")
      ? `Weekdays at ${time}`
      : `${daysLabel(days)} at ${time}`;
  }
  return `${formatDayDate(reminder.reminder_time)} at ${time}`;
}

/** "Remind me" for one action: creates a reminder from its next step, linked to the action. */
export function ItemReminder({
  item,
  userId,
  reminders,
  onChanged,
}: {
  item: PlanItem;
  userId: string;
  reminders: ReminderRecord[];
  onChanged?: () => void;
}) {
  const existing = remindersFor(reminders, item.id)[0];
  const [open, setOpen] = useState(false);
  const [date, setDate] = useState(() => format(addDays(new Date(), 1), "yyyy-MM-dd"));
  const [time, setTime] = useState("08:00");
  const suggestedDays = item.goal?.suggestedDays ?? [];
  const [repeat, setRepeat] = useState<RepeatChoice>(suggestedDays.length ? "suggested" : "daily");
  const repeatOptions = suggestedDays.length
    ? [{ value: "suggested" as const, label: `On ${daysLabel(suggestedDays)}` }, ...REPEAT_OPTIONS]
    : REPEAT_OPTIONS;
  const [email, setEmail] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      onChanged?.();
      setOpen(false);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  };

  if (existing) {
    return (
      <div role="status" className="flex min-h-11 flex-wrap items-center gap-2 rounded-2xl bg-cyan-50 px-3 py-1.5 text-sm text-cyan-900 ring-1 ring-cyan-200">
        <BellRing aria-hidden="true" className="h-4 w-4 text-cyan-700" />
        <span className="inline-flex items-center gap-1 font-semibold">
          Reminder set
          <Check aria-hidden="true" className="h-3.5 w-3.5" />
        </span>
        <span className="text-cyan-800">· {describe(existing)}</span>
        <button
          type="button"
          disabled={busy}
          onClick={() => run(() => deleteReminder(existing.reminder_id, userId))}
          aria-label={`Remove reminder for ${item.title}`}
          className="ml-auto rounded-lg px-2 py-1 text-xs font-semibold text-slate-600 transition hover:bg-red-50 hover:text-red-700 disabled:opacity-60"
        >
          {busy ? "Removing…" : "Remove"}
        </button>
        {error ? <p className="w-full text-xs text-red-700">{error}</p> : null}
      </div>
    );
  }

  if (!open) {
    return (
      <Button variant="secondary" onClick={() => setOpen(true)}>
        <BellPlus aria-hidden="true" className="h-4 w-4" />
        Remind me
      </Button>
    );
  }

  const save = () => {
    const start = new Date(`${date}T${time}`);
    if (Number.isNaN(start.getTime()) || start.getTime() <= Date.now()) {
      setError("Choose a time in the future.");
      return;
    }
    void run(() =>
      createReminder({
        user_id: userId,
        title: item.title.slice(0, 160),
        description: `Next step: ${item.nextStep}`.slice(0, 500),
        reminder_time: start.toISOString(),
        linked_item: actionItemLink(item.id),
        email_enabled: email,
        ...(repeat === "suggested" || repeat === "weekdays"
          ? {
              repeat_interval: "custom" as const,
              custom_mode: "selected_days" as const,
              selected_days: repeat === "suggested" ? suggestedDays : WEEKDAYS,
            }
          : { repeat_interval: repeat }),
      }),
    );
  };

  return (
    <div className="grid w-full gap-3 rounded-2xl border border-slate-200 bg-white p-4 motion-safe:animate-rise-in">
      <p className="flex items-center gap-2 text-sm font-semibold text-slate-900">
        <BellPlus aria-hidden="true" className="h-4 w-4 text-cyan-700" />
        Reminder: <span className="font-normal text-slate-600">{item.goal?.target || item.title}</span>
      </p>
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="grid gap-1 text-xs font-semibold text-slate-600">
          Starting
          <input className="form-input" type="date" min={format(new Date(), "yyyy-MM-dd")} value={date} onChange={(event) => setDate(event.target.value)} />
        </label>
        <label className="grid gap-1 text-xs font-semibold text-slate-600">
          At
          <input className="form-input" type="time" value={time} onChange={(event) => setTime(event.target.value)} />
        </label>
        <label className="grid gap-1 text-xs font-semibold text-slate-600">
          Repeat
          <select className="form-input" value={repeat} onChange={(event) => setRepeat(event.target.value as RepeatChoice)}>
            {repeatOptions.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <label className="flex items-center gap-2 text-sm text-slate-700">
        <input type="checkbox" className="h-4 w-4 accent-cyan-700" checked={email} onChange={() => setEmail((value) => !value)} />
        Also email me
      </label>
      {error ? <p className="text-sm text-red-700">{error}</p> : null}
      <div className="flex flex-wrap justify-end gap-2">
        <Button type="button" variant="ghost" onClick={() => setOpen(false)} disabled={busy}>
          Cancel
        </Button>
        <Button type="button" onClick={save} disabled={busy}>
          {busy ? <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" /> : <BellRing aria-hidden="true" className="h-4 w-4" />}
          Save
        </Button>
      </div>
    </div>
  );
}
