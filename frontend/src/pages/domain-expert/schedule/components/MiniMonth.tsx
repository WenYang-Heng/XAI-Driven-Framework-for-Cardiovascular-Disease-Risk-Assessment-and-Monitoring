import { useState } from "react";
import {
  addMonths,
  eachDayOfInterval,
  endOfMonth,
  endOfWeek,
  format,
  isSameDay,
  isSameMonth,
  isToday,
  startOfMonth,
  startOfWeek,
} from "date-fns";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { WEEK_STARTS_ON } from "../timeGrid";

const WEEKDAYS = ["S", "M", "T", "W", "T", "F", "S"];

type MiniMonthProps = {
  /** Days currently shown in the main grid; highlighted as a band. */
  visibleDays: Date[];
  onPick: (day: Date) => void;
};

/** Compact Sunday-first month picker used in the schedule toolbar popover. */
export function MiniMonth({ visibleDays, onPick }: MiniMonthProps) {
  const [month, setMonth] = useState(() => startOfMonth(visibleDays[0]));
  const days = eachDayOfInterval({
    start: startOfWeek(startOfMonth(month), { weekStartsOn: WEEK_STARTS_ON }),
    end: endOfWeek(endOfMonth(month), { weekStartsOn: WEEK_STARTS_ON }),
  });
  const isVisible = (day: Date) => visibleDays.some((visible) => isSameDay(visible, day));

  return (
    <div className="w-72 rounded-2xl border border-slate-200 bg-white p-3 shadow-xl">
      <div className="flex items-center justify-between px-1">
        <p className="text-base font-semibold text-slate-950">{format(month, "MMMM yyyy")}</p>
        <div className="flex">
          <button type="button" aria-label="Previous month" onClick={() => setMonth(addMonths(month, -1))} className="grid h-9 w-9 place-items-center rounded-lg text-slate-500 hover:bg-slate-100">
            <ChevronLeft aria-hidden="true" className="h-4 w-4" />
          </button>
          <button type="button" aria-label="Next month" onClick={() => setMonth(addMonths(month, 1))} className="grid h-9 w-9 place-items-center rounded-lg text-slate-500 hover:bg-slate-100">
            <ChevronRight aria-hidden="true" className="h-4 w-4" />
          </button>
        </div>
      </div>
      <div className="mt-2 grid grid-cols-7 text-center text-xs font-semibold text-muted">
        {WEEKDAYS.map((label, index) => (
          <span key={index} className="py-1">
            {label}
          </span>
        ))}
      </div>
      <div className="grid grid-cols-7 gap-y-1">
        {days.map((day) => {
          const today = isToday(day);
          const inWeek = isVisible(day);
          return (
            <button
              key={day.toISOString()}
              type="button"
              aria-label={format(day, "EEEE d MMMM yyyy")}
              aria-current={today ? "date" : undefined}
              onClick={() => onPick(day)}
              className={`mx-auto grid h-9 w-9 place-items-center rounded-lg text-sm transition focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 ${
                today
                  ? "bg-cyan-600 font-semibold text-white"
                  : inWeek
                    ? "bg-slate-100 font-semibold text-slate-950"
                    : isSameMonth(day, month)
                      ? "text-slate-800 hover:bg-slate-100"
                      : "text-slate-400 hover:bg-slate-100"
              }`}
            >
              {format(day, "d")}
            </button>
          );
        })}
      </div>
    </div>
  );
}
