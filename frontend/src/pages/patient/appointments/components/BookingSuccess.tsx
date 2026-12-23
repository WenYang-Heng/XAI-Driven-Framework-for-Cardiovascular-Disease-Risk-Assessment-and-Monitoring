import { useEffect, useRef } from "react";
import { BellRing, Check } from "lucide-react";
import { Button } from "../../../../components/ui/Button";
import { Card } from "../../../../components/ui/Card";
import type { Appointment, Doctor } from "../../../../lib/appointments/appointmentsService";
import { AppointmentSummary } from "./AppointmentSummary";

type BookingSuccessProps = {
  appointment: Appointment;
  doctor: Doctor;
  durationMinutes: number;
  rescheduled: boolean;
  /** What happened to the linked reminders, e.g. "Reminders set: 1 day before and 1 hour before." */
  reminderNote?: string | null;
  reminderWarning?: string | null;
  onDone: () => void;
};

/** Same card as the review step, topped with a green tick and confirmation heading. */
export function BookingSuccess({
  appointment,
  doctor,
  durationMinutes,
  rescheduled,
  reminderNote,
  reminderWarning,
  onDone,
}: BookingSuccessProps) {
  const headingRef = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    headingRef.current?.focus();
  }, []);

  return (
    <div className="mx-auto w-full max-w-2xl">
      <Card className="w-full overflow-hidden">
        <div className="grid justify-items-center gap-3 px-5 pb-2 pt-8 text-center sm:px-6">
          <span className="grid h-14 w-14 place-items-center rounded-full bg-emerald-500 text-white">
            <Check aria-hidden="true" strokeWidth={3} className="h-7 w-7" />
          </span>
          <h2 ref={headingRef} tabIndex={-1} className="text-2xl font-bold tracking-tight text-slate-950 focus:outline-none">
            {rescheduled ? "Your appointment has been rescheduled" : "Your appointment has been confirmed"}
          </h2>
          {reminderNote ? (
            <p className="flex items-center gap-2 text-sm text-slate-600">
              <BellRing aria-hidden="true" className="h-4 w-4 text-cyan-700" />
              {reminderNote}
            </p>
          ) : null}
          {reminderWarning ? <p className="max-w-md text-sm text-amber-700">{reminderWarning}</p> : null}
        </div>

        <AppointmentSummary
          doctor={doctor}
          startsAt={appointment.starts_at}
          endsAt={appointment.ends_at}
          durationMinutes={durationMinutes}
          centered
          showLocation={false}
        />

        <div className="flex flex-col gap-2 p-5 sm:flex-row sm:items-center sm:justify-center sm:gap-3 sm:p-6">
          <Button onClick={onDone} className="sm:min-w-32">
            Done
          </Button>
        </div>
      </Card>
    </div>
  );
}
