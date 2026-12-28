import { CalendarPlus } from "lucide-react";
import { EmptyState } from "../../../../components/scheduling/EmptyState";
import type { Appointment, Doctor } from "../../../../lib/appointments/appointmentsService";
import { AppointmentCard } from "./AppointmentCard";

type UpcomingAppointmentsProps = {
  appointments: Appointment[];
  /** Both null when the patient has no doctor (not chosen yet, or removed by an administrator). */
  doctor: Doctor | null;
  cutoffHours: number | null;
  onReschedule: (appointment: Appointment) => void;
  onCancel: (appointment: Appointment) => void;
};

export function UpcomingAppointments({ appointments, doctor, cutoffHours, onReschedule, onCancel }: UpcomingAppointmentsProps) {
  if (appointments.length === 0) {
    return (
      <EmptyState icon={CalendarPlus} title="No upcoming appointments">
        {doctor ? (
          <>
            Choose <strong className="font-semibold text-slate-700">Book a session</strong> to pick a time with {doctor.full_name} and
            review your heart health together.
          </>
        ) : (
          "Choose a clinician first, then pick a time to review your heart health together."
        )}
      </EmptyState>
    );
  }

  return (
    <div className="grid gap-3">
      {appointments.map((appointment) => (
        <AppointmentCard
          key={appointment.appointment_id}
          appointment={appointment}
          doctor={doctor}
          cutoffHours={cutoffHours}
          onReschedule={doctor ? () => onReschedule(appointment) : undefined}
          onCancel={() => onCancel(appointment)}
        />
      ))}
    </div>
  );
}
