import { useEffect, useMemo, useState } from "react";
import {
  Bell,
  CalendarClock,
  CalendarDays,
  Check,
  CheckCircle2,
  ChevronDown,
  Clock3,
  Edit3,
  Plus,
  Repeat,
  Trash2,
  X,
} from "lucide-react";
import { Badge } from "../../../components/ui/Badge";
import { Button } from "../../../components/ui/Button";
import { Card, CardHeader } from "../../../components/ui/Card";
import { SURFACE } from "../../../components/ui/surface";
import { formatDate, formatTime } from "../../../components/scheduling/format";
import {
  createReminder,
  deleteReminder,
  sendTestReminderEmail,
  updateReminder,
  type ReminderRecord,
  type ReminderCustomMode,
  type ReminderCustomUnit,
  type ReminderRepeat,
} from "./reminderApi";
import {
  KIND_META,
  appointmentPlace,
  appointmentSession,
  nextOccurrence,
  reminderKind,
  repeatText,
  soonLabel,
  splitReminders,
  suggestedRepeat,
} from "./reminderDisplay";
import { BrowserNotificationSetting } from "./ReminderNotifier";

type RemindersPageProps = {
  userId?: string;
  reminders: ReminderRecord[];
  onRefresh: () => Promise<void>;
  /** Opens the Appointments page; appointment reminders link there instead of being edited here. */
  onOpenAppointments?: () => void;
  /** Open the "New reminder" form on arrival (e.g. "Set a reminder" from the chatbot). */
  startCreate?: boolean;
  onCreateStarted?: () => void;
};

const daysOfWeek = [
  { value: "monday", label: "Monday" },
  { value: "tuesday", label: "Tuesday" },
  { value: "wednesday", label: "Wednesday" },
  { value: "thursday", label: "Thursday" },
  { value: "friday", label: "Friday" },
  { value: "saturday", label: "Saturday" },
  { value: "sunday", label: "Sunday" },
] as const;

const repeatOptions: { value: ReminderRepeat; label: string }[] = [
  { value: "once", label: "Once" },
  { value: "daily", label: "Daily" },
  { value: "weekly", label: "Weekly" },
  { value: "custom", label: "Custom" },
  ...daysOfWeek,
];

const demoReminderEmailDelayMs = 5000;
const demoReminderEmailTo = import.meta.env.VITE_DEMO_REMINDER_EMAIL_TO as string | undefined;
const demoReminderRecipientName = "Wen Yang";

export function RemindersPage({ userId, reminders, onRefresh, onOpenAppointments, startCreate, onCreateStarted }: RemindersPageProps) {
  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [editingReminder, setEditingReminder] = useState<ReminderRecord | null>(null);
  const [deletingReminder, setDeletingReminder] = useState<ReminderRecord | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [showDone, setShowDone] = useState(false);

  const { overdue, upcoming, done } = useMemo(() => splitReminders(reminders), [reminders]);
  const metrics = useMemo(() => reminderMetrics(upcoming), [upcoming]);

  useEffect(() => {
    if (!startCreate) return;
    setEditingReminder(null);
    setIsCreateOpen(true);
    onCreateStarted?.();
  }, [startCreate, onCreateStarted]);

  function openCreateReminder() {
    setEditingReminder(null);
    setIsCreateOpen(true);
  }

  function openEditReminder(reminder: ReminderRecord) {
    setEditingReminder(reminder);
    setIsCreateOpen(true);
  }

  /**
   * One-time and appointment reminders are marked completed. A repeating reminder moves on to its
   * next occurrence instead, so ticking off today's walk doesn't stop tomorrow's reminder.
   */
  async function markDone(reminder: ReminderRecord) {
    if (!userId) {
      setError("Sign in before updating reminders.");
      return;
    }
    setBusyId(reminder.reminder_id);
    setError(null);
    setMessage(null);
    try {
      const next = reminderKind(reminder) === "appointment" ? null : nextOccurrence(reminder);
      if (next) {
        await updateReminder(reminder.reminder_id, userId, { reminder_time: next.toISOString() });
        setMessage(`${reminder.title}: done. Next reminder ${formatDate(next)} at ${formatTime(next.toISOString())}.`);
      } else {
        await updateReminder(reminder.reminder_id, userId, { status: "completed" });
        setMessage(`${reminder.title}: marked as done.`);
      }
      await onRefresh();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to update reminder.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleDelete() {
    if (!userId) {
      setError("Sign in before deleting reminders.");
      return;
    }
    if (!deletingReminder) {
      return;
    }
    setIsDeleting(true);
    setError(null);
    setMessage(null);
    try {
      await deleteReminder(deletingReminder.reminder_id, userId);
      await onRefresh();
      setDeletingReminder(null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to delete reminder.");
    } finally {
      setIsDeleting(false);
    }
  }

  const rowProps = (reminder: ReminderRecord) => ({
    reminder,
    busy: busyId === reminder.reminder_id,
    onDone: () => void markDone(reminder),
    onEdit: () => openEditReminder(reminder),
    onDelete: () => setDeletingReminder(reminder),
    onOpenAppointments,
  });

  return (
    <section className="mx-auto grid w-full max-w-6xl gap-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="max-w-3xl">
          <h2 className="text-3xl font-bold tracking-tight text-slate-950 md:text-4xl">Reminders</h2>
          <p className="mt-3 text-base leading-7 text-slate-600">
            Health actions you've scheduled, plus reminders for your booked appointments.
          </p>
          <div className="mt-3">
            <BrowserNotificationSetting />
          </div>
        </div>
        <Button onClick={() => openCreateReminder()} className="shrink-0">
          <Plus aria-hidden="true" className="h-4 w-4" />
          New reminder
        </Button>
      </div>

      <div className="grid grid-cols-3 gap-2 sm:gap-3">
        <ReminderMetric icon={Bell} label="Due today" value={metrics.today} />
        <ReminderMetric icon={CalendarClock} label="Next 7 days" value={metrics.thisWeek} />
        <ReminderMetric icon={Repeat} label="Repeating" value={metrics.repeating} />
      </div>

      {error ? (
        <div role="alert" className="rounded-2xl border border-red-100 bg-red-50 p-4 text-sm leading-6 text-red-700">
          {error}
        </div>
      ) : null}
      {message ? (
        <div role="status" className="rounded-2xl border border-emerald-100 bg-emerald-50 p-4 text-sm leading-6 text-emerald-800">
          {message}
        </div>
      ) : null}

      {overdue.length ? (
        <ReminderSection
          title="Needs attention"
          subtitle="These reminder times have passed. Mark them done, move them to a new time or delete them."
        >
          {overdue.map((reminder) => (
            <ReminderRow key={reminder.reminder_id} {...rowProps(reminder)} overdue />
          ))}
        </ReminderSection>
      ) : null}

      <ReminderSection title="Upcoming" subtitle="Soonest first.">
        {upcoming.length ? (
          upcoming.map((reminder) => <ReminderRow key={reminder.reminder_id} {...rowProps(reminder)} />)
        ) : (
          <li className="py-2">
            <p className="font-semibold text-slate-900">Nothing scheduled</p>
            <p className="mt-1 text-sm leading-6 text-slate-600">
              Create a reminder for one practical action, such as a walk, a blood pressure check or a weekly review.
            </p>
          </li>
        )}
      </ReminderSection>

      {done.length ? (
        <div className={`${SURFACE} p-2`}>
          <button
            type="button"
            aria-expanded={showDone}
            aria-controls="reminders-done"
            onClick={() => setShowDone((value) => !value)}
            className="flex w-full items-center justify-between gap-3 rounded-2xl px-3 py-3 text-left transition hover:bg-slate-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 sm:px-4"
          >
            <span>
              <span className="block font-semibold text-slate-950">Done</span>
              <span className="block text-sm text-slate-600">
                {done.length} completed {done.length === 1 ? "reminder" : "reminders"}
              </span>
            </span>
            <span className="flex items-center gap-1.5 text-sm font-semibold text-cyan-700">
              {showDone ? "Hide" : "Show"}
              <ChevronDown aria-hidden="true" className={`h-4 w-4 motion-safe:transition-transform ${showDone ? "rotate-180" : ""}`} />
            </span>
          </button>
          {showDone ? (
            <ul id="reminders-done" className="mx-3 mb-2 divide-y divide-slate-100 border-t border-slate-100 sm:mx-4">
              {done.map((reminder) => (
                <ReminderRow key={reminder.reminder_id} {...rowProps(reminder)} />
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      {isCreateOpen ? (
        <CreateReminderModal
          key={editingReminder?.reminder_id ?? "blank"}
          userId={userId}
          reminder={editingReminder}
          onCreated={async () => {
            await onRefresh();
            setIsCreateOpen(false);
            setEditingReminder(null);
          }}
          onClose={() => {
            setIsCreateOpen(false);
            setEditingReminder(null);
          }}
        />
      ) : null}
      {deletingReminder ? (
        <DeleteReminderModal
          reminder={deletingReminder}
          isDeleting={isDeleting}
          onClose={() => {
            if (!isDeleting) {
              setDeletingReminder(null);
            }
          }}
          onConfirm={handleDelete}
        />
      ) : null}
    </section>
  );
}

function DeleteReminderModal({
  reminder,
  isDeleting,
  onClose,
  onConfirm,
}: {
  reminder: ReminderRecord;
  isDeleting: boolean;
  onClose: () => void;
  onConfirm: () => void;
}) {
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/45 px-4 py-8 backdrop-blur-sm">
      <div className="w-full max-w-2xl rounded-[28px] bg-white p-7 text-center shadow-2xl md:p-10">
        <span className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-red-50 text-red-500">
          <Trash2 className="h-6 w-6" />
        </span>
        <div className="mt-5">
          <h2 className="text-xl font-bold tracking-tight text-slate-950 md:text-2xl">
            Are you sure you want to delete this reminder?
          </h2>
          <p className="mt-3 text-sm leading-6 text-slate-600">
            This will delete <span className="font-semibold text-slate-900">{reminder.title}</span>.
          </p>
        </div>
        <div className="mt-6 grid grid-cols-2 gap-3">
          <button
            type="button"
            disabled={isDeleting}
            onClick={onClose}
            className="inline-flex h-11 items-center justify-center rounded-2xl border border-slate-200 bg-slate-100 px-5 text-sm font-semibold text-slate-700 transition hover:bg-slate-200 disabled:cursor-not-allowed disabled:opacity-70"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={isDeleting}
            onClick={onConfirm}
            className="inline-flex h-11 items-center justify-center rounded-2xl border border-red-100 bg-red-100 px-5 text-sm font-semibold text-red-700 shadow-sm transition hover:bg-red-200 disabled:cursor-not-allowed disabled:opacity-70"
          >
            {isDeleting ? "Deleting..." : "Delete reminder"}
          </button>
        </div>
      </div>
    </div>
  );
}

function CreateReminderModal({
  userId,
  reminder,
  onCreated,
  onClose,
}: {
  userId?: string;
  reminder?: ReminderRecord | null;
  onCreated: () => Promise<void>;
  onClose: () => void;
}) {
  const initialDateTime = reminder ? new Date(reminder.reminder_time) : getMinimumReminderDateTime();
  const normalizedInitial = normalizeReminderDateTime(initialDateTime);
  const [title, setTitle] = useState(reminder?.title ?? "");
  const [date, setDate] = useState(() => formatDateInput(normalizedInitial));
  const [time, setTime] = useState(() => formatTimeInput(normalizedInitial));
  const [repeat, setRepeat] = useState<ReminderRepeat>(reminder?.repeat_interval ?? "once");
  const [customMode, setCustomMode] = useState<ReminderCustomMode>(reminder?.custom_mode ?? "interval");
  const [customInterval, setCustomInterval] = useState(() => String(reminder?.custom_interval ?? 1));
  const [customUnit, setCustomUnit] = useState<ReminderCustomUnit>(reminder?.custom_unit ?? "days");
  const [selectedDays, setSelectedDays] = useState<ReminderRepeat[]>(reminder?.selected_days ?? []);
  const [isDaysOpen, setIsDaysOpen] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const minimumDateTime = getMinimumReminderDateTime();
  // "Daily walk" set to "Once" is almost always a mistake, so offer the matching schedule.
  const suggestion = suggestedRepeat(title);

  function handleRepeatChange(value: ReminderRepeat) {
    setRepeat(value);
    if (value !== "custom") {
      setCustomMode("interval");
      setCustomInterval("1");
      setCustomUnit("days");
      setSelectedDays([]);
      setIsDaysOpen(false);
    }
  }

  function handleCustomModeChange(value: ReminderCustomMode) {
    setCustomMode(value);
    if (value === "interval") {
      setSelectedDays([]);
      setIsDaysOpen(false);
    } else {
      setCustomInterval("1");
      setCustomUnit("days");
    }
  }

  function handleDateTimeChange(nextDate: string, nextTime: string) {
    setDate(nextDate);
    setTime(nextTime);
  }

  async function handleSave() {
    if (!userId) {
      setError("Sign in before creating reminders.");
      return;
    }
    if (!title.trim()) {
      setError("Enter a reminder title.");
      return;
    }
    const rawDateTime = new Date(`${date}T${time}`);
    if (!isReminderDateTimeValid(rawDateTime)) {
      setError("Reminder time cannot be earlier than the current time.");
      return;
    }
    const selectedDateTime = normalizeReminderDateTime(rawDateTime);
    if (selectedDateTime.getTime() !== rawDateTime.getTime()) {
      setDate(formatDateInput(selectedDateTime));
      setTime(formatTimeInput(selectedDateTime));
    }
    const normalizedRepeat = normalizeReminderPayload({
      repeat,
      customMode,
      customInterval,
      customUnit,
      selectedDays,
    });
    if ("error" in normalizedRepeat) {
      setError(normalizedRepeat.error);
      return;
    }

    setIsSaving(true);
    setError(null);
    try {
      const payload = {
        user_id: userId,
        title: title.trim(),
        reminder_time: selectedDateTime.toISOString(),
        ...normalizedRepeat.payload,
      };
      if (reminder) {
        await updateReminder(reminder.reminder_id, userId, payload);
      } else {
        const createdReminder = await createReminder(payload);
        if (demoReminderEmailTo) { // demos only: real patients get the scheduled email they chose, nothing extra
          window.setTimeout(() => {
            void sendTestReminderEmail(createdReminder.reminder_id, userId, demoReminderEmailTo, demoReminderRecipientName).catch((caught) => {
              console.error("Unable to send demo reminder email.", caught);
            });
          }, demoReminderEmailDelayMs);
        }
      }
      await onCreated();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to save reminder.");
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/45 px-4 py-8 backdrop-blur-sm">
      <div className="relative max-h-[calc(100vh-4rem)] w-full max-w-lg overflow-y-auto rounded-[28px] bg-white p-6 shadow-2xl md:p-8">
        <button
          type="button"
          aria-label="Close reminder form"
          title="Close reminder form"
          onClick={onClose}
          className="absolute right-5 top-5 grid h-9 w-9 place-items-center rounded-full border border-slate-200 bg-white text-slate-500 transition hover:bg-slate-50 hover:text-slate-700"
        >
          <X className="h-5 w-5" />
        </button>

        <div className="pr-10 text-center">
          <h2 className="text-2xl font-bold tracking-tight text-slate-950 md:text-3xl">
            {reminder ? "Edit health reminder" : "Create a health reminder"}
          </h2>
        </div>

        <div className="mt-7 grid gap-4">
          <FormLabel label="Reminder title">
            <input
              className="form-input"
              value={title}
              placeholder="e.g. Evening walk"
              onChange={(event) => setTitle(event.target.value)}
            />
          </FormLabel>
          {suggestion && suggestion !== repeat ? (
            <button
              type="button"
              onClick={() => handleRepeatChange(suggestion)}
              className="-mt-1 inline-flex items-center gap-2 justify-self-start rounded-full bg-cyan-50 px-3 py-1.5 text-xs font-semibold text-cyan-800 ring-1 ring-cyan-200 transition hover:bg-cyan-100"
            >
              <Repeat aria-hidden="true" className="h-3.5 w-3.5" />
              Set to repeat: {repeatOptionLabel(suggestion)}
            </button>
          ) : null}
          <div className="grid gap-4 sm:grid-cols-2">
            <FormLabel label="Date">
              <input
                className="form-input"
                type="date"
                min={formatDateInput(minimumDateTime)}
                value={date}
                onChange={(event) => handleDateTimeChange(event.target.value, time)}
              />
            </FormLabel>
            <FormLabel label="Time">
              <input
                className="form-input"
                type="time"
                value={time}
                onChange={(event) => handleDateTimeChange(date, event.target.value)}
              />
            </FormLabel>
          </div>
          {!isReminderDateTimeValid(new Date(`${date}T${time}`)) ? (
            <p className="text-sm font-medium text-red-600">
              Reminder time cannot be earlier than the current time.
            </p>
          ) : null}
          <div>
            <span className="text-sm font-semibold text-slate-700">Repeat</span>
            <p className="mt-1 text-sm text-slate-500">Set a schedule for this reminder</p>
            <div className="mt-2 grid gap-3 sm:grid-cols-[1fr_auto] sm:items-center">
              <select
                className="form-input"
                value={repeat}
                onChange={(event) => handleRepeatChange(event.target.value as ReminderRepeat)}
              >
                {repeatOptions.map((option) => (
                  <option key={option.value} value={option.value}>{option.label}</option>
                ))}
              </select>
              {repeat === "custom" ? (
                <label className="flex items-center gap-3 text-sm font-semibold text-slate-700">
                  <button
                    type="button"
                    role="switch"
                    aria-checked={customMode === "selected_days"}
                    onClick={() => handleCustomModeChange(customMode === "selected_days" ? "interval" : "selected_days")}
                    className={`flex h-7 w-12 items-center rounded-full p-1 transition ${
                      customMode === "selected_days" ? "bg-cyan-600" : "bg-slate-200"
                    }`}
                  >
                    <span
                      className={`h-5 w-5 rounded-full bg-white shadow-sm transition ${
                        customMode === "selected_days" ? "translate-x-5" : "translate-x-0"
                      }`}
                    />
                  </button>
                  Custom days
                </label>
              ) : null}
            </div>
          </div>
          {repeat === "custom" ? (
            <div className="grid gap-4">
              {customMode === "interval" ? (
                <div className="grid gap-4 sm:grid-cols-[1fr_1.2fr]">
                  <FormLabel label="Every">
                    <input
                      className="form-input"
                      type="number"
                      min={1}
                      value={customInterval}
                      onChange={(event) => setCustomInterval(event.target.value)}
                    />
                  </FormLabel>
                  <label className="flex items-end">
                    <select className="form-input" value={customUnit} onChange={(event) => setCustomUnit(event.target.value as ReminderCustomUnit)}>
                      <option value="minutes">Minutes</option>
                      <option value="hours">Hours</option>
                      <option value="days">Days</option>
                      <option value="weeks">Weeks</option>
                    </select>
                  </label>
                </div>
              ) : (
                <div className="relative">
                  <span className="text-sm font-semibold text-slate-700">Selected days</span>
                  <button
                    type="button"
                    onClick={() => setIsDaysOpen((current) => !current)}
                    className="mt-1 flex min-h-12 w-full flex-wrap items-center gap-2 rounded-2xl border border-slate-200 bg-white px-4 py-3 text-left text-sm text-slate-700"
                  >
                    {selectedDays.length ? (
                      selectedDays.map((day) => (
                        <span key={day} className="rounded-full bg-cyan-50 px-3 py-1 text-xs font-semibold text-cyan-700">
                          {dayLabel(day)}
                        </span>
                      ))
                    ) : (
                      <span className="text-slate-400">Choose days</span>
                    )}
                  </button>
                  {isDaysOpen ? (
                    <div className="absolute bottom-full z-10 mb-2 grid w-full gap-1 rounded-2xl border border-slate-200 bg-white p-2 shadow-lg">
                      {daysOfWeek.map((day) => (
                        <label key={day.value} className="flex cursor-pointer items-center gap-2 rounded-xl px-3 py-2 text-sm font-medium text-slate-700 hover:bg-cyan-50">
                          <input
                            type="checkbox"
                            checked={selectedDays.includes(day.value)}
                            onChange={() => setSelectedDays((current) => toggleDay(current, day.value))}
                          />
                          {day.label}
                        </label>
                      ))}
                    </div>
                  ) : null}
                </div>
              )}
            </div>
          ) : null}
          {error ? (
            <div className="rounded-2xl border border-red-100 bg-red-50 p-4 text-sm leading-6 text-red-700">
              {error}
            </div>
          ) : null}
          <Button className="mt-2 w-full" disabled={isSaving} onClick={handleSave}>
            {isSaving ? "Saving..." : reminder ? "Save reminder" : "Create reminder"}
            <CheckCircle2 className="h-4 w-4" />
          </Button>
        </div>
      </div>
    </div>
  );
}

export function ReminderSummary({
  reminders = [],
  onManage,
}: {
  reminders?: ReminderRecord[];
  onManage?: () => void;
}) {
  const upcoming = reminders.filter((reminder) => reminder.status === "scheduled").slice(0, 2);

  return (
    <Card className="p-6">
      <div className="mb-5 flex items-start justify-between gap-4">
        <CardHeader title="Reminders" subtitle="Today" />
        <Button variant="ghost" onClick={onManage}>Manage</Button>
      </div>
      <div className="grid gap-3">
        {upcoming.length ? (
          upcoming.map((reminder) => (
            <div key={reminder.reminder_id} className="flex items-center gap-3 rounded-2xl bg-slate-50 p-3">
              <span className="grid h-9 w-9 place-items-center rounded-2xl bg-cyan-50 text-cyan-700">
                <Bell className="h-4 w-4" />
              </span>
              <div>
                <strong className="block text-sm text-slate-900">{reminder.title}</strong>
                <p className="mt-1 text-xs text-slate-500">{formatDate(reminder.reminder_time)} · {formatTime(reminder.reminder_time)}</p>
              </div>
            </div>
          ))
        ) : (
          <div className="rounded-2xl bg-slate-50 p-4 text-sm leading-6 text-slate-600">
            No upcoming reminders yet.
          </div>
        )}
      </div>
    </Card>
  );
}

function ReminderSection({ title, subtitle, children }: { title: string; subtitle: string; children: React.ReactNode }) {
  return (
    <section className={`${SURFACE} p-5 sm:p-6`} aria-label={title}>
      <h3 className="text-lg font-semibold text-slate-950">{title}</h3>
      <p className="mt-1 text-sm leading-6 text-slate-600">{subtitle}</p>
      <ul className="mt-4 divide-y divide-slate-100 border-t border-slate-100">{children}</ul>
    </section>
  );
}

function ReminderRow({
  reminder,
  overdue = false,
  busy,
  onDone,
  onEdit,
  onDelete,
  onOpenAppointments,
}: {
  reminder: ReminderRecord;
  overdue?: boolean;
  busy: boolean;
  onDone: () => void;
  onEdit: () => void;
  onDelete: () => void;
  onOpenAppointments?: () => void;
}) {
  const kind = reminderKind(reminder);
  const meta = KIND_META[kind];
  const Icon = meta.icon;
  const isAppointment = kind === "appointment";
  const isDone = reminder.status === "completed";
  const soon = !overdue && !isDone ? soonLabel(reminder.reminder_time) : null;
  // Appointment reminders lead with the session's own date and time (as on the Appointments page),
  // then say when the reminder fires, so the two screens never look out of sync.
  const session = isAppointment ? appointmentSession(reminder) : null;
  const place = isAppointment ? appointmentPlace(reminder) : null;
  const shownTime = session ? session.startsAt.toISOString() : reminder.reminder_time;
  const context = session
    ? `Reminder ${session.leadLabel.toLowerCase()} · ${formatDate(reminder.reminder_time)}, ${formatTime(reminder.reminder_time)}`
    : reminder.description;

  return (
    <li className="flex flex-col gap-3 py-4 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex min-w-0 gap-3.5">
        <span aria-hidden="true" className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ring-1 ${isDone ? "bg-slate-50 text-slate-400 ring-slate-100" : meta.tint}`}>
          {isDone ? <Check className="h-5 w-5" /> : <Icon className="h-5 w-5" />}
        </span>
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h4 className={`font-semibold tracking-tight ${isDone ? "text-slate-500 line-through decoration-slate-300" : "text-slate-900"}`}>
              {reminder.title}
            </h4>
            {overdue ? <Badge tone={isAppointment ? "slate" : "amber"}>{isAppointment ? "Passed" : "Overdue"}</Badge> : null}
            {soon ? <Badge tone="cyan">{soon}</Badge> : null}
          </div>
          <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-slate-600">
            <span className="inline-flex flex-wrap items-center gap-x-1.5">
              <Clock3 aria-hidden="true" className="h-3.5 w-3.5 shrink-0 text-slate-400" />
              {session ? <span className="whitespace-nowrap font-medium text-slate-700">Session</span> : null}
              <span className="whitespace-nowrap">{formatDate(shownTime)}</span>
              <span className="whitespace-nowrap">· {formatTime(shownTime)}</span>
            </span>
            {place ? <span className="whitespace-nowrap">In-person · {place}</span> : null}
            {!isAppointment ? (
              <span className="inline-flex items-center gap-1.5">
                <Repeat aria-hidden="true" className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                {repeatText(reminder)}
              </span>
            ) : null}
          </p>
          {context ? <p className="mt-1 text-xs leading-5 text-slate-600">{context}</p> : null}
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-2 pl-[3.375rem] sm:pl-0">
        {!isDone ? (
          isAppointment && !overdue ? (
            onOpenAppointments ? (
              <Button variant="secondary" onClick={onOpenAppointments}>
                <CalendarDays aria-hidden="true" className="h-4 w-4" />
                View appointment
              </Button>
            ) : null
          ) : (
            <Button variant="secondary" onClick={onDone} disabled={busy}>
              <Check aria-hidden="true" className="h-4 w-4" />
              {busy ? "Saving..." : isAppointment ? "Dismiss" : "Mark done"}
            </Button>
          )
        ) : null}
        {!isDone && !isAppointment ? (
          <IconButton label={`Edit ${reminder.title}`} onClick={onEdit} icon={Edit3} />
        ) : null}
        <IconButton label={`Delete ${reminder.title}`} onClick={onDelete} icon={Trash2} danger />
      </div>
    </li>
  );
}

function IconButton({
  label,
  onClick,
  icon: Icon,
  danger = false,
}: {
  label: string;
  onClick: () => void;
  icon: typeof Bell;
  danger?: boolean;
}) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      onClick={onClick}
      className={`grid h-11 w-11 place-items-center rounded-2xl text-slate-500 transition focus:outline-none focus-visible:ring-4 ${
        danger ? "hover:bg-red-50 hover:text-red-700 focus-visible:ring-red-100" : "hover:bg-slate-100 hover:text-slate-900 focus-visible:ring-cyan-100"
      }`}
    >
      <Icon aria-hidden="true" className="h-4 w-4" />
    </button>
  );
}

function ReminderMetric({ icon: Icon, label, value }: { icon: typeof Bell; label: string; value: number }) {
  return (
    <div className={`${SURFACE} flex flex-col-reverse gap-0.5 px-3 py-2.5 sm:flex-row sm:items-center sm:gap-3 sm:px-4 sm:py-3`}>
      <span aria-hidden="true" className="hidden h-9 w-9 shrink-0 place-items-center rounded-xl bg-cyan-50 text-cyan-800 sm:grid">
        <Icon className="h-4 w-4" />
      </span>
      <span className="text-xs font-medium text-slate-600 sm:text-sm">{label}</span>
      <strong className="text-xl font-bold tracking-tight text-slate-950 sm:ml-auto sm:text-2xl">{value}</strong>
    </div>
  );
}

function FormLabel({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="text-sm font-semibold text-slate-700">{label}</span>
      {children}
    </label>
  );
}

/** Counts over upcoming (not yet due) reminders only, so past ones don't inflate "today" or "repeating". */
function reminderMetrics(upcoming: ReminderRecord[]) {
  const now = new Date();
  const weekFromNow = new Date(now.getTime() + 7 * 24 * 60 * 60 * 1000);
  return upcoming.reduce(
    (acc, reminder) => {
      const reminderDate = new Date(reminder.reminder_time);
      if (reminderDate.toDateString() === now.toDateString()) acc.today += 1;
      if (reminderDate <= weekFromNow) acc.thisWeek += 1;
      if (reminder.repeat_interval !== "once") acc.repeating += 1;
      return acc;
    },
    { today: 0, thisWeek: 0, repeating: 0 },
  );
}

function dayLabel(value: ReminderRepeat) {
  return daysOfWeek.find((day) => day.value === value)?.label ?? value;
}

function repeatOptionLabel(value: ReminderRepeat) {
  return repeatOptions.find((option) => option.value === value)?.label ?? value;
}

function toggleDay(current: ReminderRepeat[], day: ReminderRepeat) {
  return current.includes(day) ? current.filter((item) => item !== day) : [...current, day];
}

function getMinimumReminderDateTime(now = new Date()) {
  return now;
}

function isReminderDateTimeValid(value: Date) {
  return toMinuteTimestamp(value) >= toMinuteTimestamp(new Date());
}

function normalizeReminderDateTime(value: Date) {
  return value;
}

function toMinuteTimestamp(value: Date) {
  return new Date(
    value.getFullYear(),
    value.getMonth(),
    value.getDate(),
    value.getHours(),
    value.getMinutes(),
  ).getTime();
}

function formatDateInput(value: Date) {
  return `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, "0")}-${String(value.getDate()).padStart(2, "0")}`;
}

function formatTimeInput(value: Date) {
  return `${String(value.getHours()).padStart(2, "0")}:${String(value.getMinutes()).padStart(2, "0")}`;
}

function normalizeReminderPayload({
  repeat,
  customMode,
  customInterval,
  customUnit,
  selectedDays,
}: {
  repeat: ReminderRepeat;
  customMode: ReminderCustomMode;
  customInterval: string;
  customUnit: ReminderCustomUnit;
  selectedDays: ReminderRepeat[];
}):
  | { payload: { repeat_interval: ReminderRepeat; custom_mode?: ReminderCustomMode; custom_interval?: number; custom_unit?: ReminderCustomUnit; selected_days?: ReminderRepeat[] } }
  | { error: string } {
  if (repeat !== "custom") {
    return { payload: { repeat_interval: repeat } };
  }
  if (customMode === "interval") {
    const interval = Number(customInterval);
    if (!Number.isFinite(interval) || interval <= 0) {
      return { error: "Enter a custom interval greater than 0." };
    }
    return {
      payload: {
        repeat_interval: "custom",
        custom_mode: "interval",
        custom_interval: interval,
        custom_unit: customUnit,
        selected_days: [],
      },
    };
  }
  if (!selectedDays.length) {
    return { error: "Choose at least one day for the custom reminder." };
  }
  return {
    payload: {
      repeat_interval: "custom",
      custom_mode: "selected_days",
      selected_days: selectedDays,
    },
  };
}
