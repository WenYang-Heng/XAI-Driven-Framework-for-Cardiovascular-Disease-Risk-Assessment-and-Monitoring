import { format, isSameDay } from "date-fns";
import { CalendarCheck2, CalendarOff, ChevronRight } from "lucide-react";
import { formatTime, initials, startsIn } from "../../../../components/scheduling/format";
import { RISK_META } from "../../../../components/scheduling/labels";
import type { ScheduleAppointment } from "../../../../lib/appointments/appointmentsService";

type UpNextPanelProps = {
  appointments: ScheduleAppointment[];
  now: Date;
  onSelect: (appointment: ScheduleAppointment) => void;
};

const RISK_DOT = { low: "bg-emerald-500", moderate: "bg-amber-500", high: "bg-red-500" } as const;

/** Today's remaining sessions beside the grid (who is in progress, who is next and how soon), then the next few days' bookings. */
export function UpNextPanel({ appointments, now, onSelect }: UpNextPanelProps) {
  const active = appointments
    .filter((item) => item.status !== "cancelled")
    .sort((a, b) => a.starts_at.localeCompare(b.starts_at));
  const today = active.filter((item) => isSameDay(new Date(item.starts_at), now));
  const remaining = today.filter((item) => item.status === "scheduled" && new Date(item.ends_at) > now);
  const finished = today.length - remaining.length;
  // Later days already loaded for this view; the panel can't know about sessions beyond them, so it lists nothing rather than "none".
  const comingUp = active
    .filter((item) => item.status === "scheduled" && new Date(item.starts_at) > now && !isSameDay(new Date(item.starts_at), now))
    .slice(0, 5);

  return (
    <aside aria-label="Up next" className="flex min-h-0 flex-col rounded-2xl border border-slate-200 bg-white">
      <header className="px-4 pt-3.5">
        <p className="text-xs font-semibold uppercase tracking-wider text-cyan-700">Up next</p>
        <h2 className="mt-0.5 font-semibold text-slate-950">Today, {format(now, "d MMM")}</h2>
        {today.length ? (
          <>
            <p className="mt-1 text-xs text-muted">
              {remaining.length} left · {finished} done
            </p>
            <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-100" aria-hidden="true">
              <div
                className="h-full rounded-full bg-cyan-500 motion-safe:transition-[width] motion-safe:duration-500"
                style={{ width: `${(finished / today.length) * 100}%` }}
              />
            </div>
          </>
        ) : null}
        {today.length === 0 ? (
          <p className="mt-2 flex items-center gap-2 text-sm text-slate-500">
            <CalendarOff aria-hidden="true" className="h-4 w-4 shrink-0 text-slate-400" />
            No sessions today
          </p>
        ) : remaining.length === 0 ? (
          <p className="mt-2 flex items-center gap-2 text-sm text-slate-500">
            <CalendarCheck2 aria-hidden="true" className="h-4 w-4 shrink-0 text-slate-400" />
            All done for today
          </p>
        ) : null}
      </header>

      <div className="min-h-0 overflow-y-auto px-4 pb-4">
        {remaining.length ? (
          <ol className="-mx-1.5 mt-3 grid gap-1.5">
            {remaining.map((item, index) => {
              const inProgress = new Date(item.starts_at) <= now;
              const countdown = startsIn(item.starts_at, now);
              const first = index === 0;
              return (
                <li key={item.appointment_id} className="motion-safe:animate-rise-in" style={{ animationDelay: `${index * 40}ms` }}>
                  <button
                    type="button"
                    onClick={() => onSelect(item)}
                    className={`group flex w-full items-center gap-3 rounded-xl border p-3 text-left transition focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 ${
                      first ? "border-cyan-200 bg-cyan-50/70 hover:bg-cyan-50" : "border-transparent hover:border-slate-200 hover:bg-slate-50"
                    }`}
                  >
                    <span
                      aria-hidden="true"
                      className={`relative grid h-10 w-10 shrink-0 place-items-center rounded-full text-sm font-bold ${
                        first ? "bg-cyan-600 text-white" : "bg-slate-100 text-muted"
                      }`}
                    >
                      {initials(item.patient_name)}
                      {item.risk_level ? (
                        <span className={`absolute -right-0.5 -top-0.5 h-3 w-3 rounded-full ring-2 ring-white ${RISK_DOT[item.risk_level]}`} />
                      ) : null}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-semibold text-slate-950">{item.patient_name}</span>
                      <span className="block truncate text-xs text-muted">
                        {formatTime(item.starts_at)} · {item.reason}
                      </span>
                      <span className="mt-1 flex flex-wrap items-center gap-1.5">
                        {inProgress ? (
                          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-700 ring-1 ring-emerald-100">
                            <span className="h-1.5 w-1.5 rounded-full bg-emerald-500 motion-safe:animate-pulse" />
                            In progress
                          </span>
                        ) : countdown ? (
                          <span
                            className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ring-1 ${
                              first ? "bg-white text-cyan-700 ring-cyan-200" : "bg-slate-50 text-muted ring-slate-200"
                            }`}
                          >
                            {countdown}
                          </span>
                        ) : null}
                        {item.risk_level ? (
                          <span className="text-[11px] font-medium text-muted">{RISK_META[item.risk_level].label}</span>
                        ) : null}
                      </span>
                    </span>
                    <ChevronRight aria-hidden="true" className="h-4 w-4 shrink-0 text-slate-300 transition group-hover:text-slate-500" />
                  </button>
                </li>
              );
            })}
          </ol>
        ) : null}

        {comingUp.length ? (
          <section aria-labelledby="coming-up-heading" className="mt-4 border-t border-slate-100 pt-4">
            <h3 id="coming-up-heading" className="mb-2.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Coming up
            </h3>
            <ol className="grid gap-2">
              {comingUp.map((item) => (
                <li key={item.appointment_id}>
                  <button
                    type="button"
                    onClick={() => onSelect(item)}
                    className="w-full rounded-xl border border-slate-200/80 bg-slate-50/50 p-3 text-left transition-colors hover:bg-slate-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
                  >
                    <span className="block text-xs font-medium tabular-nums text-cyan-700">
                      {format(new Date(item.starts_at), "EEE, d MMM")} · {formatTime(item.starts_at)}
                    </span>
                    <span className="mt-0.5 block truncate text-sm font-semibold text-slate-900">{item.patient_name}</span>
                  </button>
                </li>
              ))}
            </ol>
          </section>
        ) : null}
      </div>
    </aside>
  );
}
