import { CalendarPlus } from "lucide-react";
import { EmptyState } from "../../../../components/scheduling/EmptyState";
import type { Appointment } from "../../../../lib/appointments/appointmentsService";
import { AppointmentCard } from "./AppointmentCard";

type UpcomingAppointmentsProps = {
  appointments: Appointment[];
  doctorName: string;
  onReschedule: (appointment: Appointment) => void;
  onCancel: (appointment: Appointment) => void;
};

export function UpcomingAppointments({ appointments, doctorName, onReschedule, onCancel }: UpcomingAppointmentsProps) {
  if (appointments.length === 0) {
    return (
      <EmptyState icon={CalendarPlus} title="No upcoming appointments">
        Choose <strong className="font-semibold text-slate-700">Book a session</strong> to pick a time with {doctorName} and review
        your heart health together.
      </EmptyState>
    );
  }

  return (
    <div className="grid gap-3">
      {appointments.map((appointment) => (
        <AppointmentCard
          key={appointment.appointment_id}
          appointment={appointment}
          onReschedule={() => onReschedule(appointment)}
          onCancel={() => onCancel(appointment)}
        />
      ))}
    </div>
  );
}
