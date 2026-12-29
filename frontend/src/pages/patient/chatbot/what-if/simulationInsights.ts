import { formatPercent } from "../../risk-display";
import type { ChatbotWhatIf } from "../chatbotApi";
import { isDanger } from "./WarningBanner";
import { MOVES_IN_STEPS, TOO_SMALL, isTehranCard } from "./whatIfText";

/** What each change is called inside a sentence. */
const CHANGE_NAMES: Record<string, string> = {
  smoking: "quitting smoking",
  weight: "changing your weight",
  blood_pressure: "changing your bottom blood pressure number",
  cholesterol: "changing your cholesterol",
  glucose: "changing your blood sugar",
};

/** Said of a change the score ignores, whichever way it goes. */
const CAN_MATTER = "can still matter for your health";

type Change = ChatbotWhatIf["changes"][number];

const list = (names: string[], word = "and") => (names.length > 1 ? `${names.slice(0, -1).join(", ")} ${word} ${names[names.length - 1]}` : names[0]);
const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
const verb = (changes: Change[], word: "lower" | "raise") => (changes.length === 1 ? `${word}s` : `each ${word}`);

/**
 * The one thing worth saying about a result besides its two figures, or null when they say it all. Only from what the
 * score returned: never worked out from text, never by adding up the single effects, and `rank` is not used because the
 * server breaks ties in it. Warnings and small-crossing notes are shown on their own, not here.
 */
export function resultInsight(card: ChatbotWhatIf): string | null {
  const { changes, estimates } = card;
  const tehran = isTehranCard(card);
  const noMove = tehran ? TOO_SMALL : MOVES_IN_STEPS;
  // The Tehran model reads the top blood pressure number, the score card the bottom one.
  const nameOf = (change: Change) => (tehran && change.lever === "blood_pressure" ? "changing your blood pressure" : CHANGE_NAMES[change.lever] ?? change.label.toLowerCase());
  const named = (some: Change[]) => list(some.map(nameOf));
  // An unsafe scenario is not explained as progress; its warning is the message.
  if (!changes.length || card.best_achievable_only || isDanger(card.warnings)) return null;
  if (changes.length === 1) return card.change_direction === 0 ? (card.unchanged?.[0] ?? noMove) : null;

  const lower = changes.filter((change) => change.effect === -1);
  const higher = changes.filter((change) => change.effect === 1);
  const still = changes.filter((change) => change.effect === 0);
  // A chat stored before the effects were kept has the reasons as sentences only.
  if (lower.length + higher.length + still.length < changes.length) return card.moved?.length ? card.moved.join(" ") : card.change_direction === 0 ? (card.unchanged?.[0] ?? null) : null;

  if (!lower.length && !higher.length) return `Your estimate stays the same with these changes. ${noMove}`;
  if (lower.length && higher.length) {
    const cancel = (estimates ? estimates.baseline === estimates.scenario : card.change_direction === 0) ? " Together they cancel out on this score." : "";
    return `${sentence(named(lower))} ${verb(lower, "lower")} your estimate, but ${named(higher)} ${verb(higher, "raise")} it.${cancel}`;
  }
  if (higher.length) return still.length ? `${sentence(named(higher))} ${verb(higher, "raise")} your estimate.` : "Each of these changes raises your estimate.";

  // The chat's own cards have no estimate per change, so no figure is given for one.
  if (!estimates) {
    return lower.length === 1
      ? `${sentence(named(lower))} accounts for the reduction in this estimate. ${sentence(named(still))} ${still.length === 1 ? "doesn't" : "don't"} move it, but ${CAN_MATTER}.`
      : `${sentence(named(lower))} each lower your estimate.`;
  }
  const alone = (change: Change) => estimates.alone[change.lever];
  const combined = formatPercent(estimates.scenario);
  if (lower.length === 1) {
    // Equal as shown but not exactly: said as "about". Different figures would mean the parts don't fit together: say nothing.
    if (formatPercent(alone(lower[0])) !== combined) return null;
    const same = alone(lower[0]) === estimates.scenario ? "gives the same estimate" : "gives about the same estimate";
    return `${sentence(named(lower))} alone ${same} of ${combined}. ${sentence(named(still))} as well keeps it there, but ${CAN_MATTER}.`;
  }
  // Compared as shown: a difference nobody can see is not a winner.
  const best = formatPercent(Math.min(...lower.map(alone)));
  const biggest = lower.filter((change) => formatPercent(alone(change)) === best);
  if (biggest.length === 1) return `${sentence(named(biggest))} makes the biggest difference. On its own, it brings your estimate to ${best}.`;
  if (biggest.length < lower.length) return `${sentence(named(biggest))} make the biggest difference. Each one alone brings your estimate to ${best}.`;
  return lower.length === 2 && !still.length
    ? `${sentence(list(lower.map((change) => `${nameOf(change)} alone`), "or"))} gives the same estimate of ${best}.`
    : `${sentence(named(lower))} each bring your estimate to ${best} on their own.`;
}

/**
 * Whether the assistant may be asked how to reach a scenario; the same rule for every button that offers it. Not when it is
 * unsafe, raises the estimate or holds a change for the worse, even one the score ignores. A healthy change that leaves the
 * estimate where it was still counts.
 */
export function worthReaching(card: ChatbotWhatIf) {
  return !isDanger(card.warnings) && card.change_direction <= 0 && !card.changes.some((change) => change.worse);
}
