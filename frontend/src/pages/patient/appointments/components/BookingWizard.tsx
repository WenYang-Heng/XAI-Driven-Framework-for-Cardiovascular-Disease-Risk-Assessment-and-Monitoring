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
import { ConfirmStep } from "./ConfirmStep";
import { DateTimeStep } from "./DateTimeStep";
import { MobileContinueBar } from "./MobileContinueBar";
import { StepHeader } from "./StepHeader";
import { DEFAULT_REASON, STEP_TITLES, type VisitDetails, type WizardStep } from "./visitDetails";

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
  const [step, setStep] = useState<WizardStep>(1);
  const details: VisitDetails = {
    mode: original?.mode ?? myDoctor.doctor.modes[0],
    reason: original?.reason ?? DEFAULT_REASON,
    patient_notes: original?.patient_notes ?? "",
  };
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
    return <BookingSuccess appointment={result} doctor={myDoctor.doctor} durationMinutes={myDoctor.policy.slot_minutes} rescheduled={Boolean(original)} onDone={onFinished} />;
  }

  const goBack = () => {
    if (step === 1) onExit();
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
        step={step}
        total={2}
        title={original ? `Reschedule: ${STEP_TITLES[step].toLowerCase()}` : STEP_TITLES[step]}
        onBack={goBack}
        backLabel={step === 1 ? "Back to appointments" : "Previous step"}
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
            onContinue={() => setStep(2)}
          />
        ) : null}
        {step === 2 && slot ? (
          <ConfirmStep
            myDoctor={myDoctor}
            details={details}
            slot={slot}
            original={original}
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
