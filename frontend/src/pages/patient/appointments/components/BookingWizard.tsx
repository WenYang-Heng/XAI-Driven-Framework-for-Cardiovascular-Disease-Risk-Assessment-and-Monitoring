import { useEffect, useRef, useState } from "react";
import { addDays, format, startOfMonth } from "date-fns";
import { LiveRegion } from "../../../../components/scheduling/LiveRegion";
import { formatDayDate } from "../../../../components/scheduling/format";
import {
  bookAppointment,
  errorMessage,
  isAppointmentError,
  rescheduleAppointment,
  type Appointment,
  type MyDoctor,
  type Slot,
} from "../../../../lib/appointments/appointmentsService";
import { DEFAULT_REMINDER_PREFS, reminderSummary, type ReminderPrefs } from "../appointmentReminders";
import { useAvailability } from "../hooks/useAvailability";
import { BookingSuccess } from "./BookingSuccess";
import { ConfirmStep } from "./ConfirmStep";
import { DateTimeStep } from "./DateTimeStep";
import { MobileContinueBar } from "./MobileContinueBar";
import { StepHeader } from "./StepHeader";
import { DEFAULT_REASON, STEP_TITLES, type VisitDetails, type WizardStep } from "./visitDetails";

export type FollowUpRequest = {
  /** Stored as the visit reason so the doctor can see why it was booked. */
  reason: string;
  /** Suggested latest date for the visit. */
  suggestBefore: Date;
};

type BookingWizardProps = {
  userId: string;
  myDoctor: MyDoctor;
  /** When set, the wizard reschedules this appointment instead of booking a new one. */
  original?: Appointment;
  /** When set, a follow-up suggested from the latest risk assessment. */
  followUp?: FollowUpRequest;
  /** The patient has no doctor yet: `myDoctor` is the clinician they just chose, as step 1 of 3. */
  firstBooking?: boolean;
  /** Back from the date step; defaults to `onExit`. */
  onBack?: () => void;
  onExit: () => void;
  /** Called as soon as a booking or reschedule is saved, while the success message shows. */
  onBooked?: () => void;
  onFinished: () => void;
  /** Called after a booking or reschedule (which also creates or moves reminders), so the Reminders page refreshes. */
  onRemindersChanged?: () => void;
};

export function BookingWizard({
  userId,
  myDoctor,
  original,
  followUp,
  firstBooking = false,
  onBack,
  onExit,
  onBooked,
  onFinished,
  onRemindersChanged,
}: BookingWizardProps) {
  const [step, setStep] = useState<WizardStep>(1);
  const details: VisitDetails = {
    reason: original?.reason ?? followUp?.reason ?? DEFAULT_REASON,
    patient_notes: original?.patient_notes ?? "",
  };
  const [reminderPrefs, setReminderPrefs] = useState<ReminderPrefs>(DEFAULT_REMINDER_PREFS);
  const [reminderNote, setReminderNote] = useState<string | null>(null);
  const [visibleMonth, setVisibleMonth] = useState(() => startOfMonth(new Date()));
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const [slot, setSlot] = useState<Slot | null>(null);
  const [conflict, setConflict] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<Appointment | null>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const availability = useAvailability(userId, visibleMonth, original ? undefined : myDoctor.doctor.doctor_id);
  const lastMonth = startOfMonth(addDays(new Date(), myDoctor.policy.booking_window_days));

  useEffect(() => {
    headingRef.current?.focus();
  }, [step]);

  // Follow-up: open on the first free day, if it falls inside the suggested window.
  const firstAvailable = availability.firstAvailable;
  const [autoSelected, setAutoSelected] = useState(false);
  useEffect(() => {
    if (!followUp || autoSelected || !firstAvailable) return;
    setAutoSelected(true);
    const start = new Date(firstAvailable.starts_at);
    if (start > followUp.suggestBefore) return;
    setVisibleMonth(startOfMonth(start));
    setSelectedDate(format(start, "yyyy-MM-dd"));
  }, [followUp, autoSelected, firstAvailable]);

  if (result) {
    return (
      <BookingSuccess
        appointment={result}
        doctor={myDoctor.doctor}
        durationMinutes={myDoctor.policy.slot_minutes}
        rescheduled={Boolean(original)}
        reminderNote={reminderNote}
        onDone={onFinished}
      />
    );
  }

  const goBack = () => {
    if (step === 1) (onBack ?? onExit)();
    else setStep(1);
  };

  const selectDate = (dateKey: string) => {
    setSelectedDate(dateKey);
    setSlot(null);
  };

  const selectSlot = (next: Slot) => {
    setSlot(next);
    setConflict(null);
  };

  const confirm = async () => {
    if (!slot) return;
    setSubmitting(true);
    setError(null);
    try {
      // server-api saves the booking and its reminders together, so one request covers both.
      const { appointment, reminders } = original
        ? await rescheduleAppointment(userId, original.appointment_id, slot.starts_at)
        : await bookAppointment(userId, {
            doctor_id: myDoctor.doctor.doctor_id,
            starts_at: slot.starts_at,
            reason: details.reason,
            patient_notes: details.patient_notes,
            reminder_offsets: reminderPrefs.offsets,
            email: reminderPrefs.email,
          });
      // Lists only the reminders the server created or moved: ones that would fall in the past are dropped.
      const summary = reminderSummary(reminders);
      if (summary) {
        setReminderNote(
          original
            ? `Your reminders moved to the new time (${summary}).`
            : `Reminders set: ${summary}${reminderPrefs.email ? ", also by email" : ""}.`,
        );
      }
      onRemindersChanged?.();
      onBooked?.();
      setResult(appointment);
    } catch (reason) {
      if (isAppointmentError(reason, "SLOT_TAKEN")) {
        setConflict(reason.message);
        setSlot(null);
        setStep(1);
        availability.refetch();
      } else {
        setError(errorMessage(reason));
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className={`mx-auto grid w-full gap-6 ${step === 1 ? "max-w-5xl pb-24 lg:pb-0" : "max-w-2xl"}`} aria-label={original ? "Reschedule appointment" : "Book an appointment"}>
      <LiveRegion message={conflict ?? (availability.loading ? "Loading available times" : "")} />
      <StepHeader
        step={firstBooking ? step + 1 : step}
        total={firstBooking ? 3 : 2}
        title={original ? `Reschedule: ${STEP_TITLES[step].toLowerCase()}` : STEP_TITLES[step]}
        onBack={goBack}
        backLabel={step === 1 && !onBack ? "Back to appointments" : "Previous step"}
        headingRef={headingRef}
      />

      <div className="min-w-0">
        {step === 1 ? (
          <DateTimeStep
            myDoctor={myDoctor}
            details={details}
            original={original}
            availability={availability}
            visibleMonth={visibleMonth}
            onMonthChange={setVisibleMonth}
            lastMonth={lastMonth}
            selectedDate={selectedDate}
            onSelectDate={selectDate}
            slot={slot}
            onSelectSlot={selectSlot}
            conflict={conflict}
            suggestion={
              followUp
                ? `Suggested: book a time on or before ${formatDayDate(followUp.suggestBefore)}. Any time that suits you is fine.`
                : null
            }
            onContinue={() => setStep(2)}
          />
        ) : null}
        {step === 2 && slot ? (
          <ConfirmStep
            myDoctor={myDoctor}
            details={details}
            slot={slot}
            original={original}
            firstBooking={firstBooking}
            reminderPrefs={reminderPrefs}
            onReminderPrefsChange={setReminderPrefs}
            submitting={submitting}
            error={error}
            onBack={() => setStep(1)}
            onCancel={onExit}
            onConfirm={confirm}
          />
        ) : null}
      </div>
      {step === 1 ? <MobileContinueBar slot={slot} onContinue={() => setStep(2)} /> : null}
    </section>
  );
}
