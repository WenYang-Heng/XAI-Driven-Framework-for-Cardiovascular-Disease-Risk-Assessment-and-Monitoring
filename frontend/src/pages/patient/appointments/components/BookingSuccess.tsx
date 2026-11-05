import { useEffect, useRef } from "react";
import { CalendarPlus, CheckCircle2 } from "lucide-react";
import { Button } from "../../../../components/ui/Button";
import { Card } from "../../../../components/ui/Card";
import { buildIcs, downloadIcs } from "../../../../components/scheduling/ics";
import { formatLongDate, formatTimeRange } from "../../../../components/scheduling/format";
import { MODE_META } from "../../../../components/scheduling/labels";
import type { Appointment, Doctor } from "../../../../lib/appointments/appointmentsService";

type BookingSuccessProps = {
  appointment: Appointment;
  doctor: Doctor;
  rescheduled: boolean;
  onDone: () => void;
};

export function BookingSuccess({ appointment, doctor, rescheduled, onDone }: BookingSuccessProps) {
  const headingRef = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    headingRef.current?.focus();
  }, []);

  const addToCalendar = () => {
    const location = appointment.mode === "video" ? "Video call" : `${doctor.clinic_name}, ${doctor.clinic_address}`;
    downloadIcs(
      "cardioxai-appointment.ics",
      buildIcs({
        uid: appointment.appointment_id,
        startsAt: appointment.starts_at,
        endsAt: appointment.ends_at,
        title: `Appointment with ${doctor.full_name}`,
        description: `${MODE_META[appointment.mode].label} — ${appointment.reason}`,
        location,
      }),
    );
  };

  return (
    <Card className="mx-auto grid max-w-xl justify-items-center gap-4 p-6 text-center sm:p-10">
      <span className="grid h-16 w-16 place-items-center rounded-full bg-emerald-50 text-emerald-600 ring-1 ring-emerald-100">
        <CheckCircle2 aria-hidden="true" className="h-8 w-8" />
      </span>
      <h2 ref={headingRef} tabIndex={-1} className="text-2xl font-bold tracking-tight text-slate-950 focus:outline-none">
        {rescheduled ? "Your appointment has been moved" : "Your appointment is booked"}
      </h2>
      <p className="text-slate-600">
        {formatLongDate(appointment.starts_at)}
        <br />
        {formatTimeRange(appointment.starts_at, appointment.ends_at)} with {doctor.full_name}
      </p>
      <div className="mt-2 flex w-full flex-col gap-2 sm:w-auto sm:flex-row">
        <Button variant="secondary" onClick={addToCalendar}>
          <CalendarPlus aria-hidden="true" className="h-4 w-4" />
          Add to calendar
        </Button>
        <Button onClick={onDone}>Back to appointments</Button>
      </div>
    </Card>
  );
}
