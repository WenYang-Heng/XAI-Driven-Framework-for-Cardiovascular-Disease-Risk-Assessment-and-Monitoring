import { useState } from "react";
import { Button } from "../../../../components/ui/Button";
import type { ExceptionInput } from "../../../../lib/appointments/appointmentsService";

const field =
  "min-h-11 rounded-xl border border-slate-200 bg-white px-3 font-normal text-slate-950 focus:border-cyan-300 focus:outline-none focus:ring-4 focus:ring-cyan-100";

type TimeOffFormProps = {
  minDate: string;
  busy: boolean;
  onSubmit: (input: ExceptionInput) => void;
};

export function TimeOffForm({ minDate, busy, onSubmit }: TimeOffFormProps) {
  const [kind, setKind] = useState<ExceptionInput["kind"]>("unavailable");
  const [date, setDate] = useState(minDate);
  const [allDay, setAllDay] = useState(true);
  const [start, setStart] = useState("17:00");
  const [end, setEnd] = useState("20:00");
  const [note, setNote] = useState("");
  const timed = kind === "extra" || !allDay;
  const invalid = !date || date < minDate || (timed && start >= end);

  return (
    <form
      className="grid gap-4"
      onSubmit={(event) => {
        event.preventDefault();
        if (invalid) return;
        onSubmit({ date, kind, start_time: timed ? start : null, end_time: timed ? end : null, note: note || null });
        setNote("");
      }}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="grid gap-2 text-sm font-semibold text-slate-700">
          Type
          <select value={kind} onChange={(event) => setKind(event.target.value as ExceptionInput["kind"])} className={field}>
            <option value="unavailable">Time off</option>
            <option value="extra">Extra clinic hours</option>
          </select>
        </label>
        <label className="grid gap-2 text-sm font-semibold text-slate-700">
          Date
          <input type="date" value={date} min={minDate} onChange={(event) => setDate(event.target.value)} className={field} required />
        </label>
      </div>

      {kind === "unavailable" ? (
        <label className="flex min-h-11 items-center gap-3 text-sm font-semibold text-slate-700">
          <input type="checkbox" checked={allDay} onChange={(event) => setAllDay(event.target.checked)} className="h-5 w-5 accent-cyan-600" />
          All day
        </label>
      ) : null}

      {timed ? (
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="grid gap-2 text-sm font-semibold text-slate-700">
            From
            <input type="time" step={900} value={start} onChange={(event) => setStart(event.target.value)} className={field} />
          </label>
          <label className="grid gap-2 text-sm font-semibold text-slate-700">
            Until
            <input type="time" step={900} value={end} onChange={(event) => setEnd(event.target.value)} className={field} />
          </label>
        </div>
      ) : null}

      <label className="grid gap-2 text-sm font-semibold text-slate-700">
        Note (optional)
        <input value={note} onChange={(event) => setNote(event.target.value)} maxLength={120} className={field} placeholder="e.g. Conference" />
      </label>

      {timed && start >= end ? <p className="text-sm text-red-600">The start time must be before the end time.</p> : null}

      <Button type="submit" disabled={busy || invalid} className="justify-self-start">
        {kind === "extra" ? "Add extra hours" : "Add time off"}
      </Button>
    </form>
  );
}
