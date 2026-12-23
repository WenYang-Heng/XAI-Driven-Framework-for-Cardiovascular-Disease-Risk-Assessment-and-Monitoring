import { ArrowDown, ArrowUp, Equal } from "lucide-react";

type Estimate = { percentage: number; label: string };

type RiskComparisonProps = {
  now: Estimate;
  /** Null while it is worked out, or when it can't be: `status` stands in its place. */
  next: Estimate | null;
  nextName: string;
  status?: string;
  changeText?: string;
  direction?: -1 | 0 | 1;
  /** An unsafe scenario is not shown as progress, whatever its number. */
  neutral?: boolean;
};

const TONES = {
  lower: { text: "text-emerald-800", bar: "bg-emerald-600" },
  higher: { text: "text-rose-800", bar: "bg-rose-600" },
  neutral: { text: "text-slate-700", bar: "bg-slate-500" },
} as const;

/**
 * Two estimates as bars, and the difference in words. A bar is always out of 100%, so the same estimate has the same length on
 * every card and a higher one is never shorter. The figures are the server's; the bars only draw them, so they are hidden
 * from screen readers.
 */
export function RiskComparison({ now, next, nextName, status, changeText, direction = 0, neutral = false }: RiskComparisonProps) {
  const toneName = neutral || direction === 0 ? "neutral" : direction < 0 ? "lower" : "higher";
  const tone = TONES[toneName];
  // An arrow still tells the direction of an unsafe scenario; only its colour stays neutral.
  const Icon = direction === 0 ? Equal : direction < 0 ? ArrowDown : ArrowUp;
  const row = "grid grid-cols-[5.5rem_minmax(0,1fr)_3.25rem] items-center gap-2";
  const track = "relative h-3 overflow-hidden rounded-full bg-slate-100";
  const fill = "absolute inset-y-0 left-0 rounded-full";

  return (
    <div className="grid gap-2" data-tone={toneName}>
      <p className={row}>
        <span className="text-xs text-slate-600">Now</span>
        <span aria-hidden="true" className={track}>
          <span data-bar="now" className={`${fill} bg-slate-400`} style={{ width: `${now.percentage}%` }} />
        </span>
        <span className="text-right text-base font-semibold tabular-nums text-slate-600">{now.label}</span>
      </p>
      {next ? (
        <p className={row}>
          <span className="text-xs font-semibold text-slate-800">{nextName}</span>
          <span aria-hidden="true" className={track}>
            <span data-bar="next" className={`${fill} ${tone.bar}`} style={{ width: `${next.percentage}%` }} />
          </span>
          <span data-scenario-label className="text-right text-xl font-bold leading-6 tabular-nums text-slate-950">{next.label}</span>
        </p>
      ) : (
        <p className="grid min-h-6 grid-cols-[5.5rem_minmax(0,1fr)] items-center gap-2">
          <span className="text-xs font-semibold text-slate-800">{nextName}</span>
          <span className="text-sm font-semibold text-slate-700">{status}</span>
        </p>
      )}
      {next && changeText ? (
        <p data-change-text className={`flex items-center gap-1.5 text-sm font-semibold tabular-nums ${tone.text}`}>
          <Icon aria-hidden="true" className="h-4 w-4 shrink-0" />
          {changeText}
        </p>
      ) : null}
    </div>
  );
}
