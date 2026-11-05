import { ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "../../../../components/ui/Button";
import type { ScheduleView } from "../timeGrid";

type ScheduleToolbarProps = {
  view: ScheduleView;
  onViewChange: (view: ScheduleView) => void;
  label: string;
  onToday: () => void;
  onPrevious: () => void;
  onNext: () => void;
};

const VIEW_OPTIONS: { value: ScheduleView; label: string }[] = [
  { value: "day", label: "Day" },
  { value: "week", label: "Week" },
];

const iconButton =
  "grid h-11 w-11 place-items-center rounded-2xl border border-slate-200 bg-white text-slate-700 transition hover:border-cyan-200 hover:bg-cyan-50 focus:outline-none focus:ring-4 focus:ring-cyan-100";

export function ScheduleToolbar({ view, onViewChange, label, onToday, onPrevious, onNext }: ScheduleToolbarProps) {
  const unit = view === "week" ? "week" : "day";

  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <Button variant="secondary" onClick={onToday}>
          Today
        </Button>
        <button type="button" aria-label={`Previous ${unit}`} onClick={onPrevious} className={iconButton}>
          <ChevronLeft aria-hidden="true" className="h-5 w-5" />
        </button>
        <button type="button" aria-label={`Next ${unit}`} onClick={onNext} className={iconButton}>
          <ChevronRight aria-hidden="true" className="h-5 w-5" />
        </button>
        <h3 aria-live="polite" className="min-w-0 text-lg font-semibold text-slate-950">
          {label}
        </h3>
      </div>

      <div role="group" aria-label="Calendar view" className="flex rounded-2xl bg-slate-100 p-1">
        {VIEW_OPTIONS.map(({ value: option, label: optionLabel }) => (
          <button
            key={option}
            type="button"
            aria-pressed={view === option}
            onClick={() => onViewChange(option)}
            className={`min-h-11 rounded-xl px-4 text-sm font-semibold transition focus:outline-none focus:ring-4 focus:ring-cyan-100 ${
              view === option ? "bg-white text-cyan-700 shadow-sm" : "text-slate-600 hover:text-slate-950"
            }`}
          >
            {optionLabel}
          </button>
        ))}
      </div>
    </div>
  );
}
