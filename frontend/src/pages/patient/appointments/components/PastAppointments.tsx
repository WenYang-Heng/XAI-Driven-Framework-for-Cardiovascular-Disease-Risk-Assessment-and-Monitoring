import { useState } from "react";
import { ChevronDown, History } from "lucide-react";
import type { Appointment } from "../../../../lib/appointments/appointmentsService";
import { AppointmentHistoryRow } from "./AppointmentCard";
import { SURFACE } from "../../../../components/ui/surface";

/** Past and cancelled sessions, collapsed behind "Show history" so upcoming visits stay in focus. */
export function PastAppointments({ appointments }: { appointments: Appointment[] }) {
  const [open, setOpen] = useState(false);
  if (appointments.length === 0) return null;

  return (
    <div className={`${SURFACE} p-2`}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls="appointment-history"
        onClick={() => setOpen((value) => !value)}
        className="flex w-full items-center justify-between gap-3 rounded-2xl px-3 py-3 text-left transition hover:bg-slate-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 sm:px-4"
      >
        <span className="flex items-center gap-3">
          <span className="grid h-9 w-9 place-items-center rounded-xl bg-slate-100 text-slate-600">
            <History aria-hidden="true" className="h-4 w-4" />
          </span>
          <span>
            <span className="block font-semibold text-slate-950">History</span>
            <span className="block text-sm text-slate-600">
              {appointments.length} past or cancelled {appointments.length === 1 ? "session" : "sessions"}
            </span>
          </span>
        </span>
        <span className="flex items-center gap-1.5 text-sm font-semibold text-cyan-700">
          {open ? "Hide" : "Show history"}
          <ChevronDown aria-hidden="true" className={`h-4 w-4 motion-safe:transition-transform ${open ? "rotate-180" : ""}`} />
        </span>
      </button>

      {/* Animated height: grid rows go from 0fr to 1fr. `inert` keeps the hidden rows out of the tab order. */}
      <div
        id="appointment-history"
        inert={!open}
        className={`grid motion-safe:transition-[grid-template-rows] motion-safe:duration-300 ${open ? "grid-rows-[1fr]" : "grid-rows-[0fr]"}`}
      >
        <div className="overflow-hidden">
          <ul className="mx-3 mb-3 mt-1 divide-y divide-slate-100 border-t border-slate-100 pt-3 sm:mx-4">
            {appointments.map((appointment) => (
              <AppointmentHistoryRow key={appointment.appointment_id} appointment={appointment} />
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
