import { BellRing, CalendarCheck } from "lucide-react";
import { Button } from "../../../../components/ui/Button";
import { Card } from "../../../../components/ui/Card";
import { Notice } from "../../../../components/ui/Notice";
import { formatDayDate, formatTime } from "../../../../components/scheduling/format";
import type { Appointment, MyDoctor, Slot } from "../../../../lib/appointments/appointmentsService";
import { offsetFitsBefore, REMINDER_OFFSETS, type ReminderOffset, type ReminderPrefs } from "../appointmentReminders";
import { AppointmentSummary } from "./AppointmentSummary";
import type { VisitDetails } from "./visitDetails";

type ConfirmStepProps = {
  myDoctor: MyDoctor;
  details: VisitDetails;
  slot: Slot;
  original?: Appointment;
  /** The patient has no doctor yet, so this booking makes the chosen clinician theirs. */
  firstBooking?: boolean;
  reminderPrefs: ReminderPrefs;
  onReminderPrefsChange: (prefs: ReminderPrefs) => void;
  submitting: boolean;
  error: string | null;
  onBack: () => void;
  onCancel: () => void;
  onConfirm: () => void;
};

/** Appointment-card style review: doctor header, details grid, actions in the footer. */
export function ConfirmStep({
  myDoctor,
  details,
  slot,
  original,
  firstBooking = false,
  reminderPrefs,
  onReminderPrefsChange,
  submitting,
  error,
  onBack,
  onCancel,
  onConfirm,
}: ConfirmStepProps) {
  const { doctor, policy } = myDoctor;
  const toggleOffset = (offset: ReminderOffset) =>
    onReminderPrefsChange({
      ...reminderPrefs,
      offsets: reminderPrefs.offsets.includes(offset)
        ? reminderPrefs.offsets.filter((item) => item !== offset)
        : [...reminderPrefs.offsets, offset],
    });
  const anyOffsetChosen = REMINDER_OFFSETS.some(
    (offset) => reminderPrefs.offsets.includes(offset.id) && offsetFitsBefore(slot.starts_at, offset.id),
  );

  return (
    <Card className="w-full overflow-hidden">
      <AppointmentSummary
        doctor={doctor}
        startsAt={slot.starts_at}
        endsAt={slot.ends_at}
        durationMinutes={policy.slot_minutes}
        dateLabel={original ? "New date" : "Date"}
      >
        {original ? (
          <p className="mt-5 text-sm text-slate-500">
            Replaces{" "}
            <span className="line-through">
              {formatDayDate(original.starts_at)}, {formatTime(original.starts_at)}
            </span>
            . Your current booking is released once the new time is confirmed.
          </p>
        ) : (
          <p className="mt-5 text-sm text-slate-500">
            You can reschedule or cancel online up to {policy.cancel_cutoff_hours} hours before the session.
          </p>
        )}

        {firstBooking ? (
          <Notice className="mt-4">
            {doctor.full_name} becomes your doctor in this app when you confirm, and can see your appointments, risk estimates and action plans. You
            can&apos;t change your doctor online afterwards.
          </Notice>
        ) : null}

        {original ? (
          <p className="mt-3 flex items-start gap-2 text-sm text-slate-500">
            <BellRing aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-cyan-700" />
            Any reminders you set for this appointment move to the new time.
          </p>
        ) : (
          <fieldset className="mt-5 grid gap-2 rounded-2xl border border-slate-200 bg-slate-50 p-4">
            <legend className="flex items-center gap-2 px-1 text-sm font-semibold text-slate-900">
              <BellRing aria-hidden="true" className="h-4 w-4 text-cyan-700" />
              Reminders
            </legend>
            {REMINDER_OFFSETS.map((offset) => {
              const fits = offsetFitsBefore(slot.starts_at, offset.id);
              return (
                <label key={offset.id} className={`flex items-center gap-3 text-sm ${fits ? "text-slate-700" : "text-slate-400"}`}>
                  <input
                    type="checkbox"
                    className="h-4 w-4 accent-cyan-700"
                    checked={fits && reminderPrefs.offsets.includes(offset.id)}
                    disabled={!fits || submitting}
                    onChange={() => toggleOffset(offset.id)}
                  />
                  Remind me {offset.label}
                  {fits ? null : <span className="text-xs">(that time has already passed)</span>}
                </label>
              );
            })}
            <label className={`flex items-center gap-3 border-t border-slate-200 pt-2 text-sm ${anyOffsetChosen ? "text-slate-700" : "text-slate-400"}`}>
              <input
                type="checkbox"
                className="h-4 w-4 accent-cyan-700"
                checked={anyOffsetChosen && reminderPrefs.email}
                disabled={!anyOffsetChosen || submitting}
                onChange={() => onReminderPrefsChange({ ...reminderPrefs, email: !reminderPrefs.email })}
              />
              Also email me (to the email on your account)
            </label>
            <p className="text-xs text-slate-500">Reminders appear on your Reminders page, where you can change or delete them.</p>
          </fieldset>
        )}

        <div aria-live="assertive">{error ? <Notice tone="danger" className="mt-4">{error}</Notice> : null}</div>
      </AppointmentSummary>

      <div className="flex flex-col gap-2 p-5 sm:flex-row sm:items-center sm:gap-3 sm:p-6">
        <Button onClick={onConfirm} disabled={submitting} className="gap-2">
          <CalendarCheck aria-hidden="true" className="h-4 w-4" />
          {submitting ? "Confirming…" : original ? "Confirm new time" : "Confirm booking"}
        </Button>
        <Button variant="secondary" onClick={onBack} disabled={submitting}>
          Change time
        </Button>
        <button
          type="button"
          onClick={onCancel}
          disabled={submitting}
          className="min-h-11 rounded-2xl px-4 text-sm font-semibold text-red-700 transition hover:bg-red-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-red-100 disabled:opacity-50"
        >
          {original ? "Keep current booking" : "Cancel"}
        </button>
      </div>
    </Card>
  );
}
