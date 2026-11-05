import { useRef, type KeyboardEvent } from "react";
import {
  addDays,
  eachDayOfInterval,
  endOfMonth,
  endOfWeek,
  format,
  isSameMonth,
  startOfMonth,
  startOfWeek,
} from "date-fns";
import { formatLongDate, fromDateKey, toDateKey } from "./format";

const WEEKDAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const KEY_STEPS: Record<string, number> = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };

type MonthCalendarProps = {
  month: Date;
  selectedDate: string | null;
  isAvailable: (dateKey: string) => boolean;
  onSelect: (dateKey: string) => void;
  loading?: boolean;
};

function weeksOf(month: Date) {
  const days = eachDayOfInterval({
    start: startOfWeek(startOfMonth(month), { weekStartsOn: 1 }),
    end: endOfWeek(endOfMonth(month), { weekStartsOn: 1 }),
  });
  return Array.from({ length: days.length / 7 }, (_, week) => days.slice(week * 7, week * 7 + 7));
}

/** Monday-first month grid. Available days are bold buttons; others stay focusable but aria-disabled. */
export function MonthCalendar({ month, selectedDate, isAvailable, onSelect, loading = false }: MonthCalendarProps) {
  const gridRef = useRef<HTMLDivElement>(null);
  const today = toDateKey(new Date());
  const weeks = weeksOf(month);
  const inMonth = weeks.flat().filter((day) => isSameMonth(day, month)).map(toDateKey);
  const focusKey =
    (selectedDate && inMonth.includes(selectedDate) && selectedDate) ||
    inMonth.find((key) => !loading && isAvailable(key)) ||
    inMonth[0];

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const current = (event.target as HTMLElement).dataset.date;
    if (!current) return;
    let next: string | undefined;
    if (event.key in KEY_STEPS) next = toDateKey(addDays(fromDateKey(current), KEY_STEPS[event.key]));
    if (event.key === "Home") next = inMonth[0];
    if (event.key === "End") next = inMonth[inMonth.length - 1];
    if (!next || !inMonth.includes(next)) return;
    event.preventDefault();
    gridRef.current?.querySelector<HTMLButtonElement>(`[data-date="${next}"]`)?.focus();
  };

  return (
    <div className="min-w-0">
      <h3 className="text-center text-sm font-semibold text-slate-950">{format(month, "MMMM yyyy")}</h3>
      <div
        ref={gridRef}
        role="grid"
        aria-label={format(month, "MMMM yyyy")}
        aria-busy={loading}
        onKeyDown={onKeyDown}
        className="mt-3"
      >
        <div role="row" className="grid grid-cols-7 text-center text-xs font-semibold text-slate-400">
          {WEEKDAY_LABELS.map((label) => (
            <span key={label} role="columnheader" className="py-1">
              {label}
            </span>
          ))}
        </div>
        {weeks.map((week) => (
          <div role="row" key={toDateKey(week[0])} className="grid grid-cols-7 sm:gap-1">
            {week.map((day) => {
              const key = toDateKey(day);
              if (!isSameMonth(day, month)) return <span key={key} role="gridcell" aria-hidden="true" />;
              const available = !loading && key >= today && isAvailable(key);
              const selected = key === selectedDate;
              return (
                <span key={key} role="gridcell" aria-selected={selected} className="grid place-items-center py-0.5">
                  <button
                    type="button"
                    data-date={key}
                    tabIndex={key === focusKey ? 0 : -1}
                    aria-label={`${formatLongDate(day)}${available ? ", times available" : ", unavailable"}`}
                    aria-disabled={!available}
                    onClick={() => available && onSelect(key)}
                    className={`relative grid h-11 w-full max-w-11 place-items-center rounded-full text-sm transition focus:outline-none focus:ring-4 focus:ring-cyan-100 ${
                      loading
                        ? "animate-pulse text-slate-300"
                        : selected
                          ? "bg-cyan-600 font-bold text-white shadow-lg shadow-cyan-600/20"
                          : available
                            ? "font-bold text-slate-950 hover:bg-cyan-50 hover:text-cyan-700"
                            : "cursor-not-allowed text-slate-300"
                    }`}
                  >
                    {format(day, "d")}
                    {key === today ? (
                      <span
                        aria-hidden="true"
                        className={`absolute bottom-1.5 h-1 w-1 rounded-full ${selected ? "bg-white" : "bg-cyan-600"}`}
                      />
                    ) : null}
                  </button>
                </span>
              );
            })}
          </div>
        ))}
      </div>
    </div>
  );
}
