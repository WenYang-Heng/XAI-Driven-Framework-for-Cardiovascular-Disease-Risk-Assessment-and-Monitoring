import { formatPercent } from "../../risk-display";
import type { ChatbotWhatIf, WhatIfLevers } from "../chatbotApi";
import { sameLevers } from "./fineTune";
import { isDanger } from "./WarningBanner";

export type ScenarioName = "a" | "b";

/** The changes in the simulator, tied to the check-in they start from. `b` is null while there is one scenario. */
export type SimulatorDraft = { assessmentId: string; a: WhatIfLevers; b: WhatIfLevers | null; active: ScenarioName };

type ChatResult = { id: string; whatIf?: ChatbotWhatIf | null };

/** Compare from a result in the chat: with the result before it when that was something else, or with a new scenario. */
export function scenariosFrom(messages: ChatResult[], messageId: string, levers: WhatIfLevers): SimulatorDraft {
  const index = messages.findIndex((message) => message.id === messageId);
  const assessmentId = messages[index].whatIf!.assessment_id;
  const earlier = messages
    .slice(0, index)
    .reverse()
    .find(({ whatIf }) => whatIf && whatIf.assessment_id === assessmentId && !whatIf.best_achievable_only && Object.keys(whatIf.levers).length > 0 && !sameLevers(whatIf.levers, levers))?.whatIf;
  return earlier ? { assessmentId, a: earlier.levers, b: levers, active: "b" } : { assessmentId, a: levers, b: {}, active: "b" };
}

/** How two scored scenarios compare, or null until both are. It never says which one to choose. */
export function compareScenarios(a: ChatbotWhatIf | null, b: ChatbotWhatIf | null): string | null {
  if (!a || !b) return null;
  const unsafe = [a, b].map((card) => isDanger(card.warnings));
  if (unsafe[0] && unsafe[1]) return "Both scenarios are outside a safe range, so they aren't something to work towards.";
  if (unsafe[0] || unsafe[1]) return `Scenario ${unsafe[0] ? "A" : "B"} is outside a safe range, so it isn't something to work towards.`;

  const worse = [a, b].flatMap((card, index) => (card.changes.some((change) => change.worse) ? [`Scenario ${index ? "B" : "A"} includes a less healthy change.`] : []));
  const [first, second] = [a, b].map((card) => card.estimates?.scenario ?? card.scenario_percentage);
  const text = formatPercent(first) === formatPercent(second)
    ? `Both scenarios give ${first === second ? `the same estimate of ${formatPercent(first)}` : `about the same estimate, ${formatPercent(first)}`}. They can still differ in what they do for your health.`
    : `Scenario ${first < second ? "A" : "B"} has the lower estimate: ${formatPercent(Math.min(first, second))} against ${formatPercent(Math.max(first, second))}. Choose what you can keep up, not only the lowest number.`;
  return [text, ...worse].join(" ");
}
