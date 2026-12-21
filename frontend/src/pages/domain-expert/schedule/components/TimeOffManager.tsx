import { useState } from "react";
import { formatInTimeZone } from "date-fns-tz";
import { CalendarOff, CalendarPlus, Trash2 } from "lucide-react";
import { Badge } from "../../../../components/ui/Badge";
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

/** Days off and one-off extra clinic hours. Each change is saved straight away. */
export function TimeOffManager({ doctorUserId, exceptions, timeZone, onChanged }: TimeOffManagerProps) {
  const [pending, setPending] = useState<{ input: ExceptionInput; conflicts: ScheduleAppointment[] } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const today = formatInTimeZone(new Date(), timeZone, "yyyy-MM-dd");
  const upcoming = exceptions.filter((item) => item.date >= today).sort((a, b) => a.date.localeCompare(b.date));

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      await action();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  };

  const add = async (input: ExceptionInput) => {
    await addException(doctorUserId, input);
    setPending(null);
    setDone(input.kind === "extra" ? "Extra clinic hours added." : "Time off added. Patients can no longer book those times.");
    onChanged();
  };
  const save = (input: ExceptionInput) => run(() => add(input));

  const submit = (input: ExceptionInput) =>
    run(async () => {
      if (input.kind === "unavailable") {
        const conflicts = await previewAvailabilityChange(doctorUserId, { exceptions: [...exceptions, input] });
        if (conflicts.length > 0) {
          setPending({ input, conflicts });
          return;
        }
      }
      await add(input);
    });

  return (
    <div className="grid gap-6">
      <div>
        <h3 className="font-semibold text-slate-950">Add time off or extra hours</h3>
        <p className="mt-1 text-sm leading-6 text-slate-500">Dates and times are in the clinic's time zone ({timeZone}).</p>
      </div>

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
      <div aria-live="polite">
        {error ? <Notice tone="danger">{error}</Notice> : null}
        {done ? <Notice tone="success">{done}</Notice> : null}
      </div>

      <div className="grid gap-2 border-t border-slate-100 pt-6">
        <h3 className="font-semibold text-slate-950">Upcoming changes</h3>
        {upcoming.length === 0 ? <p className="text-sm text-slate-500">No time off or extra clinics scheduled.</p> : null}
        <ul className="grid gap-2">
          {upcoming.map((item) => {
            const Icon = item.kind === "extra" ? CalendarPlus : CalendarOff;
            const what = item.kind === "extra" ? "extra clinic" : "time off";
            return (
              <li key={item.exception_id} className="flex items-center gap-3 rounded-2xl border border-slate-200 p-3">
                <Icon aria-hidden="true" className={`h-5 w-5 shrink-0 ${item.kind === "extra" ? "text-cyan-600" : "text-slate-400"}`} />
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-semibold text-slate-950">{formatDateKeyLong(item.date)}</p>
                  <p className="text-sm text-slate-500">
                    {item.start_time ? `${item.start_time.slice(0, 5)}–${item.end_time?.slice(0, 5)}` : "All day"}
                    {item.note ? ` · ${item.note}` : ""}
                  </p>
                </div>
                <Badge tone={item.kind === "extra" ? "cyan" : "slate"}>{item.kind === "extra" ? "Extra clinic" : "Time off"}</Badge>
                <button
                  type="button"
                  aria-label={`Remove ${what} on ${formatDateKeyLong(item.date)}`}
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await removeException(doctorUserId, item.exception_id);
                      setDone(item.kind === "extra" ? "Extra clinic hours removed." : "Time off removed.");
                      onChanged();
                    })
                  }
                  className="grid h-11 w-11 shrink-0 place-items-center rounded-xl text-slate-400 transition hover:bg-red-50 hover:text-red-600 focus:outline-none focus:ring-4 focus:ring-cyan-100 disabled:opacity-50"
                >
                  <Trash2 aria-hidden="true" className="h-4 w-4" />
                </button>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}
