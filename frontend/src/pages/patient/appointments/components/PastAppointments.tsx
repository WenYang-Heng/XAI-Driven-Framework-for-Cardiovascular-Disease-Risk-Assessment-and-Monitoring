import { Card, CardHeader } from "../../../../components/ui/Card";
import type { Appointment } from "../../../../lib/appointments/appointmentsService";
import { AppointmentCard } from "./AppointmentCard";

export function PastAppointments({ appointments }: { appointments: Appointment[] }) {
  if (appointments.length === 0) return null;

  return (
    <Card className="p-5 sm:p-6">
      <CardHeader title="Past and cancelled sessions" />
      <div className="mt-5 grid gap-3">
        {appointments.map((appointment) => (
          <AppointmentCard key={appointment.appointment_id} appointment={appointment} />
        ))}
      </div>
    </Card>
  );
}
