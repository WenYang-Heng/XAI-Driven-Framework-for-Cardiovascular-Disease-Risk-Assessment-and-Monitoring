import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Clock } from "lucide-react";
import { rangeLabel, type ScheduleView } from "../timeGrid";
import { MiniMonth } from "./MiniMonth";

type ScheduleToolbarProps = {
  view: ScheduleView;
  onViewChange: (view: ScheduleView) => void;
  days: Date[];
  onPick: (day: Date) => void;
  onToday: () => void;
  onPrevious: () => void;
  onNext: () => void;
  /** Opens the hours, time off and clinic details panel; hidden until the schedule has loaded. */
  onOpenSettings?: () => void;
};

const VIEW_OPTIONS: { value: ScheduleView; label: string }[] = [
  { value: "day", label: "Day" },
  { value: "week", label: "Week" },
];

const arrowClass =
  "grid h-10 w-10 place-items-center rounded-xl text-slate-600 transition hover:bg-slate-200/70 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100";

export function ScheduleToolbar({
  view,
  onViewChange,
  days,
  onPick,
  onToday,
  onPrevious,
  onNext,
  onOpenSettings,
}: ScheduleToolbarProps) {
  const [pickerOpen, setPickerOpen] = useState(false);
  const pickerRef = useRef<HTMLDivElement>(null);
  const unit = view === "week" ? "week" : "day";
  const label = rangeLabel(view, days);

  useEffect(() => {
    if (!pickerOpen) return;
    const close = (event: MouseEvent | KeyboardEvent) => {
      if (event instanceof KeyboardEvent ? event.key === "Escape" : !pickerRef.current?.contains(event.target as Node)) {
        setPickerOpen(false);
      }
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [pickerOpen]);

  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="flex flex-wrap items-center gap-1">
        <div ref={pickerRef} className="relative">
          <button
            type="button"
            aria-expanded={pickerOpen}
            aria-haspopup="dialog"
            onClick={() => setPickerOpen((open) => !open)}
            className="flex min-h-10 items-center gap-2 rounded-xl bg-slate-200/70 px-3 text-base font-semibold text-slate-950 transition hover:bg-slate-200 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
          >
            <span aria-live="polite">{label}</span>
          </button>
          {pickerOpen ? (
            <div role="dialog" aria-label="Pick a date" className="absolute left-0 top-full z-40 mt-2">
              <MiniMonth
                visibleDays={days}
                onPick={(day) => {
                  onPick(day);
                  setPickerOpen(false);
                }}
              />
            </div>
          ) : null}
        </div>
        <button type="button" aria-label={`Previous ${unit}`} onClick={onPrevious} className={arrowClass}>
          <ChevronLeft aria-hidden="true" className="h-5 w-5" />
        </button>
        <button type="button" aria-label={`Next ${unit}`} onClick={onNext} className={arrowClass}>
          <ChevronRight aria-hidden="true" className="h-5 w-5" />
        </button>
        <button
          type="button"
          onClick={onToday}
          className="min-h-10 rounded-xl px-3 text-sm font-semibold text-slate-700 transition hover:bg-slate-200/70 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
        >
          Today
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {onOpenSettings ? (
          <button
            type="button"
            onClick={onOpenSettings}
            className="flex min-h-10 items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 text-sm font-semibold text-slate-700 transition hover:bg-slate-50 hover:text-slate-950 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
          >
            <Clock aria-hidden="true" className="h-4 w-4" />
            Hours &amp; time off
          </button>
        ) : null}
        <div role="group" aria-label="Calendar view" className="flex rounded-xl border border-slate-200 bg-white p-0.5">
          {VIEW_OPTIONS.map(({ value, label: optionLabel }) => (
            <button
              key={value}
              type="button"
              aria-pressed={view === value}
              onClick={() => onViewChange(value)}
              className={`min-h-9 rounded-lg px-3 text-sm font-semibold transition focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 ${
                view === value ? "bg-slate-100 text-slate-950" : "text-muted hover:text-slate-950"
              }`}
            >
              {optionLabel}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
