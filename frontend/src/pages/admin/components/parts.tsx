import type { ReactNode } from "react";
import { Button } from "../../../components/ui/Button";
import { Card } from "../../../components/ui/Card";
import { Notice } from "../../../components/ui/Notice";
import type { Summary } from "../summaries";

/** Checked with the dataviz palette validator: they stay apart for colour-blind readers. */
export const CHART = { here: "#0891b2", other: "#7c3aed", problem: "#ea580c", grid: "#e2e8f0", ink: "#64748b" };

/** Legend names stay in the text colour; the swatch beside them carries the series colour. */
export const legendText = (name: string) => <span className="text-slate-700">{name}</span>;

const dateTime = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short" });
const day = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });
export const formatDateTime = (value: string) => dateTime.format(new Date(value));
export const formatDate = (value: string) => day.format(new Date(value));

export function Loadable<T>({ data, error, onRetry, children }: {
  data?: T; error?: string; onRetry: () => void; children: (data: T) => ReactNode;
}) {
  if (error) {
    return (
      <Notice tone="danger" role="alert" className="flex flex-wrap items-center justify-between gap-3">
        <span>{error}</span>
        <Button type="button" variant="secondary" onClick={onRetry}>Try again</Button>
      </Notice>
    );
  }
  if (!data) return <p role="status" className="p-6 text-center text-sm text-slate-600">Loading…</p>;
  return <>{children(data)}</>;
}

export function SummaryNotice({ summary }: { summary: Summary }) {
  return (
    <Notice tone={summary.tone}>
      <p className="font-semibold">{summary.title}</p>
      <p className="mt-1">{summary.detail}</p>
    </Notice>
  );
}

export function Stat({ label, value, detail }: { label: string; value: ReactNode; detail?: ReactNode }) {
  return (
    <Card className="p-5">
      <p className="text-sm font-semibold text-slate-600">{label}</p>
      <p className="mt-2 text-3xl font-bold tracking-tight text-slate-950">{value}</p>
      {detail ? <p className="mt-1 text-sm text-slate-600">{detail}</p> : null}
    </Card>
  );
}

/** `narrow`: few enough columns to fit a phone without scrolling sideways. */
export function Table({ head, children, label, narrow = false }: { head: string[]; children: ReactNode; label: string; narrow?: boolean }) {
  return (
    <div className="mt-5 overflow-x-auto rounded-[18px] border border-slate-200">
      <table className={`w-full text-left text-sm ${narrow ? "" : "min-w-[640px]"}`} aria-label={label}>
        <thead className="bg-slate-50 text-xs text-slate-600">
          <tr>{head.map((title) => <th key={title} scope="col" className="px-4 py-3 font-bold">{title}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-slate-100 text-slate-700">{children}</tbody>
      </table>
    </div>
  );
}

export function Choice<T extends string | number>({ label, value, options, onChange }: {
  label: string; value: T; options: { value: T; label: string }[]; onChange: (value: T) => void;
}) {
  return (
    <label className="flex min-w-0 max-w-full items-center gap-2 text-sm font-semibold text-slate-700">
      {label}
      <select
        className="min-h-11 min-w-0 rounded-xl border border-slate-200 bg-white px-3 font-normal"
        value={value}
        onChange={(event) => onChange(options.find((option) => String(option.value) === event.target.value)!.value)}
      >
        {options.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
      </select>
    </label>
  );
}

export const PERIODS = [7, 30, 90].map((days) => ({ value: days, label: `Last ${days} days` }));
