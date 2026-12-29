import type { ComponentProps, ReactNode } from "react";
import { Button } from "../../../components/ui/Button";
import { Card } from "../../../components/ui/Card";
import { Notice } from "../../../components/ui/Notice";
import { DataTable } from "../../../components/workspace";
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

/** The page's main counts in one panel. */
export function Stats({ items }: { items: { label: string; value: ReactNode; detail?: ReactNode }[] }) {
  return (
    <Card className="overflow-hidden">
      <dl className="grid gap-px bg-slate-200 sm:grid-cols-2 xl:grid-cols-4">
        {items.map((item) => (
          <div key={item.label} className="bg-white p-5">
            <dt className="text-sm text-slate-600">{item.label}</dt>
            <dd className="mt-1 text-2xl font-bold tracking-tight text-slate-950">{item.value}</dd>
            {item.detail ? <dd className="mt-1 text-sm text-slate-600">{item.detail}</dd> : null}
          </div>
        ))}
      </dl>
    </Card>
  );
}

/** A share as a thin bar beside its figure. Every bar is the same width at 100%, so lengths compare between rows. Left out on a phone
    and on paper, where the table needs the room. */
export function ShareBar({ value, children }: { value: number; children: ReactNode }) {
  return (
    <div className="flex items-center gap-3 print:flex-wrap print:gap-1">
      <div className="hidden h-2 w-28 shrink-0 overflow-hidden rounded-full bg-slate-100 sm:block print:hidden" aria-hidden="true">
        <div className="h-2 rounded-full" style={{ width: `${value * 100}%`, background: CHART.here }} />
      </div>
      {children}
    </div>
  );
}

/** Table inside a card, under its heading. */
export function Table(props: Omit<ComponentProps<typeof DataTable>, "className">) {
  return <DataTable {...props} className="mt-5" />;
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
