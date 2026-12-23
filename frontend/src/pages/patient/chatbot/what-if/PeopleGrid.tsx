import { useId, useState } from "react";
import { ChevronDown } from "lucide-react";
import type { RiskBand } from "../../risk-display";

type PeopleGridProps = {
  /** Whole percentages as shown on the card (the server's figures). */
  nowPercentage: number;
  newPercentage: number;
  band: RiskBand;
  /** An unsafe scenario never shows "risk reduced" dots. */
  unsafe: boolean;
};

type Kind = "event" | "added" | "reduced" | "none";

const BAND_DOT: Record<RiskBand, string> = {
  low: "bg-emerald-600",
  moderate: "bg-amber-500",
  high: "bg-rose-600",
};

/**
 * IPDAS-style icon array: 100 people like you, collapsed by default. Shape as well as colour tells the groups
 * apart (filled dot, outlined ring, square, small grey dot), and the legend carries the counts.
 */
export function PeopleGrid({ nowPercentage, newPercentage, band, unsafe }: PeopleGridProps) {
  const [open, setOpen] = useState(false);
  const gridId = useId();
  const now = clampCount(nowPercentage);
  const next = clampCount(newPercentage);
  const added = Math.max(0, next - now);
  const event = next - added;
  const reduced = unsafe ? 0 : Math.max(0, now - next);
  const none = 100 - event - added - reduced;
  const kinds: Kind[] = [
    ...Array<Kind>(event).fill("event"),
    ...Array<Kind>(added).fill("added"),
    ...Array<Kind>(reduced).fill("reduced"),
    ...Array<Kind>(none).fill("none"),
  ];

  const label = [
    `Out of 100 people like you: ${next} may have a heart attack or stroke in the next 10 years`,
    added ? `, ${added} more than before` : "",
    reduced ? `, ${reduced} fewer than before` : "",
    `, and ${none} would not`,
  ].join("");

  return (
    <div className="border-t border-slate-100">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={gridId}
        onClick={() => setOpen((value) => !value)}
        className="flex min-h-[44px] w-full items-center justify-between px-4 text-left text-slate-700 hover:bg-slate-50"
      >
        <span className="text-xs font-semibold">{open ? "Hide 100-people grid" : "View 100-people grid"}</span>
        <ChevronDown aria-hidden="true" className={`h-4 w-4 text-slate-400 motion-safe:transition ${open ? "rotate-180" : ""}`} />
      </button>
      {open ? (
        <div id={gridId} className="grid justify-items-center gap-3 px-4 pb-4">
          <div role="img" aria-label={label} className="grid grid-cols-10 gap-1.5" data-people-grid>
            {kinds.map((kind, index) => (
              <Dot key={index} kind={kind} band={band} />
            ))}
          </div>
          <ul className="grid w-full gap-1 text-[11px] leading-4 text-slate-600" aria-hidden="true">
            <LegendItem kind="event" band={band} count={event} text={added ? "may have a heart attack or stroke (as now)" : "may have a heart attack or stroke"} />
            {added ? <LegendItem kind="added" band={band} count={added} text="more than now, with this change" /> : null}
            {reduced ? <LegendItem kind="reduced" band={band} count={reduced} text="fewer than now: avoided with this change" /> : null}
            <LegendItem kind="none" band={band} count={none} text="would not" />
          </ul>
        </div>
      ) : null}
    </div>
  );
}

function clampCount(value: number) {
  return Math.min(100, Math.max(0, Math.round(value)));
}

function Dot({ kind, band }: { kind: Kind; band: RiskBand }) {
  const base = "h-4 w-4 motion-safe:transition-colors motion-safe:duration-300";
  if (kind === "event") return <span data-kind="event" className={`${base} rounded-full ${BAND_DOT[band]}`} />;
  if (kind === "added") return <span data-kind="added" className={`${base} rounded-[3px] bg-rose-600`} />;
  if (kind === "reduced") return <span data-kind="reduced" className={`${base} rounded-full border-2 border-emerald-600 bg-white`} />;
  return <span data-kind="none" className={`${base} grid place-items-center`}><span className="h-2.5 w-2.5 rounded-full bg-slate-200" /></span>;
}

function LegendItem({ kind, band, count, text }: { kind: Kind; band: RiskBand; count: number; text: string }) {
  return (
    <li className="flex items-center gap-2">
      <span className="grid h-4 w-4 shrink-0 place-items-center">
        <Dot kind={kind} band={band} />
      </span>
      <span>
        <span className="font-semibold tabular-nums text-slate-800">{count}</span> {text}
      </span>
    </li>
  );
}
