import { Building2, MapPin } from "lucide-react";
import { Badge } from "../../../../components/ui/Badge";
import { Card } from "../../../../components/ui/Card";
import { initials } from "../../../../components/scheduling/format";
import { MODE_META } from "../../../../components/scheduling/labels";
import type { Doctor } from "../../../../lib/appointments/appointmentsService";

export function AssignedDoctorCard({ doctor }: { doctor: Doctor }) {
  return (
    <Card className="p-5 sm:p-6">
      <p className="text-sm font-semibold text-cyan-700">Your doctor</p>
      <div className="mt-4 flex items-center gap-4">
        <span
          aria-hidden="true"
          className="grid h-14 w-14 shrink-0 place-items-center rounded-2xl bg-cyan-50 text-lg font-bold text-cyan-700 ring-1 ring-cyan-100"
        >
          {initials(doctor.full_name)}
        </span>
        <div className="min-w-0">
          <h3 className="truncate text-lg font-semibold text-slate-950">{doctor.full_name}</h3>
          <p className="text-sm text-slate-500">{doctor.specialty}</p>
        </div>
      </div>

      <dl className="mt-5 grid gap-3 text-sm">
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

      <div className="mt-5 flex flex-wrap gap-2" aria-label="Available visit types">
        {doctor.modes.map((mode) => (
          <Badge key={mode} tone="cyan">
            {MODE_META[mode].label}
          </Badge>
        ))}
      </div>
    </Card>
  );
}
