import type { EstimateContext, RiskLevel } from '../../types';
import { peopleIn100, scaleMax } from '../../effects';
import { riskLabel, riskPercent } from '../../utils';

const bandColors: Record<RiskLevel, string> = {
  low: "bg-emerald-100 text-emerald-900",
  moderate: "bg-amber-100 text-amber-900",
  high: "bg-red-100 text-red-900",
};

export function EstimateSummary({
  risk,
  level,
  estimateOf,
  range,
  models,
}: {
  risk: number;
  level: RiskLevel;
  /** What the percentage counts (studies.ts). */
  estimateOf: string;
  range: EstimateContext["model_range"];
  /** Whether the other models from the same study agree, in words. */
  models: string | null;
}) {
  const rangeText = range ? `Model range ${riskPercent(range.low)} to ${riskPercent(range.high)}.` : null;
  return (
    <div className="grid items-center gap-x-10 gap-y-6 md:grid-cols-2 print:grid-cols-2">
      <div>
        <p className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <span className="text-7xl font-semibold leading-none tracking-tight text-slate-950">{riskPercent(risk)}</span>
          <span className={`rounded-md px-3 py-1 text-base font-semibold ${bandColors[level]}`}>{riskLabel(level)} risk</span>
        </p>
        <p className="mt-4 max-w-[48ch] text-base leading-7 text-slate-700">
          Estimated chance of {estimateOf} within 10 years: {peopleIn100(risk)} people with these readings.
        </p>
      </div>
      <div>
        <RiskScale risk={risk} level={level} range={range} />
        {rangeText || models ? (
          <p className="mt-3 text-sm leading-6 text-slate-600">{[rangeText, models].filter(Boolean).join(" ")}</p>
        ) : null}
      </div>
    </div>
  );
}

function RiskScale({ risk, level, range }: { risk: number; level: RiskLevel; range: EstimateContext["model_range"] }) {
  const end = scaleMax(risk, range?.high);
  const at = (value: number) => `${(value / end) * 100}%`;
  const bands: [RiskLevel, number][] = [["low", 0.1], ["moderate", 0.1], ["high", end - 0.2]];
  const label = [
    `Scale from 0% to ${riskPercent(end)}. Low is under 10%, moderate 10% to 20%, high 20% and above.`,
    `This patient is at ${riskPercent(risk)}, ${level}.`,
    range ? `Model range ${riskPercent(range.low)} to ${riskPercent(range.high)}.` : "",
  ].join(" ").trim();
  return (
    <div role="img" aria-label={label}>
      <div className="relative h-7">
        {range ? (
          <span className="absolute top-3 h-0.5 bg-slate-900" style={{ left: at(range.low), width: at(range.high - range.low) }} />
        ) : null}
        <span className="absolute top-1.5 h-3.5 w-3.5 -translate-x-1/2 rounded-full bg-slate-900 ring-2 ring-white" style={{ left: at(risk) }} />
      </div>
      <div className="flex text-center text-xs font-medium">
        {bands.map(([band, width]) => (
          <span key={band} className={`overflow-hidden border-r-2 border-white py-1.5 last:border-r-0 ${bandColors[band]}`} style={{ width: at(width) }}>
            {band === "moderate" && end > 0.4 ? "Mod." : riskLabel(band)}
          </span>
        ))}
      </div>
      <div className="relative mt-1 h-4 text-xs text-slate-500">
        <span className={`absolute left-0 ${end > 0.6 ? "max-sm:hidden" : ""}`}>0%</span>
        <span className="absolute -translate-x-1/2" style={{ left: at(0.1) }}>10%</span>
        <span className="absolute -translate-x-1/2" style={{ left: at(0.2) }}>20%</span>
        <span className="absolute right-0">{riskPercent(end)}</span>
      </div>
    </div>
  );
}
