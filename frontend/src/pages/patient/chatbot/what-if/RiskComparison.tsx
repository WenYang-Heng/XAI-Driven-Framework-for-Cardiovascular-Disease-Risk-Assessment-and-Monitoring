import { ArrowDown, ArrowUp, Equal } from "lucide-react";

type Estimate = { percentage: number; label: string };

export type ComparedScenario = {
  name: string;
  /** Null while it is worked out, or when it can't be: `status` stands in its place. */
  estimate: Estimate | null;
  status?: string;
  changeText: string;
  direction: -1 | 0 | 1;
  /** An unsafe scenario is not shown as progress, whatever its number. */
  neutral: boolean;
};

const TONES = {
  lower: { text: "text-emerald-800", bar: "bg-emerald-600" },
  higher: { text: "text-rose-800", bar: "bg-rose-600" },
  neutral: { text: "text-slate-700", bar: "bg-slate-500" },
} as const;

const toneOf = ({ neutral, direction }: ComparedScenario) => (neutral || direction === 0 ? "neutral" : direction < 0 ? "lower" : "higher");

/**
 * The estimate now against one or two scenarios, as bars, and the difference for the `active` one in words. A bar is always
 * out of 100%, so the same estimate has the same length everywhere and a higher one is never shorter. The figures are the
 * server's; the bars only draw them, so they are hidden from screen readers.
 */
export function RiskComparison({ now, scenarios, active = 0 }: { now: Estimate; scenarios: ComparedScenario[]; active?: number }) {
  const current = scenarios[active];
  // An arrow still tells the direction of an unsafe scenario; only its colour stays neutral.
  const Icon = current.direction === 0 ? Equal : current.direction < 0 ? ArrowDown : ArrowUp;
  const row = "grid grid-cols-[5.5rem_minmax(0,1fr)_3.25rem] items-center gap-2";
  const track = "relative h-3 overflow-hidden rounded-full bg-slate-100";
  const fill = "absolute inset-y-0 left-0 rounded-full";

  return (
    <div className="grid gap-2" data-tone={toneOf(current)}>
      <p className={row}>
        <span className="text-xs text-slate-600">Now</span>
        <span aria-hidden="true" className={track}>
          <span data-bar="now" className={`${fill} bg-slate-400`} style={{ width: `${now.percentage}%` }} />
        </span>
        <span className="text-right text-base font-semibold tabular-nums text-slate-600">{now.label}</span>
      </p>
      {scenarios.map((scenario, index) => {
        const isActive = index === active;
        const name = <span className={`text-xs ${isActive ? "font-semibold text-slate-800" : "text-slate-600"}`}>{scenario.name}</span>;
        return scenario.estimate ? (
          <p key={scenario.name} className={row}>
            {name}
            <span aria-hidden="true" className={track}>
              <span data-bar="next" className={`${fill} ${TONES[toneOf(scenario)].bar}`} style={{ width: `${scenario.estimate.percentage}%` }} />
            </span>
            <span {...(isActive ? { "data-scenario-label": true } : {})} className={`text-right leading-6 tabular-nums ${isActive ? "text-xl font-bold text-slate-950" : "text-base font-semibold text-slate-700"}`}>
              {scenario.estimate.label}
            </span>
          </p>
        ) : (
          <p key={scenario.name} className="grid min-h-6 grid-cols-[5.5rem_minmax(0,1fr)] items-center gap-2">
            {name}
            <span className={`text-sm text-slate-700 ${isActive ? "font-semibold" : ""}`}>{scenario.status}</span>
          </p>
        );
      })}
      {current.estimate ? (
        <p data-change-text className={`flex items-center gap-1.5 text-sm font-semibold tabular-nums ${TONES[toneOf(current)].text}`}>
          <Icon aria-hidden="true" className="h-4 w-4 shrink-0" />
          {current.changeText}
        </p>
      ) : null}
    </div>
  );
}
