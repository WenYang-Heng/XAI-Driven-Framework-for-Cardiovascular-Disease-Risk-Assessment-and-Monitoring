import type { ReactNode } from "react";
import { Building2, Clock, MapPin } from "lucide-react";
import { formatLongDate, formatTime } from "../../../../components/scheduling/format";
import { MODE_META } from "../../../../components/scheduling/labels";
import type { Appointment, MyDoctor } from "../../../../lib/appointments/appointmentsService";
import type { VisitDetails } from "./visitDetails";

type BookingDoctorPanelProps = {
  myDoctor: MyDoctor;
  details: VisitDetails;
  original?: Appointment;
};

function Detail({ label, icon, children }: { label: string; icon: ReactNode; children: ReactNode }) {
  return (
    <div className="flex gap-3">
      <dt className="sr-only">{label}</dt>
      {icon}
      <dd className="min-w-0 break-words">{children}</dd>
    </div>
  );
}

const iconClass = "mt-0.5 h-4 w-4 shrink-0 text-slate-400";

/** Left column of the booking container: who the session is with and where. */
export function BookingDoctorPanel({ myDoctor, details, original }: BookingDoctorPanelProps) {
  const { doctor, policy } = myDoctor;
  const ModeIcon = MODE_META[details.mode].icon;

  return (
    <div className="grid content-start gap-5">
      <div className="min-w-0">
        <h3 className="break-words text-lg font-semibold text-slate-950">{doctor.full_name}</h3>
        <p className="text-sm text-slate-500">{doctor.specialty}</p>
      </div>

      <dl className="grid gap-3 text-sm text-slate-600">
        <Detail label="Visit type" icon={<ModeIcon aria-hidden="true" className={iconClass} />}>
          <span className="font-medium text-slate-700">{MODE_META[details.mode].label}</span>
        </Detail>
        <Detail label="Duration" icon={<Clock aria-hidden="true" className={iconClass} />}>
          {policy.slot_minutes} minutes
        </Detail>
        <Detail label="Clinic" icon={<Building2 aria-hidden="true" className={iconClass} />}>
          <span className="font-medium text-slate-700">{doctor.clinic_name}</span>
        </Detail>
        <Detail label="Address" icon={<MapPin aria-hidden="true" className={iconClass} />}>
          {doctor.clinic_address}
        </Detail>
      </dl>

      {original ? (
        <p className="rounded-2xl bg-slate-50 px-4 py-3 text-sm text-slate-600 ring-1 ring-slate-100">
          <span className="block text-xs font-semibold uppercase tracking-wide text-slate-400">Current booking</span>
          {formatLongDate(original.starts_at)}, {formatTime(original.starts_at)}
        </p>
      ) : null}
    </div>
  );
}
