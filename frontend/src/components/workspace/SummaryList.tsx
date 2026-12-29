import type { ReactNode } from "react";

/** Facts as label and value, one per line, such as a patient's history. */
export function SummaryList({ rows, className = "" }: { rows: { label: string; value: ReactNode; note?: ReactNode }[]; className?: string }) {
  return (
    <dl className={`divide-y divide-slate-100 text-sm ${className}`}>
      {rows.map((row) => (
        <div key={row.label} className="flex flex-wrap items-baseline justify-between gap-x-4 py-2.5">
          <dt className="text-slate-600">{row.label}</dt>
          <dd className="text-right font-semibold tabular-nums text-slate-950">{row.value}</dd>
          {row.note ? <dd className="basis-full text-xs text-slate-600">{row.note}</dd> : null}
        </div>
      ))}
    </dl>
  );
}
