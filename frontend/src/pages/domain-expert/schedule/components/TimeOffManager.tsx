import { useState } from "react";
import { formatInTimeZone } from "date-fns-tz";
import { CalendarOff, CalendarPlus, Trash2 } from "lucide-react";
import { Badge } from "../../../../components/ui/Badge";
import { Card, CardHeader } from "../../../../components/ui/Card";
import { Notice } from "../../../../components/ui/Notice";
import { formatDateKeyLong } from "../../../../components/scheduling/format";
import {
  addException,
  errorMessage,
  previewAvailabilityChange,
  removeException,
  type AvailabilityException,
  type ExceptionInput,
  type ScheduleAppointment,
} from "../../../../lib/appointments/appointmentsService";
import { ConflictList } from "./ConflictList";
import { TimeOffForm } from "./TimeOffForm";

type TimeOffManagerProps = {
  doctorUserId: string;
  exceptions: AvailabilityException[];
  timeZone: string;
  onChanged: () => void;
};

export function TimeOffManager({ doctorUserId, exceptions, timeZone, onChanged }: TimeOffManagerProps) {
  const [pending, setPending] = useState<{ input: ExceptionInput; conflicts: ScheduleAppointment[] } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const today = formatInTimeZone(new Date(), timeZone, "yyyy-MM-dd");
  const upcoming = exceptions.filter((item) => item.date >= today);

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  };

  const save = (input: ExceptionInput) =>
    run(async () => {
      await addException(doctorUserId, input);
      setPending(null);
      onChanged();
    });

  const submit = (input: ExceptionInput) =>
    run(async () => {
      if (input.kind === "unavailable") {
        const conflicts = await previewAvailabilityChange(doctorUserId, { exceptions: [...exceptions, input] });
        if (conflicts.length > 0) {
          setPending({ input, conflicts });
          return;
        }
      }
      await addException(doctorUserId, input);
      onChanged();
    });

  return (
    <Card className="grid gap-6 p-5 sm:p-6">
      <CardHeader title="Time off and extra clinics" subtitle={`Dates and times are in the clinic's time zone (${timeZone}).`} />

      <TimeOffForm minDate={today} busy={busy} onSubmit={submit} />

      {pending ? (
        <ConflictList
          conflicts={pending.conflicts}
          busy={busy}
          confirmLabel="Add time off anyway"
          onConfirm={() => save(pending.input)}
          onCancel={() => setPending(null)}
        />
      ) : null}
      <div aria-live="polite">{error ? <Notice tone="danger">{error}</Notice> : null}</div>

      <div className="grid gap-2 border-t border-slate-100 pt-6">
        <h3 className="font-semibold text-slate-950">Upcoming changes</h3>
        {upcoming.length === 0 ? <p className="text-sm text-slate-500">No time off or extra clinics scheduled.</p> : null}
        <ul className="grid gap-2">
          {upcoming.map((item) => {
            const Icon = item.kind === "extra" ? CalendarPlus : CalendarOff;
            return (
              <li key={item.exception_id} className="flex items-center gap-3 rounded-2xl border border-slate-200 p-3">
                <Icon aria-hidden="true" className={`h-5 w-5 shrink-0 ${item.kind === "extra" ? "text-cyan-600" : "text-slate-400"}`} />
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-semibold text-slate-950">{formatDateKeyLong(item.date)}</p>
                  <p className="text-sm text-slate-500">
                    {item.start_time ? `${item.start_time}–${item.end_time}` : "All day"}
                    {item.note ? ` · ${item.note}` : ""}
                  </p>
                </div>
                <Badge tone={item.kind === "extra" ? "cyan" : "slate"}>{item.kind === "extra" ? "Extra clinic" : "Time off"}</Badge>
                <button
                  type="button"
                  aria-label={`Remove ${item.kind === "extra" ? "extra clinic" : "time off"} on ${formatDateKeyLong(item.date)}`}
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await removeException(doctorUserId, item.exception_id);
                      onChanged();
                    })
                  }
                  className="grid h-11 w-11 shrink-0 place-items-center rounded-xl text-slate-400 transition hover:bg-red-50 hover:text-red-600 focus:outline-none focus:ring-4 focus:ring-cyan-100"
                >
                  <Trash2 aria-hidden="true" className="h-4 w-4" />
                </button>
              </li>
            );
          })}
        </ul>
      </div>
    </Card>
  );
}
