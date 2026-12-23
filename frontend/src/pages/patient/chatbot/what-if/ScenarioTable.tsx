import type { ChatbotWhatIf } from "../chatbotApi";
import { compareScenarios } from "./scenarios";
import { scenarioTitle } from "./whatIfText";

/** Scenario A and B next to the estimate now. `null`: not scored yet, or nothing changed in it. */
export function ScenarioTable({ a, b }: { a: ChatbotWhatIf | null; b: ChatbotWhatIf | null }) {
  const now = a ?? b;
  if (!now) return null;
  const summary = compareScenarios(a, b);
  const rows = [
    { name: "Now", title: null, change: null, warning: null, label: now.baseline_label },
    ...[a, b].map((card, index) => ({
      name: `Scenario ${index ? "B" : "A"}`,
      title: card ? scenarioTitle(card) : "Nothing changed yet",
      change: card?.change_text ?? null,
      warning: card?.warnings.find((warning) => warning.severity === "danger")?.title ?? card?.warnings[0]?.title ?? null,
      label: card?.scenario_label ?? "–",
    })),
  ];
  return (
    <div className="grid gap-2">
      {/* First, so it is in view on a phone too. */}
      {summary ? <p data-scenario-summary className="text-sm leading-5 text-slate-800">{summary}</p> : null}
      <table className="w-full border-collapse text-left">
        <caption className="pb-1 text-left text-sm font-bold text-slate-900">Scenario A and B</caption>
        <thead className="sr-only">
          <tr>
            <th scope="col">Scenario, its changes and the difference from now</th>
            <th scope="col">Estimate</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ name, title, change, warning, label }) => (
            <tr key={name} data-scenario-row className="border-t border-slate-100">
              <th scope="row" className="py-2 pr-2 align-middle font-normal">
                <span className="block text-xs font-semibold leading-5 text-slate-800">{name}</span>
                {title ? <span className="block text-xs leading-5 text-slate-700">{title}</span> : null}
                {change ? <span className="block text-xs leading-4 text-slate-600">{change}</span> : null}
                {warning ? <span className="block text-xs font-semibold leading-5 text-rose-800">{warning}</span> : null}
              </th>
              <td className="w-14 py-2 pl-2 text-right align-middle text-base font-bold tabular-nums text-slate-900">{label}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
