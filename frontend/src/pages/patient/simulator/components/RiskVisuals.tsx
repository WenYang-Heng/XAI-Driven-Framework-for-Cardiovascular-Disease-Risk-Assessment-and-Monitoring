import { User } from "lucide-react";
import type { RiskLevel, SimulationResult } from "../simulatorApi";

// 8-rule score card bands (10% and 20%), used when a result carries none.
const DEFAULT_THRESHOLDS = { moderate: 0.1, high: 0.2 };

const RISK_TEXT: Record<RiskLevel, string> = {
  low: "text-emerald-600",
  moderate: "text-amber-500",
  high: "text-red-600",
};

export function thresholdsOf(result: Pick<SimulationResult, "risk_thresholds">) {
  return {
    moderate: result.risk_thresholds?.moderate ?? DEFAULT_THRESHOLDS.moderate,
    high: result.risk_thresholds?.high ?? DEFAULT_THRESHOLDS.high,
  };
}

/** 100 people: filled = estimated to have a heart attack or stroke in 10 years under the scenario; green outline = the difference vs now. */
export function RiskIconArray({
  current,
  projected,
  category,
}: {
  current: number;
  projected: number;
  category: RiskLevel;
}) {
  const now = Math.round(current);
  const next = Math.round(projected);
  const cells = Array.from({ length: 100 }, (_, index) => {
    if (index < Math.min(now, next)) return "affected";
    if (index < now) return "avoided";
    if (index < next) return "added";
    return "clear";
  });
  const avoided = Math.max(0, now - next);
  const added = Math.max(0, next - now);

  return (
    <figure className="grid gap-3">
      <div
        role="img"
        aria-label={`About ${next} in 100 people with these values, compared with ${now} in 100 with your current values.`}
        className="grid w-full max-w-[18rem] grid-cols-10 gap-0.5 justify-self-center"
      >
        {cells.map((cell, index) => (
          <User
            key={index}
            aria-hidden="true"
            className={`h-full w-full ${
              cell === "affected"
                ? RISK_TEXT[category]
                : cell === "avoided"
                  ? "text-emerald-400"
                  : cell === "added"
                    ? "text-red-400"
                    : "text-slate-200"
            }`}
            fill={cell === "clear" || cell === "avoided" ? "none" : "currentColor"}
            strokeWidth={cell === "avoided" ? 2.25 : 1.5}
          />
        ))}
      </div>
      <figcaption className="grid gap-1.5 text-sm leading-6 text-slate-600">
        <span>
          If 100 people had these values, the score would expect about{" "}
          <strong className="text-slate-950">{next}</strong> of them to have a heart attack or stroke in the next 10 years
          {now !== next ? <> (compared with {now} with your current values)</> : null}.
        </span>
        <span className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-500">
          <Legend className={RISK_TEXT[category]} filled label="Heart attack or stroke" />
          {avoided ? <Legend className="text-emerald-400" label={`${avoided} fewer than now`} /> : null}
          {added ? <Legend className="text-red-400" filled label={`${added} more than now`} /> : null}
        </span>
      </figcaption>
    </figure>
  );
}

function Legend({ className, label, filled = false }: { className: string; label: string; filled?: boolean }) {
  return (
    <span className="inline-flex items-center gap-1">
      <User aria-hidden="true" className={`h-3.5 w-3.5 ${className}`} fill={filled ? "currentColor" : "none"} strokeWidth={filled ? 1.5 : 2.25} />
      {label}
    </span>
  );
}

/** Low / moderate / high band using the model's own cut-offs, with markers for now and projected. */
export function RiskBand({
  current,
  projected,
  thresholds,
}: {
  current: number;
  projected: number;
  thresholds: { moderate: number; high: number };
}) {
  const moderate = thresholds.moderate * 100;
  const high = thresholds.high * 100;
  const clamp = (value: number) => Math.max(0, Math.min(100, value));

  return (
    <div className="grid gap-1 px-2">
      <div className="relative h-16">
        <div className="absolute inset-x-0 top-[26px] flex h-3 overflow-hidden rounded-full">
          <div className="bg-emerald-200" style={{ width: `${moderate}%` }} />
          <div className="bg-amber-200" style={{ width: `${high - moderate}%` }} />
          <div className="flex-1 bg-red-200" />
        </div>
        <Marker position={clamp(current)} label="Now" className="border-slate-500 bg-white" />
        <Marker position={clamp(projected)} label="Projected" className="border-cyan-800 bg-cyan-600" below />
      </div>
      <div className="relative h-4 text-[11px] font-semibold text-slate-500">
        <span className="absolute left-0">Low</span>
        <span className="absolute -translate-x-1/2" style={{ left: `${moderate}%` }}>{Math.round(moderate)}%</span>
        <span className="absolute -translate-x-1/2" style={{ left: `${high}%` }}>{Math.round(high)}%</span>
        <span className="absolute right-0">High</span>
      </div>
    </div>
  );
}

function Marker({ position, label, className, below = false }: { position: number; label: string; className: string; below?: boolean }) {
  return (
    <div className="absolute top-5 -translate-x-1/2" style={{ left: `${position}%` }}>
      <div className={`h-6 w-3 rounded-full border-2 shadow-sm ${className}`} />
      <span
        className={`absolute left-1/2 -translate-x-1/2 whitespace-nowrap text-[11px] font-bold text-slate-700 ${
          below ? "top-7" : "-top-5"
        }`}
      >
        {label}
      </span>
    </div>
  );
}
