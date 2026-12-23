import { Building2, CalendarPlus, MapPin } from "lucide-react";
import { Button } from "../../../../components/ui/Button";
import { initials } from "../../../../components/scheduling/format";
import type { Doctor } from "../../../../lib/appointments/appointmentsService";
import { SURFACE } from "../../../../components/ui/surface";
import { clinicAddress, clinicName, specialty } from "./doctorDetails";

type AssignedDoctorCardProps = {
  doctor: Doctor;
  /** Shows the "Book a session" action at the bottom of the card when given. */
  onBook?: () => void;
};

export function AssignedDoctorCard({ doctor, onBook }: AssignedDoctorCardProps) {
  return (
    <section aria-labelledby="assigned-doctor-name" className={`${SURFACE} overflow-hidden`}>
      <div className="flex items-center gap-4 border-b border-slate-100 bg-gradient-to-br from-cyan-50 via-cyan-50/60 to-white px-5 py-5 sm:px-6">
        <span
          aria-hidden="true"
          className="grid h-14 w-14 shrink-0 place-items-center rounded-2xl bg-white text-lg font-bold text-cyan-800 ring-1 ring-cyan-200"
        >
          {initials(doctor.full_name)}
        </span>
        <div className="min-w-0">
          <p className="text-xs font-semibold uppercase tracking-wider text-cyan-800">Your doctor</p>
          <h3 id="assigned-doctor-name" className="mt-0.5 truncate text-lg font-semibold text-slate-950">
            {doctor.full_name}
          </h3>
          {specialty(doctor) ? (
            <span className="mt-1 inline-flex rounded-full bg-white px-2.5 py-0.5 text-xs font-semibold text-cyan-800 ring-1 ring-cyan-200">
              {specialty(doctor)}
            </span>
          ) : null}
        </div>
      </div>

      <div className="grid gap-5 px-5 py-5 sm:px-6">
        <dl className="grid gap-3 text-sm">
          <div className="flex gap-3">
            <dt className="sr-only">Clinic</dt>
            <Building2 aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
            <dd className="font-medium text-slate-700">{clinicName(doctor)}</dd>
          </div>
          {clinicAddress(doctor) ? (
            <div className="flex gap-3">
              <dt className="sr-only">Address</dt>
              <MapPin aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
              <dd className="text-slate-600">{clinicAddress(doctor)}</dd>
            </div>
          ) : null}
        </dl>

        {onBook ? (
          <Button onClick={onBook} className="w-full">
            <CalendarPlus aria-hidden="true" className="h-4 w-4" />
            Book a session
          </Button>
        ) : null}
      </div>
    </section>
  );
}
