import { useState } from "react";
import { ArrowRight, ChevronDown, Loader2, Target } from "lucide-react";
import type { RiskLevel, SimulationResult, SimulationWarning } from "../simulatorApi";
import { WarningItem } from "./SafetyPanel";

export const RISK_PILL: Record<RiskLevel, { label: string; className: string }> = {
  low: { label: "Low", className: "border-emerald-200 bg-emerald-50 text-emerald-800" },
  moderate: { label: "Moderate", className: "border-amber-200 bg-amber-50 text-amber-900" },
  high: { label: "High", className: "border-red-200 bg-red-50 text-red-800" },
};

const DOCTOR_LABELS: Record<string, string> = {
  glucose: "blood sugar",
  blood_pressure: "stage 2 blood pressure",
};

/** Whole percent, as on the Risk Explorer (the card is a rough guide; decimals would suggest false precision). */
export function formatPercent(value: number) {
  return value < 0.5 ? "<1%" : `${Math.round(value)}%`;
}

/** "About 15 out of 100 people" for lower-numeracy readers; below 0.5% says fewer than 1. */
export function naturalFrequency(percentage: number) {
  const people = Math.round(percentage);
  return percentage < 0.5 ? "Fewer than 1 out of 100 people" : `About ${people} out of 100 people`;
}

/**
 * The change between two estimates in whole percentage points, worked out from the rounded figures shown
 * on the page so the numbers always add up (e.g. 85% -> 30% is "55 percentage points lower"). A real change
 * smaller than one point says "Less than 1 percentage point".
 */
export function describeChange(fromPercentage: number, toPercentage: number) {
  const whole = Math.round(toPercentage) - Math.round(fromPercentage);
  const exact = toPercentage - fromPercentage;
  if (Math.abs(exact) < 0.05) return { text: "No change on this score", direction: 0 as const };
  const direction = exact < 0 ? (-1 as const) : (1 as const);
  const word = direction < 0 ? "lower" : "higher";
  if (whole === 0) return { text: `Less than 1 percentage point ${word}`, direction };
  const size = Math.abs(whole);
  return { text: `${size} percentage ${size === 1 ? "point" : "points"} ${word}`, direction };
}

export function RiskPill({ level }: { level: RiskLevel }) {
  const pill = RISK_PILL[level];
  return (
    <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${pill.className}`}>
      {pill.label} risk
    </span>
  );
}

/**
 * Sticky summary: current vs simulated 10-year chance of a heart attack or stroke, the change in
 * percentage points, a natural frequency, and the best achievable estimate on this score.
 * Absolute risk only: no relative reductions.
 */
export function RiskHero({
  result,
  hasChanges,
  isScoring,
  generalWarnings,
}: {
  result: SimulationResult;
  hasChanges: boolean;
  isScoring: boolean;
  /** Warnings not tied to one factor (e.g. many changes at once), shown as a badge in the header. */
  generalWarnings: SimulationWarning[];
}) {
  const now = result.baseline;
  const next = result.scenario;
  const best = result.best_achievable;
  const change = describeChange(now.risk_percentage, next.risk_percentage);
  const shown = hasChanges ? next : now;
  const doctor = best.with_your_doctor.map((factor) => DOCTOR_LABELS[factor]).filter(Boolean);
  const inHighBand = now.risk_category === "high" || next.risk_category === "high";
  const bestIsLower = best.risk_percentage < now.risk_percentage - 0.05;

  return (
    <div className={`grid gap-5 transition-opacity ${isScoring ? "opacity-60" : ""}`}>
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className="text-lg font-bold tracking-tight text-slate-950">Your 10-year chance of a heart attack or stroke</h3>
          <p className="mt-0.5 text-sm text-slate-500">Estimated by an 8-rule points score</p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {generalWarnings.length ? <GeneralWarningsBadge warnings={generalWarnings} /> : null}
          {isScoring ? <Loader2 className="h-5 w-5 animate-spin text-cyan-700" aria-label="Updating" /> : null}
        </div>
      </div>

      <div aria-live="polite" className="grid gap-4 rounded-[22px] bg-slate-50 p-5">
        <div className="flex flex-wrap items-center justify-center gap-4 sm:gap-6">
          <Figure label="Now" percentage={now.risk_percentage} level={now.risk_category} />
          {hasChanges ? (
            <>
              <ArrowRight
                aria-hidden="true"
                className={`h-6 w-6 ${change.direction < 0 ? "text-emerald-600" : change.direction > 0 ? "text-red-500" : "text-slate-400"}`}
              />
              <Figure label="With these changes" percentage={next.risk_percentage} level={next.risk_category} emphasised />
            </>
          ) : null}
        </div>
        {hasChanges ? <DeltaLine change={change} /> : null}
        <p className="text-center text-sm leading-6 text-slate-600">
          {naturalFrequency(shown.risk_percentage)} with {hasChanges ? "these" : "your current"} values would have a heart
          attack or stroke in the next 10 years.
        </p>
      </div>

      <div className="flex items-start gap-3 rounded-2xl border border-emerald-100 bg-emerald-50/60 p-4">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-white text-emerald-700">
          <Target aria-hidden="true" className="h-5 w-5" />
        </span>
        <div className="text-sm leading-6">
          <p className="font-semibold text-slate-900">
            Best achievable on this score: {formatPercent(best.risk_percentage)}{" "}
            <span className="ml-1 align-middle"><RiskPill level={best.risk_category} /></span>
          </p>
          <p className="text-slate-600">
            {bestIsLower
              ? "If every changeable factor on the score were below its cut-off. Your age, sex and diagnoses stay as they are."
              : "None of the changeable factors on this score are raising your estimate. Keep it up."}
          </p>
          {bestIsLower && doctor.length ? (
            <p className="mt-1 text-xs font-semibold text-emerald-800">
              Includes {doctor.join(" and ")} targets reached with your doctor.
            </p>
          ) : null}
        </div>
      </div>

      <RiskScale now={now.risk_percentage} next={hasChanges ? next.risk_percentage : null} best={best.risk_percentage} thresholds={result.risk_thresholds} />

      <div className="grid gap-1.5 border-t border-slate-100 pt-4 text-xs leading-5 text-slate-500">
        {inHighBand ? (
          <p className="font-semibold text-slate-600">
            In the high band this score tends to overestimate: on test data it predicted about 34% where about 24% actually
            had a heart attack or stroke.
          </p>
        ) : null}
        <p>{result.disclaimer} This is educational, not a diagnosis. Talk to a healthcare professional before changing any treatment.</p>
      </div>
    </div>
  );
}

function Figure({ label, percentage, level, emphasised = false }: { label: string; percentage: number; level: RiskLevel; emphasised?: boolean }) {
  return (
    <div className="grid justify-items-center gap-1.5 text-center">
      <span className="text-xs font-semibold text-slate-500">{label}</span>
      <span className={`font-bold tracking-tight text-slate-950 ${emphasised ? "text-4xl" : "text-3xl"}`}>{formatPercent(percentage)}</span>
      <RiskPill level={level} />
    </div>
  );
}

function DeltaLine({ change }: { change: ReturnType<typeof describeChange> }) {
  const tone = change.direction < 0 ? "text-emerald-700" : change.direction > 0 ? "text-red-700" : "text-slate-600";
  return <p className={`text-center text-sm font-semibold ${tone}`}>{change.text}</p>;
}

/** Low / moderate / high scale with markers for now, the scenario and the best achievable estimate. */
function RiskScale({
  now,
  next,
  best,
  thresholds,
}: {
  now: number;
  next: number | null;
  best: number;
  thresholds: SimulationResult["risk_thresholds"];
}) {
  const moderate = (thresholds.moderate ?? 0.1) * 100;
  const high = (thresholds.high ?? 0.2) * 100;
  const top = Math.max(40, Math.ceil((Math.max(now, next ?? 0) + 5) / 10) * 10);
  const at = (value: number) => `${(Math.max(0, Math.min(top, value)) / top) * 100}%`;

  return (
    <div className="grid gap-1 px-1" aria-hidden="true">
      <div className="relative h-14">
        <div className="absolute inset-x-0 top-6 flex h-2.5 overflow-hidden rounded-full">
          <div className="bg-emerald-200" style={{ width: at(moderate) }} />
          <div className="bg-amber-200" style={{ width: `calc(${at(high)} - ${at(moderate)})` }} />
          <div className="flex-1 bg-red-200" />
        </div>
        <Marker left={at(best)} label="Best" className="border-emerald-700 bg-emerald-500" below />
        <Marker left={at(now)} label="Now" className="border-slate-500 bg-white" />
        {next !== null ? <Marker left={at(next)} label="New" className="border-cyan-800 bg-cyan-600" below={Math.abs(next - best) > 4} /> : null}
      </div>
      <div className="relative h-4 text-[11px] font-semibold text-slate-500">
        <span className="absolute left-0">0%</span>
        <span className="absolute -translate-x-1/2" style={{ left: at(moderate) }}>{Math.round(moderate)}%</span>
        <span className="absolute -translate-x-1/2" style={{ left: at(high) }}>{Math.round(high)}%</span>
        <span className="absolute right-0">{top}%</span>
      </div>
    </div>
  );
}

function Marker({ left, label, className, below = false }: { left: string; label: string; className: string; below?: boolean }) {
  return (
    <div className="absolute top-[18px] -translate-x-1/2" style={{ left }}>
      <div className={`h-5 w-2.5 rounded-full border-2 shadow-sm ${className}`} />
      <span className={`absolute left-1/2 -translate-x-1/2 whitespace-nowrap text-[11px] font-bold text-slate-700 ${below ? "top-6" : "-top-[18px]"}`}>
        {label}
      </span>
    </div>
  );
}

function GeneralWarningsBadge({ warnings }: { warnings: SimulationWarning[] }) {
  const [open, setOpen] = useState(false);
  const danger = warnings.some((warning) => warning.severity === "danger");
  return (
    <div className="relative">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
        className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-semibold ${
          danger ? "border-red-200 bg-red-50 text-red-800" : "border-amber-200 bg-amber-50 text-amber-900"
        }`}
      >
        {warnings.length === 1 ? "1 thing to check" : `${warnings.length} things to check`}
        <ChevronDown aria-hidden="true" className={`h-3.5 w-3.5 transition ${open ? "rotate-180" : ""}`} />
      </button>
      {open ? (
        <div className="absolute right-0 z-20 mt-2 grid w-72 gap-2 rounded-2xl border border-slate-200 bg-white p-2 shadow-lg">
          {warnings.map((warning) => (
            <WarningItem key={`${warning.code}-${warning.lever ?? "all"}`} warning={warning} />
          ))}
        </div>
      ) : null}
    </div>
  );
}
