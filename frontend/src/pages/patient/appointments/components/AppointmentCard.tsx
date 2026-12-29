import { CalendarClock, Clock3, Info, MapPin, Repeat, Stethoscope, UserRound, X } from "lucide-react";
import type { ReactNode } from "react";
import { Badge } from "../../../../components/ui/Badge";
import { Button } from "../../../../components/ui/Button";
import { formatDate, formatDayDate, formatTime, formatTimeRange, relativeDay } from "../../../../components/scheduling/format";
import { STATUS_META } from "../../../../components/scheduling/labels";
import type { Appointment, AppointmentStatus, Doctor } from "../../../../lib/appointments/appointmentsService";
import { SURFACE } from "../../../../components/ui/surface";
import { clinicAddress, clinicName, specialty } from "./doctorDetails";

const HOUR = 60 * 60 * 1000;

type AppointmentCardProps = {
  appointment: Appointment;
  /** null when the patient no longer has a doctor; the session itself still stands. */
  doctor: Doctor | null;
  /** Sessions can only be changed online up to this many hours before they start. */
  cutoffHours: number | null;
  onReschedule?: () => void;
  onCancel?: () => void;
};

/** Upcoming session: date, time, visit type, doctor and place on the left; actions and the change deadline on the right. */
export function AppointmentCard({ appointment, doctor, cutoffHours, onReschedule, onCancel }: AppointmentCardProps) {
  const soon = relativeDay(appointment.starts_at);
  const isSoon = soon === "Today" || soon === "Tomorrow";
  const changeDeadline = cutoffHours === null ? null : new Date(new Date(appointment.starts_at).getTime() - cutoffHours * HOUR);
  const canChange = changeDeadline === null || Date.now() < changeDeadline.getTime();
  const hasActions = Boolean(onReschedule || onCancel);
  const lockedNote = canChange ? undefined : `Within ${cutoffHours} hours of the session, changes can't be made online. Please contact the clinic.`;

  return (
    <article className={`${SURFACE} p-4 motion-safe:animate-rise-in sm:p-5`}>
      <div className="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            {soon ? (
              <span
                className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ${
                  isSoon ? "bg-cyan-700 text-white ring-cyan-700" : "bg-cyan-50 text-cyan-800 ring-cyan-200"
                }`}
              >
                {soon}
              </span>
            ) : null}
            {appointment.rescheduled_from ? (
              <span className="inline-flex items-center gap-1 text-xs font-medium text-slate-600">
                <Repeat aria-hidden="true" className="h-3.5 w-3.5" />
                Rescheduled
              </span>
            ) : null}
          </div>
          <h3 className="mt-2 text-lg font-semibold tracking-tight text-slate-950">{formatDayDate(appointment.starts_at)}</h3>
          <ul className="mt-2 grid gap-1.5 text-sm text-slate-600">
            <DetailRow icon={Clock3}>{formatTimeRange(appointment.starts_at, appointment.ends_at)}</DetailRow>
            <DetailRow icon={Stethoscope}>{appointment.reason}</DetailRow>
            {doctor ? (
              <>
                <DetailRow icon={UserRound}>
                  With {doctor.full_name}
                  {specialty(doctor) ? `, ${specialty(doctor)}` : ""}
                </DetailRow>
                <DetailRow icon={MapPin}>In-person · {clinicName(doctor)}</DetailRow>
              </>
            ) : null}
          </ul>
        </div>

        {hasActions ? (
          <div className="grid shrink-0 gap-2 md:max-w-[17rem] md:justify-items-end">
            <div className="grid grid-cols-2 gap-2 sm:flex sm:justify-end">
              {onReschedule ? (
                <Button variant="secondary" onClick={onReschedule} disabled={!canChange} title={lockedNote}>
                  <CalendarClock aria-hidden="true" className="h-4 w-4" />
                  Reschedule
                </Button>
              ) : null}
              {onCancel ? (
                <Button variant="danger" onClick={onCancel} disabled={!canChange} title={lockedNote}>
                  <X aria-hidden="true" className="h-4 w-4" />
                  Cancel
                </Button>
              ) : null}
            </div>
            {changeDeadline ? (
              <p className="flex items-start gap-1.5 text-xs leading-5 text-slate-600 md:text-right">
                <Info aria-hidden="true" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-500 md:hidden" />
                {canChange
                  ? `Free to reschedule or cancel up to ${cutoffHours}h before (until ${formatDate(changeDeadline)}, ${formatTime(changeDeadline.toISOString())}).`
                  : `Less than ${cutoffHours}h to go: contact the clinic to change this session.`}
              </p>
            ) : null}
          </div>
        ) : null}
      </div>
    </article>
  );
}

function DetailRow({ icon: Icon, children }: { icon: typeof Clock3; children: ReactNode }) {
  return (
    <li className="flex min-w-0 items-start gap-2">
      <Icon aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
      <span className="break-words">{children}</span>
    </li>
  );
}

type HistoryStatus = { label: string; tone: (typeof STATUS_META)[AppointmentStatus]["tone"]; note?: string };

/**
 * What the patient should see for a past session. A session that has ended but is still "scheduled"
 * has no recorded outcome yet, so it is shown as pending rather than as scheduled, completed or missed.
 */
function historyStatus(appointment: Appointment): HistoryStatus {
  if (appointment.status === "scheduled") {
    return { label: "Outcome pending", tone: "slate", note: "Your doctor hasn't recorded this session yet" };
  }
  return STATUS_META[appointment.status];
}

/** Compact row for past and cancelled sessions. */
export function AppointmentHistoryRow({ appointment }: { appointment: Appointment }) {
  const status = historyStatus(appointment);
  const note =
    status.note ??
    (appointment.status === "cancelled" && appointment.cancel_reason
      ? `Cancellation note: ${appointment.cancel_reason}`
      : appointment.rescheduled_from
        ? "Rescheduled booking"
        : null);

  return (
    <li className="flex flex-col items-start gap-2 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-center sm:gap-3">
      <div className="min-w-0 flex-1">
        <p className={`text-sm font-semibold ${appointment.status === "cancelled" ? "text-slate-500" : "text-slate-800"}`}>
          {formatDate(appointment.starts_at)}
          <span className="whitespace-nowrap font-normal text-slate-600"> · {formatTimeRange(appointment.starts_at, appointment.ends_at)}</span>
        </p>
        <p className="mt-0.5 text-xs leading-5 text-slate-600">
          {appointment.reason}
          {note ? ` · ${note}` : ""}
        </p>
      </div>
      <Badge tone={status.tone} className="shrink-0">
        {status.label}
      </Badge>
    </li>
  );
}
