import { useId, useState } from "react";
import { ChevronDown } from "lucide-react";
import { describeChange, formatPercent } from "../../risk-display";
import type { ChatbotWhatIf } from "../chatbotApi";
import { warningName } from "./WarningBanner";
import { changeTitle } from "./whatIfText";

export type BrokenDown = {
  /** "Scenario A" while two are compared. */
  name?: string;
  /** Null: nothing changed in it yet. */
  card: ChatbotWhatIf | null;
  /** What explains the result, when it is not said elsewhere. */
  insight?: string | null;
  /** The card belongs to the changes before: its space is kept, nothing of it is shown. */
  outdated?: boolean;
};

/** What was changed in each scenario and what each change does by itself. Closed until asked for: the bars above say the result. */
export function ScenarioBreakdown({ scenarios, inCard = false }: { scenarios: BrokenDown[]; inCard?: boolean }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <div className={inCard ? "mt-2.5 border-y border-slate-200" : "rounded-xl border border-slate-200 bg-white"}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => setOpen((current) => !current)}
        className="flex min-h-11 w-full items-center justify-between gap-2 rounded-xl px-3 text-left text-cyan-800 hover:bg-slate-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
      >
        <span className="text-xs font-semibold">See what changed &amp; per-factor impact</span>
        <ChevronDown aria-hidden="true" className={`h-4 w-4 shrink-0 motion-safe:transition ${open ? "rotate-180" : ""}`} />
      </button>
      {open ? (
        <div id={id} className="grid gap-3 border-t border-slate-100 px-3 pb-3 pt-2">
          {scenarios.map((scenario) => (
            <ScenarioChanges key={scenario.name ?? "only"} {...scenario} />
          ))}
        </div>
      ) : null}
    </div>
  );
}

/**
 * The changes of one scenario, each with the estimate it would give by itself. All from one scoring answer; the single
 * effects are never added up, and the estimate now and the combined one are not repeated here.
 */
export function ScenarioChanges({ name, card, insight, outdated = false }: BrokenDown) {
  const { estimates, changes } = card ?? {};
  return (
    <section data-breakdown aria-label={name} className={`grid gap-1 ${outdated ? "invisible" : ""}`}>
      {name ? <h3 className="text-xs font-bold leading-5 text-slate-900">{name}</h3> : null}
      {card && changes?.length ? (
        <>
          <table className="w-full border-collapse text-left">
            <caption className="sr-only">What each change does by itself{name ? ` in ${name}` : ""}</caption>
            <thead className="sr-only">
              <tr>
                <th scope="col">Change and difference from now</th>
                <th scope="col">Estimate with only this change</th>
              </tr>
            </thead>
            <tbody>
              {changes.map((change) => {
                const alone = changes.length === 1 ? null : estimates?.alone[change.lever];
                return (
                  <tr key={change.lever} data-row className="border-t border-slate-100">
                    <th scope="row" className="py-1.5 pr-2 font-normal">
                      <span className="block text-xs font-semibold leading-5 text-slate-800">{changeTitle(change)}</span>
                      <span className="block text-xs leading-4 text-slate-600">
                        {typeof alone === "number" ? describeChange(estimates!.baseline, alone).text : changes.length === 1 ? card.change_text : change.change_text}
                      </span>
                    </th>
                    <td className="w-12 py-1.5 text-right text-sm font-bold tabular-nums text-slate-900">
                      {typeof alone === "number" ? formatPercent(alone) : changes.length === 1 ? card.scenario_label : ""}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {changes.length > 1 ? <p className="text-[11px] leading-4 text-slate-500">Each line is that change by itself. The lines don&apos;t add up to the estimate with all of them.</p> : null}
          {warningName(card) ? <p className="text-xs font-semibold leading-5 text-rose-800">{warningName(card)}</p> : null}
          {insight ? <p className="text-xs leading-5 text-slate-700">{insight}</p> : null}
        </>
      ) : (
        <p className="text-xs leading-5 text-slate-600">Nothing changed yet</p>
      )}
    </section>
  );
}
