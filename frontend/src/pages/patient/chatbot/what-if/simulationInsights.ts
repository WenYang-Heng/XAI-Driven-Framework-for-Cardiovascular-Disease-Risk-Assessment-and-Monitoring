import { formatPercent } from "../../risk-display";
import type { ChatbotWhatIf } from "../chatbotApi";
import { isDanger } from "./WarningBanner";
import { MOVES_IN_STEPS } from "./whatIfText";

// Same names as server-api chatbot_what_if_view.MOVED_NAMES.
const CHANGE_NAMES: Record<string, string> = {
  smoking: "quitting smoking",
  weight: "the change in weight",
  blood_pressure: "the change in your bottom blood pressure number",
  cholesterol: "the change in cholesterol",
  glucose: "the change in blood sugar",
};

type Change = ChatbotWhatIf["changes"][number];

const list = (names: string[]) => (names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0]);
const named = (changes: Change[]) => list(changes.map((change) => CHANGE_NAMES[change.lever] ?? change.label.toLowerCase()));
const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
const verb = (changes: Change[], word: "lower" | "raise") => (changes.length === 1 ? `${word}s` : `each ${word}`);

/**
 * The one thing worth saying about a result besides its two figures, or null when they say it all. Only from what the
 * score returned: never worked out from text, never by adding up the single effects, and `rank` is not used because the
 * server breaks ties in it. Warnings and small-crossing notes are shown on their own, not here.
 */
export function resultInsight(card: ChatbotWhatIf): string | null {
  const { changes, estimates } = card;
  // An unsafe scenario is not explained as progress; its warning is the message.
  if (!changes.length || card.best_achievable_only || isDanger(card.warnings)) return null;
  if (changes.length === 1) return card.change_direction === 0 ? (card.unchanged?.[0] ?? MOVES_IN_STEPS) : null;
  // The chat's own cards carry the reasons as sentences and no single estimates.
  if (!estimates) return card.moved?.length ? card.moved.join(" ") : card.change_direction === 0 ? (card.unchanged?.[0] ?? null) : null;

  const lower = changes.filter((change) => change.effect === -1);
  const higher = changes.filter((change) => change.effect === 1);
  const still = changes.filter((change) => change.effect === 0);
  if (lower.length + higher.length + still.length < changes.length) return null;

  if (!lower.length && !higher.length) return `None of these changes moves the estimate. ${MOVES_IN_STEPS}`;
  if (lower.length && higher.length) {
    const cancel = estimates.baseline === estimates.scenario ? " Together they cancel out on this score." : "";
    return `${sentence(named(lower))} ${verb(lower, "lower")} your estimate, but ${named(higher)} ${verb(higher, "raise")} it.${cancel}`;
  }
  if (higher.length) return still.length ? `${sentence(named(higher))} ${verb(higher, "raise")} your estimate.` : "Each of these changes raises your estimate.";

  const alone = (change: Change) => estimates.alone[change.lever];
  if (lower.length === 1) {
    if (alone(lower[0]) !== estimates.scenario) return null;
    return `${sentence(named(lower))} alone also gives ${formatPercent(estimates.scenario)}. Adding ${named(still)} leaves the estimate there.`;
  }
  // Compared as shown: a difference nobody can see is not a winner.
  const best = formatPercent(Math.min(...lower.map(alone)));
  const biggest = lower.filter((change) => formatPercent(alone(change)) === best);
  if (biggest.length === lower.length) return `${sentence(named(lower))} each give ${best} on their own.`;
  return biggest.length === 1
    ? `On its own, ${named(biggest)} makes the biggest difference: ${best}.`
    : `On their own, ${named(biggest)} make the biggest difference: ${best} each.`;
}
