import { Columns3, X } from "lucide-react";
import { RiskPill } from "../../risk-display";
import type { ChatbotWhatIf } from "../chatbotApi";

export type PinnedResult = { id: string; whatIf: ChatbotWhatIf };

/** Floating pill above the composer once two or more results are pinned. */
export function CompareDock({ count, onOpen }: { count: number; onOpen: () => void }) {
  return (
    <button
      type="button"
      onClick={onOpen}
      className="mb-2 inline-flex min-h-[44px] items-center gap-2 rounded-full bg-slate-900 px-4 text-xs font-semibold text-white shadow-lg hover:bg-slate-800"
    >
      <Columns3 aria-hidden="true" className="h-4 w-4" />
      <span className="text-xs font-semibold">Compare ({count})</span>
    </button>
  );
}

/**
 * Pinned results side by side: Now, then each pinned scenario (A, B, C). Text-only columns so four fit at
 * 375 px without sideways scrolling. Numbers are the server's.
 */
export function ComparePanel({ pinned, onClose, onUnpin }: { pinned: PinnedResult[]; onClose: () => void; onUnpin: (id: string) => void }) {
  const now = pinned[0]?.whatIf;
  if (!now) return null;
  const mixed = new Set(pinned.map((item) => item.whatIf.assessment_id)).size > 1;
  const columns = [
    { id: "now", title: "Now", label: now.baseline_label, band: now.baseline_band, change: null as string | null, changes: ["Your current values"] },
    ...pinned.map((item, index) => ({
      id: item.id,
      title: `Scenario ${String.fromCharCode(65 + index)}`,
      label: item.whatIf.scenario_label,
      band: item.whatIf.scenario_band,
      change: item.whatIf.change_text,
      changes: item.whatIf.best_achievable_only
        ? ["Every changeable factor"]
        : item.whatIf.changes.map((change) => `${change.label}: ${change.to_value}`),
    })),
  ];

  return (
    <section
      role="dialog"
      aria-label="Compare pinned results"
      className="absolute inset-x-3 bottom-3 z-10 grid max-h-[75%] gap-3 overflow-y-auto overscroll-contain rounded-2xl border border-slate-200 bg-white p-4 shadow-xl"
    >
      <header className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-bold text-slate-900">Compare results</h3>
        <button type="button" aria-label="Close compare" onClick={onClose} className="grid h-[44px] w-[44px] place-items-center rounded-full text-slate-500 hover:bg-slate-100">
          <X aria-hidden="true" className="h-4 w-4" />
        </button>
      </header>
      <div className="grid gap-px overflow-hidden rounded-xl bg-slate-100" style={{ gridTemplateColumns: `repeat(${columns.length}, minmax(0, 1fr))` }}>
        {columns.map((column) => (
          <div key={column.id} className="grid min-w-0 content-start gap-1.5 bg-white p-2">
            <p className="truncate text-[11px] font-semibold uppercase tracking-wide text-slate-500">{column.title}</p>
            <p className="text-xl font-bold tabular-nums text-slate-950">{column.label}</p>
            <RiskPill level={column.band} compact />
            {column.change ? <p className="text-[11px] font-semibold leading-4 tabular-nums text-slate-600">{column.change}</p> : null}
            <ul className="grid gap-0.5 text-[11px] leading-4 text-slate-600">
              {column.changes.map((change) => (
                <li key={change} className="break-words">{change}</li>
              ))}
            </ul>
            {column.id !== "now" ? (
              <button type="button" onClick={() => onUnpin(column.id)} className="mt-1 min-h-[44px] text-left text-cyan-700 hover:underline">
                <span className="text-xs font-semibold">Unpin</span>
              </button>
            ) : null}
          </div>
        ))}
      </div>
      {mixed ? <p className="text-xs text-amber-800">Some results were scored on different assessments, so "Now" may differ.</p> : null}
      <p className="text-[11px] leading-4 text-slate-500">10-year chance of a heart attack or stroke, estimated by an 8-rule points score. Not a diagnosis.</p>
    </section>
  );
}
