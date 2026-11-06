import type { ReactNode } from "react";
import { Badge } from "../../../../components/ui/Badge";
import { formatLongDate, formatTimeRange, initials } from "../../../../components/scheduling/format";
import { MODE_META } from "../../../../components/scheduling/labels";
import type { AppointmentMode, Doctor } from "../../../../lib/appointments/appointmentsService";

type AppointmentSummaryProps = {
  doctor: Doctor;
  mode: AppointmentMode;
  startsAt: string;
  endsAt: string;
  durationMinutes: number;
  dateLabel?: string;
  /** Stack the doctor header and centre every field (used on the success card). */
  centered?: boolean;
  showLocation?: boolean;
  /** Rendered under the details grid (policy note, errors). */
  children?: ReactNode;
};

function Field({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-slate-500">{label}</dt>
      <dd className="mt-1 break-words font-semibold text-slate-950">{value}</dd>
      {hint ? <dd className="mt-0.5 break-words text-xs text-slate-500">{hint}</dd> : null}
    </div>
  );
}

/** Doctor header plus date/time/location grid (centred: date | time | doctor), shared by the review and success cards. */
export function AppointmentSummary({
  doctor,
  mode,
  startsAt,
  endsAt,
  durationMinutes,
  dateLabel = "Date",
  centered = false,
  showLocation = true,
  children,
}: AppointmentSummaryProps) {
  const inPerson = mode === "in_person";
  // Centred (success) layout drops the header and puts the doctor in the grid's last column.
  const columns = 2 + (showLocation ? 1 : 0) + (centered ? 1 : 0);

  return (
    <>
      {centered ? null : (
        <div className="flex flex-wrap items-center gap-4 p-5 sm:p-6">
          <span
            aria-hidden="true"
            className="grid h-14 w-14 shrink-0 place-items-center rounded-full bg-cyan-50 text-lg font-bold text-cyan-700"
          >
            {initials(doctor.full_name)}
          </span>
          <div className="min-w-0 flex-1">
            <h3 className="break-words text-lg font-semibold text-slate-950">{doctor.full_name}</h3>
            <p className="break-words text-sm text-slate-500">
              {doctor.specialty} · {doctor.clinic_name}
            </p>
          </div>
          <Badge tone="cyan">{MODE_META[mode].label} visit</Badge>
        </div>
      )}

      <div className={`p-5 sm:p-6 ${centered ? "" : "border-y border-slate-100"}`}>
        <dl
          className={
            centered
              ? // Centred fields with a thin divider between them (below on phones, beside from sm up).
                `grid divide-y divide-slate-200 text-center sm:divide-x sm:divide-y-0 [&>*]:py-3 sm:[&>*]:px-6 sm:[&>*]:py-0 ${
                  columns >= 3 ? "sm:grid-cols-3" : "mx-auto max-w-md sm:grid-cols-2"
                }`
              : "grid gap-x-8 gap-y-5 sm:grid-cols-2"
          }
        >
          <Field label={dateLabel} value={formatLongDate(startsAt)} />
          <Field label="Time" value={formatTimeRange(startsAt, endsAt)} hint={`${durationMinutes} minutes`} />
          {showLocation ? (
            <Field
              label="Location"
              value={inPerson ? doctor.clinic_name : "Video call"}
              hint={inPerson ? doctor.clinic_address : "A link will be shared before the session"}
            />
          ) : null}
          {centered ? <Field label="Doctor" value={doctor.full_name} hint={doctor.specialty} /> : null}
        </dl>
        {children}
      </div>
    </>
  );
}
