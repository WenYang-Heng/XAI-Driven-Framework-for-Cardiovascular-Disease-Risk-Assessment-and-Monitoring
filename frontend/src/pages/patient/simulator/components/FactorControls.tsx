import type { ReactNode } from "react";
import { Info } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import type { SimulationCrossing, SimulationWarning } from "../simulatorApi";
import { WarningItem } from "./SafetyPanel";

type Mark = { value: number; label: string };

/** One changeable factor: header with "was …", the control, then inline notes and safety warnings. */
export function ControlCard({
  icon: Icon,
  label,
  status,
  changed,
  was,
  warnings = [],
  crossings = [],
  children,
}: {
  icon: LucideIcon;
  label: string;
  /** Whether this factor's score line applies now (e.g. "Raising your score" / "Below the score's cut-off"). */
  status?: { text: string; tone: "raises" | "clear" | "muted" };
  changed: boolean;
  was: string;
  warnings?: SimulationWarning[];
  crossings?: SimulationCrossing[];
  children: ReactNode;
}) {
  const border = warnings.some((warning) => warning.severity === "danger")
    ? "border-red-300"
    : warnings.length
      ? "border-amber-300"
      : changed
        ? "border-cyan-300"
        : "border-slate-200";
  const statusTone =
    status?.tone === "raises" ? "text-amber-800" : status?.tone === "clear" ? "text-emerald-700" : "text-slate-500";
  return (
    <div className={`grid content-start gap-3 rounded-2xl border bg-white p-4 ${border}`}>
      <div className="flex items-start justify-between gap-3">
        <span className="grid gap-0.5">
          <span className="flex items-center gap-2 font-bold text-slate-800">
            <Icon aria-hidden="true" className="h-4 w-4 text-cyan-700" />
            {label}
          </span>
          {status ? <span className={`text-xs font-semibold ${statusTone}`}>{status.text}</span> : null}
        </span>
        {changed ? <span className="shrink-0 rounded-full bg-cyan-50 px-2.5 py-0.5 text-xs font-semibold text-cyan-800">Was {was}</span> : null}
      </div>
      {children}
      {crossings.map((crossing) => (
        <p key={crossing.field} className="flex items-start gap-2 rounded-xl bg-slate-50 px-3 py-2 text-xs leading-5 text-slate-600">
          <Info aria-hidden="true" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" />
          <span>
            A small change ({formatNumber(crossing.from_value)} → {formatNumber(crossing.to_value)}) crossed the score's cut-off of{" "}
            {formatNumber(crossing.threshold)}, so the estimate jumps. Real risk changes gradually, so the size of this jump
            overstates the difference.
          </span>
        </p>
      ))}
      {warnings.map((warning) => (
        <WarningItem key={`${warning.code}-${warning.lever ?? "all"}`} warning={warning} />
      ))}
    </div>
  );
}

/**
 * A slider with two marks: the clinical goal (green) and the score cut-off ("score milestone", slate).
 * `display` turns the slider value into what is shown, e.g. weight in kg with its BMI.
 */
export function Track({
  label,
  value,
  min,
  max,
  step = 1,
  unit,
  goal,
  milestone,
  display,
  onChange,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  unit: string;
  goal?: Mark;
  milestone?: Mark;
  display?: (value: number) => ReactNode;
  onChange: (value: number) => void;
}) {
  const position = (number: number) => `${((Math.max(min, Math.min(max, number)) - min) / (max - min)) * 100}%`;
  const reachedGoal = goal ? value < goal.value : false;
  return (
    <label className="grid gap-1.5">
      <span className="flex justify-between gap-3 text-sm">
        <span className="text-slate-500">{label}</span>
        <strong className="flex items-center gap-1.5 text-slate-950">
          {reachedGoal ? <span className="text-xs font-semibold text-emerald-700">At goal</span> : null}
          {display ? display(value) : `${value} ${unit}`}
        </strong>
      </span>
      <input
        className="w-full accent-cyan-700"
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(event) => onChange(Number(event.target.value))}
      />
      {goal || milestone ? (
        <span aria-hidden="true" className="relative mx-2 h-9">
          <span className="absolute inset-x-0 top-1 h-1.5 rounded-full bg-slate-100" />
          {goal ? (
            <>
              <span className="absolute top-1 h-1.5 rounded-l-full bg-emerald-300" style={{ left: 0, width: position(goal.value) }} />
              <TickLabel left={position(goal.value)} className="text-emerald-700" text={goal.label} />
            </>
          ) : null}
          {milestone ? <TickLabel left={position(milestone.value)} className="text-slate-500" text={milestone.label} dashed /> : null}
        </span>
      ) : null}
    </label>
  );
}

function TickLabel({ left, text, className, dashed = false }: { left: string; text: string; className: string; dashed?: boolean }) {
  return (
    <span className="absolute top-0 -translate-x-1/2" style={{ left }}>
      <span className={`mx-auto block h-3.5 w-0.5 ${dashed ? "bg-slate-400" : "bg-emerald-600"}`} />
      <span className={`mt-0.5 block whitespace-nowrap text-[11px] font-semibold ${className}`}>{text}</span>
    </span>
  );
}

export function Segmented<Value extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: Value;
  options: { value: Value; label: string }[];
  onChange: (value: Value) => void;
  label: string;
}) {
  return (
    <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={label}>
      {options.map((option) => {
        const selected = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={selected}
            onClick={() => onChange(option.value)}
            className={`rounded-xl border px-3 py-1.5 text-sm font-semibold transition ${
              selected
                ? "border-cyan-700 bg-cyan-700 text-white"
                : "border-slate-200 bg-white text-slate-600 hover:border-cyan-200 hover:bg-cyan-50"
            }`}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}

function formatNumber(value: number) {
  return Math.round(value * 10) / 10;
}
