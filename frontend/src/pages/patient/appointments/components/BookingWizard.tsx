import { useEffect, useRef, useState } from "react";
import { addDays, startOfMonth } from "date-fns";
import { LiveRegion } from "../../../../components/scheduling/LiveRegion";
import {
  bookAppointment,
  errorMessage,
  isAppointmentError,
  rescheduleAppointment,
  type Appointment,
  type MyDoctor,
  type Slot,
} from "../../../../lib/appointments/appointmentsService";
import { useAvailability } from "../hooks/useAvailability";
import { BookingSuccess } from "./BookingSuccess";
import { BookingSummary } from "./BookingSummary";
import { ConfirmStep } from "./ConfirmStep";
import { DateTimeStep } from "./DateTimeStep";
import { StepHeader } from "./StepHeader";
import { VisitDetailsStep } from "./VisitDetailsStep";
import { STEP_TITLES, type VisitDetails, type WizardStep } from "./visitDetails";

type BookingWizardProps = {
  userId: string;
  fullName?: string;
  myDoctor: MyDoctor;
  /** When set, the wizard reschedules this appointment instead of booking a new one. */
  original?: Appointment;
  onExit: () => void;
  onFinished: () => void;
};

export function BookingWizard({ userId, fullName, myDoctor, original, onExit, onFinished }: BookingWizardProps) {
  const [step, setStep] = useState<WizardStep>(original ? 2 : 1);
  const [details, setDetails] = useState<VisitDetails>(() => ({
    mode: original?.mode ?? myDoctor.doctor.modes[0],
    reason: original?.reason ?? "",
    patient_notes: original?.patient_notes ?? "",
  }));
  const [visibleMonth, setVisibleMonth] = useState(() => startOfMonth(new Date()));
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const [slot, setSlot] = useState<Slot | null>(null);
  const [conflict, setConflict] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<Appointment | null>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const availability = useAvailability(userId, visibleMonth);
  const lastMonth = startOfMonth(addDays(new Date(), myDoctor.policy.booking_window_days));

  useEffect(() => {
    headingRef.current?.focus();
  }, [step]);

  if (result) {
    return <BookingSuccess appointment={result} doctor={myDoctor.doctor} rescheduled={Boolean(original)} onDone={onFinished} />;
  }

  const goBack = () => {
    if (step === 1 || (original && step === 2)) onExit();
    else setStep(step === 3 ? 2 : 1);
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
      const appointment = original
        ? await rescheduleAppointment(userId, original.appointment_id, slot.starts_at)
        : await bookAppointment(userId, {
            starts_at: slot.starts_at,
            mode: details.mode,
            reason: details.reason,
            patient_notes: details.patient_notes,
            patient_name: fullName,
          });
      setResult(appointment);
    } catch (reason) {
      if (isAppointmentError(reason, "SLOT_TAKEN")) {
        setConflict(reason.message);
        setSlot(null);
        setStep(2);
        availability.refetch();
      } else {
        setError(errorMessage(reason));
      }
    } finally {
      setSubmitting(false);
    }
  };

  const continueAction =
    step === 2 ? { label: "Continue", onClick: () => setStep(3), disabled: slot === null } : undefined;

  return (
    <section className={`grid gap-6 ${step === 2 ? "pb-24 lg:pb-0" : ""}`} aria-label={original ? "Reschedule appointment" : "Book an appointment"}>
      <LiveRegion message={conflict ?? (availability.loading ? "Loading available times" : "")} />
      <StepHeader
        step={step}
        title={original ? `Reschedule: ${STEP_TITLES[step].toLowerCase()}` : STEP_TITLES[step]}
        onBack={goBack}
        backLabel={step === 1 || (original && step === 2) ? "Back to appointments" : "Previous step"}
        headingRef={headingRef}
      />

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0">
          {step === 1 ? (
            <VisitDetailsStep
              modes={myDoctor.doctor.modes}
              value={details}
              onChange={setDetails}
              onContinue={() => setStep(2)}
            />
          ) : null}
          {step === 2 ? (
            <DateTimeStep
              availability={availability}
              visibleMonth={visibleMonth}
              onMonthChange={setVisibleMonth}
              lastMonth={lastMonth}
              bookingWindowDays={myDoctor.policy.booking_window_days}
              selectedDate={selectedDate}
              onSelectDate={selectDate}
              slot={slot}
              onSelectSlot={selectSlot}
              conflict={conflict}
            />
          ) : null}
          {step === 3 && slot ? (
            <ConfirmStep
              myDoctor={myDoctor}
              details={details}
              slot={slot}
              original={original}
              submitting={submitting}
              error={error}
              onBack={() => setStep(2)}
              onConfirm={confirm}
            />
          ) : null}
        </div>
        <BookingSummary myDoctor={myDoctor} details={details} slot={slot} original={original} action={continueAction} />
      </div>
    </section>
  );
}
