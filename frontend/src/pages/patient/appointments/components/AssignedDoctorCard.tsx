import { Building2, MapPin } from "lucide-react";
import { Card } from "../../../../components/ui/Card";
import { initials } from "../../../../components/scheduling/format";
import type { Doctor } from "../../../../lib/appointments/appointmentsService";

export function AssignedDoctorCard({ doctor }: { doctor: Doctor }) {
  return (
    <Card className="overflow-hidden">
      <div className="h-16 bg-gradient-to-r from-cyan-600 to-cyan-500" aria-hidden="true" />
      <div className="px-5 pb-5 sm:px-6 sm:pb-6">
        <span
          aria-hidden="true"
          className="-mt-8 grid h-16 w-16 place-items-center rounded-2xl bg-white text-xl font-bold text-cyan-700 shadow-md ring-4 ring-white"
        >
          {initials(doctor.full_name)}
        </span>
        <p className="mt-3 text-xs font-semibold uppercase tracking-wider text-cyan-700">Your doctor</p>
        <h3 className="mt-0.5 truncate text-lg font-semibold text-slate-950">{doctor.full_name}</h3>
        <span className="mt-1.5 inline-flex rounded-full bg-cyan-50 px-2.5 py-0.5 text-xs font-semibold text-cyan-700 ring-1 ring-cyan-100">
          {doctor.specialty}
        </span>

        <dl className="mt-5 grid gap-3 border-t border-slate-100 pt-4 text-sm">
          <div className="flex gap-3">
            <dt className="sr-only">Clinic</dt>
            <Building2 aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
            <dd className="font-medium text-slate-700">{doctor.clinic_name}</dd>
          </div>
          <div className="flex gap-3">
            <dt className="sr-only">Address</dt>
            <MapPin aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
            <dd className="text-slate-600">{doctor.clinic_address}</dd>
          </div>
        </dl>
      </div>
    </Card>
  );
}
