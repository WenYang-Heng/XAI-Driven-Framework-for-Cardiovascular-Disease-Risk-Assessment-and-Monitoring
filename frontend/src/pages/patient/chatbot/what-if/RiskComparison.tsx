import { ArrowDown, ArrowUp, Equal, TriangleAlert } from "lucide-react";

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
  /** Its warning, by name: marked on the row, because the full text is only shown for the scenario being edited. */
  warning?: string;
};

const TONES = {
  lower: { pill: "bg-emerald-50 text-emerald-700", bar: "bg-emerald-600" },
  higher: { pill: "bg-amber-50 text-amber-700", bar: "bg-amber-600" },
  neutral: { pill: "bg-slate-100 text-slate-600", bar: "bg-slate-500" },
} as const;

/** The same estimate as now is teal; an unsafe scenario stays grey. */
const barOf = (scenario: ComparedScenario) => (!scenario.neutral && scenario.direction === 0 ? "bg-cyan-700" : TONES[toneOf(scenario)].bar);

const toneOf = ({ neutral, direction }: ComparedScenario) => (neutral || direction === 0 ? "neutral" : direction < 0 ? "lower" : "higher");

/**
 * The estimate now against one or two scenarios, as bars, and the difference for the `active` one in words. A bar is always
 * out of 100%, so the same estimate has the same length everywhere and a higher one is never shorter. The figures are the
 * server's; the bars only draw them, so they are hidden from screen readers. With two scenarios the active row is marked.
 */
export function RiskComparison({ now, scenarios, active = 0 }: { now: Estimate; scenarios: ComparedScenario[]; active?: number }) {
  const current = scenarios[active];
  // An arrow still tells the direction of an unsafe scenario; only its colour stays neutral.
  const Icon = current.direction === 0 ? Equal : current.direction < 0 ? ArrowDown : ArrowUp;
  const row = "grid min-h-6 sm:min-h-7 grid-cols-[92px_minmax(0,1fr)_3.25rem] items-center gap-2.5";
  const compared = scenarios.length > 1;
  const track = "relative h-2 overflow-hidden rounded-full bg-slate-100";
  const fill = "absolute inset-y-0 left-0 rounded-full";

  return (
    <div className="grid gap-1" data-tone={toneOf(current)}>
      <p className={row}>
        <span className="text-xs text-slate-600">Now</span>
        <span aria-hidden="true" className={track}>
          <span data-bar="now" className={`${fill} bg-slate-400`} style={{ width: `${now.percentage}%` }} />
        </span>
        <span className="text-right text-base font-bold tabular-nums text-slate-900">{now.label}</span>
      </p>
      {scenarios.map((scenario, index) => {
        const isActive = index === active;
        const name = (
          <span className={`text-xs ${isActive ? `font-semibold ${compared ? "text-cyan-700" : "text-slate-800"}` : "text-slate-600"}`}>{scenario.name}
            {scenario.warning ? (
              <span title={scenario.warning}>
                <TriangleAlert aria-hidden="true" className={`ml-1 inline h-3.5 w-3.5 align-[-2px] ${scenario.neutral ? "text-rose-600" : "text-amber-600"}`} />
                <span className="sr-only"> (warning: {scenario.warning})</span>
              </span>
            ) : null}
          </span>
        );
        return scenario.estimate ? (
          <p key={scenario.name} data-active-row={scenarios.length > 1 && isActive ? true : undefined} className={row}>
            {name}
            <span aria-hidden="true" className={track}>
              <span data-bar="next" className={`${fill} ${barOf(scenario)}`} style={{ width: `${scenario.estimate.percentage}%` }} />
            </span>
            <span {...(isActive ? { "data-scenario-label": true } : {})} className={`text-right leading-6 tabular-nums ${compared ? `text-base font-bold ${isActive ? "text-cyan-700" : "text-slate-900"}` : "text-xl font-bold text-slate-950"}`}>
              {scenario.estimate.label}
            </span>
          </p>
        ) : (
          <p key={scenario.name} data-active-row={scenarios.length > 1 && isActive ? true : undefined} className={`grid min-h-6 sm:min-h-7 grid-cols-[92px_minmax(0,1fr)] items-center gap-2.5`}>
            {name}
            <span className={`text-sm text-slate-700 ${isActive ? "font-semibold" : ""}`}>{scenario.status}</span>
          </p>
        );
      })}
      {current.estimate ? (
        <p data-change-text className={`mt-1 inline-flex items-center gap-1.5 justify-self-start rounded-full px-2.5 py-1 text-xs font-semibold leading-4 tabular-nums ${TONES[toneOf(current)].pill}`}>
          <Icon aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
          {scenarios.length > 1 ? `${current.name}: ` : ""}{current.changeText}
        </p>
      ) : null}
    </div>
  );
}
