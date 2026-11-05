import { CalendarPlus } from "lucide-react";
import { Button } from "../../../../components/ui/Button";
import { Card, CardHeader } from "../../../../components/ui/Card";
import type { Appointment } from "../../../../lib/appointments/appointmentsService";
import { AppointmentCard } from "./AppointmentCard";

type UpcomingAppointmentsProps = {
  appointments: Appointment[];
  cancelCutoffHours: number;
  onBook: () => void;
  onReschedule: (appointment: Appointment) => void;
  onCancel: (appointment: Appointment) => void;
};

export function UpcomingAppointments({
  appointments,
  cancelCutoffHours,
  onBook,
  onReschedule,
  onCancel,
}: UpcomingAppointmentsProps) {
  return (
    <Card className="p-5 sm:p-6">
      <CardHeader
        title="Upcoming appointments"
        subtitle={`You can reschedule or cancel online up to ${cancelCutoffHours} hours before a session.`}
        action={
          appointments.length > 0 ? (
            <Button onClick={onBook} className="shrink-0">
              <CalendarPlus aria-hidden="true" className="h-4 w-4" />
              <span className="hidden sm:inline">Book a session</span>
              <span className="sm:hidden">Book</span>
            </Button>
          ) : undefined
        }
      />

      {appointments.length === 0 ? (
        <div className="mt-5 grid justify-items-center gap-3 rounded-2xl border border-dashed border-slate-200 px-4 py-10 text-center">
          <span className="grid h-12 w-12 place-items-center rounded-2xl bg-cyan-50 text-cyan-700">
            <CalendarPlus aria-hidden="true" className="h-6 w-6" />
          </span>
          <p className="font-semibold text-slate-950">No upcoming appointments</p>
          <p className="max-w-sm text-sm text-slate-500">Book a session with your doctor to review your heart health together.</p>
          <Button onClick={onBook}>Book a session</Button>
        </div>
      ) : (
        <div className="mt-5 grid gap-3">
          {appointments.map((appointment) => (
            <AppointmentCard
              key={appointment.appointment_id}
              appointment={appointment}
              onReschedule={() => onReschedule(appointment)}
              onCancel={() => onCancel(appointment)}
            />
          ))}
        </div>
      )}
    </Card>
  );
}
