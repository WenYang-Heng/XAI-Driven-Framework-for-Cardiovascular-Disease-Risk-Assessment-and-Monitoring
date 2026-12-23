import { useCallback, useEffect, useRef, useState } from "react";
import { BellRing, X } from "lucide-react";
import { Button } from "../../../components/ui/Button";
import { SURFACE } from "../../../components/ui/surface";
import { formatTime } from "../../../components/scheduling/format";
import type { ReminderRecord } from "./reminderApi";
import { KIND_META, reminderKind } from "./reminderDisplay";
import {
  browserNotificationState,
  dueReminders,
  loadShownKeys,
  saveShownKeys,
  type BrowserNotificationState,
  type DueReminder,
} from "./reminderNotifications";

/** How often due times are checked against the loaded list. The check itself makes no API calls. */
const TICK_MS = 15 * 1000;
const MAX_TOASTS = 3;

type ReminderNotifierProps = {
  userId?: string;
  reminders: ReminderRecord[];
  onRefresh: () => Promise<void>;
  onOpenReminders: () => void;
};

/**
 * Shows a reminder when it falls due while the patient has the app open: an in-app card, plus a
 * browser notification when the tab is in the background and the patient has allowed them.
 *
 * Due times are worked out in the browser from the list the dashboard already loads. The list is
 * reloaded only when the patient comes back to the tab, to pick up changes made on another device.
 */
export function ReminderNotifier({ userId, reminders, onRefresh, onOpenReminders }: ReminderNotifierProps) {
  const [toasts, setToasts] = useState<DueReminder[]>([]);
  const remindersRef = useRef(reminders);
  const onRefreshRef = useRef(onRefresh);
  const onOpenRef = useRef(onOpenReminders);

  useEffect(() => {
    onRefreshRef.current = onRefresh;
    onOpenRef.current = onOpenReminders;
  });

  const check = useCallback(
    (list: ReminderRecord[]) => {
      if (!userId) return;
      // Read from storage each time, so two open tabs don't both announce the same reminder.
      const shown = loadShownKeys(userId);
      const due = dueReminders(list, shown);
      if (!due.length) return;
      due.forEach((item) => shown.add(item.key));
      saveShownKeys(userId, shown);
      setToasts((current) => [...current, ...due].slice(-MAX_TOASTS));
      if (document.hidden && browserNotificationState() === "granted") {
        due.forEach((item) => showBrowserNotification(item, () => onOpenRef.current()));
      }
    },
    [userId],
  );

  // A reload can replace a reminder that just fell due with its next repeat (the email processor moves
  // repeating reminders on), so the previous list is checked once more before it is dropped.
  useEffect(() => {
    check(remindersRef.current);
    remindersRef.current = reminders;
    check(reminders);
  }, [reminders, check]);

  useEffect(() => {
    if (!userId) return undefined;
    const tick = window.setInterval(() => check(remindersRef.current), TICK_MS);
    const onVisible = () => {
      if (document.visibilityState !== "visible") return;
      check(remindersRef.current);
      void onRefreshRef.current().catch(() => undefined);
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.clearInterval(tick);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [userId, check]);

  const dismiss = (key: string) => setToasts((current) => current.filter((item) => item.key !== key));

  return (
    <div
      aria-live="polite"
      aria-label="Reminder notifications"
      className="pointer-events-none fixed inset-x-4 top-4 z-[60] flex flex-col gap-3 sm:left-auto sm:right-5 sm:w-96"
    >
      {toasts.map((item) => (
        <ReminderToast
          key={item.key}
          item={item}
          onDismiss={() => dismiss(item.key)}
          onOpen={() => {
            dismiss(item.key);
            onOpenReminders();
          }}
        />
      ))}
    </div>
  );
}

function ReminderToast({ item, onDismiss, onOpen }: { item: DueReminder; onDismiss: () => void; onOpen: () => void }) {
  const meta = KIND_META[reminderKind(item.reminder)];
  const Icon = meta.icon;
  return (
    <article role="status" className={`${SURFACE} pointer-events-auto p-4 shadow-[0_12px_32px_rgb(15_23_42/0.14)]`}>
      <div className="flex items-start gap-3">
        <span aria-hidden="true" className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl ring-1 ${meta.tint}`}>
          <Icon className="h-5 w-5" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-xs font-semibold uppercase tracking-wide text-cyan-700">
            {meta.label} · {formatTime(item.dueAt.toISOString())}
          </p>
          <p className="mt-0.5 font-semibold text-slate-950">{item.reminder.title}</p>
          {item.reminder.description ? (
            <p className="mt-1 line-clamp-2 text-sm leading-6 text-slate-600">{item.reminder.description}</p>
          ) : null}
        </div>
        <button
          type="button"
          onClick={onDismiss}
          aria-label={`Dismiss ${item.reminder.title}`}
          className="-m-1 grid h-8 w-8 shrink-0 place-items-center rounded-lg text-slate-500 transition hover:bg-slate-100 hover:text-slate-900 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
        >
          <X aria-hidden="true" className="h-4 w-4" />
        </button>
      </div>
      <div className="mt-3 flex justify-end gap-2">
        <Button variant="ghost" onClick={onDismiss} className="min-h-9 px-3">
          Dismiss
        </Button>
        <Button variant="secondary" onClick={onOpen} className="min-h-9 px-3">
          View reminders
        </Button>
      </div>
    </article>
  );
}

function showBrowserNotification(item: DueReminder, onClick: () => void) {
  try {
    const notification = new Notification(`Reminder: ${item.reminder.title}`, {
      body: item.reminder.description || `Due at ${formatTime(item.dueAt.toISOString())}`,
      tag: item.key,
    });
    notification.onclick = () => {
      window.focus();
      onClick();
      notification.close();
    };
  } catch {
    // Some browsers (e.g. Android Chrome) only allow notifications from a service worker; the in-app card still shows.
  }
}

/** Lets the patient allow browser notifications; the browser only asks after a click. */
export function BrowserNotificationSetting() {
  const [state, setState] = useState<BrowserNotificationState>(() => browserNotificationState());

  if (state === "unsupported") return null;

  if (state === "granted") {
    return (
      <p className="flex items-center gap-2 text-sm text-slate-600">
        <BellRing aria-hidden="true" className="h-4 w-4 text-cyan-700" />
        Browser notifications are on while CardioXAI is open in a tab.
      </p>
    );
  }

  if (state === "denied") {
    return (
      <p className="flex items-center gap-2 text-sm text-slate-600">
        <BellRing aria-hidden="true" className="h-4 w-4 text-slate-400" />
        Browser notifications are blocked. You can allow them in your browser's site settings.
      </p>
    );
  }

  return (
    <div className="flex flex-col gap-2 text-sm text-slate-600 sm:flex-row sm:items-center sm:gap-3">
      <p className="flex items-center gap-2">
        <BellRing aria-hidden="true" className="h-4 w-4 text-cyan-700" />
        Get a pop-up when a reminder is due, even in another tab.
      </p>
      <Button
        variant="secondary"
        className="min-h-9 self-start px-3"
        onClick={() => void Notification.requestPermission().then(setState).catch(() => setState(browserNotificationState()))}
      >
        Turn on
      </Button>
    </div>
  );
}
