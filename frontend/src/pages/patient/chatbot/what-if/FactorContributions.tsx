import { describeChange, formatPercent } from "../../risk-display";
import type { ChatbotWhatIf } from "../chatbotApi";
import { isDanger } from "./WarningBanner";
import { changeTitle } from "./whatIfText";

/**
 * Two or more changes: the estimate now, with each change by itself, and with all of them. All from one scoring answer; the
 * single effects are never added up. Not for the chat's own cards, which have no estimate per change.
 */
export function FactorContributions({ card, scenario }: { card: ChatbotWhatIf; scenario?: string }) {
  const { estimates, changes } = card;
  if (!estimates || changes.length < 2) return null;
  const neutral = isDanger(card.warnings);
  const rows = [
    { name: "Now", percentage: estimates.baseline, change: null },
    ...changes.map((change) => ({ name: `${changeTitle(change)} only`, percentage: estimates.alone[change.lever], change: describeChange(estimates.baseline, estimates.alone[change.lever]) })),
    { name: changes.length === 2 ? "Both changes" : `All ${changes.length} changes`, percentage: estimates.scenario, change: { text: card.change_text, direction: card.change_direction } },
  ];

  return (
    <table className="w-full border-collapse text-left">
      <caption className="pb-1 text-left text-sm font-bold text-slate-900">What each change does{scenario ? ` in Scenario ${scenario}` : ""}</caption>
      <thead className="sr-only">
        <tr>
          <th scope="col">Scenario and difference from now</th>
          <th scope="col">Bar</th>
          <th scope="col">Estimate</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(({ name, percentage, change }, index) => {
          const tone = !change ? "bg-slate-400" : neutral || change.direction === 0 ? "bg-slate-500" : change.direction < 0 ? "bg-emerald-600" : "bg-rose-600";
          return (
            <tr key={name} data-row className={`border-t border-slate-100 ${index === rows.length - 1 ? "bg-slate-50" : ""}`}>
              <th scope="row" className="py-2 pr-2 align-middle font-normal">
                <span className="block text-xs font-semibold leading-5 text-slate-800">{name}</span>
                {change ? <span className="block text-xs leading-4 text-slate-600">{change.text}</span> : null}
              </th>
              <td className="w-[26%] py-2 align-middle">
                <span aria-hidden="true" className="block h-2 overflow-hidden rounded-full bg-slate-100"><span data-contribution className={`block h-full rounded-full ${tone}`} style={{ width: `${percentage}%` }} /></span>
              </td>
              <td className="w-12 py-2 pl-2 text-right align-middle text-sm font-bold tabular-nums text-slate-900">{formatPercent(percentage)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
