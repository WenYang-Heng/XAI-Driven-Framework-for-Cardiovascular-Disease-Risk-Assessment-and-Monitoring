import type { ChatbotWhatIf } from "../chatbotApi";
import { chanceOf, doctorNote, isTehranCard } from "./whatIfText";
import { isDanger } from "./WarningBanner";

const literal = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** A result made in the simulator, in words: kept in the conversation so follow-up questions have it. The card shows the same. */
export function triedText(whatIf: ChatbotWhatIf) {
  const changes = whatIf.changes.map((change) => `${change.label.toLowerCase()}: ${change.to_value}`).join("; ");
  return `Here is the what-if you tried (${changes}). Your estimate is ${whatIf.baseline_label} now and ${whatIf.scenario_label} with ${whatIf.changes.length === 1 ? "this change" : "these changes"}.`;
}

/**
 * The part of a reply its card does not show. The server's text states the result, the reasons and the cautions, then the
 * advice (chatbot_fallback_service.what_if_reply); next to the card the first three would be said twice. Only sentences
 * that match the card's own values are left out, so a reply that says anything else is shown in full. Nothing is read from
 * the text, and the stored message stays as it was.
 */
export function adviceText(reply: string, card: ChatbotWhatIf): string {
  if (reply === triedText(card)) return "";
  const start = card.best_achievable_only ? "If every changeable factor on your score were below its cut-off" : "With these changes";
  const result = new RegExp(
    `${start}, your estimated 10-year chance of ${chanceOf(card)} would be about ${literal(card.scenario_label)}, ` +
      `compared with ${literal(card.baseline_label)} (?:now|from your check-in on [^().]+) \\(${literal(card.change_text.toLowerCase())}\\)\\.`,
  );
  if (!result.test(reply)) return reply;

  let text = reply.replace(result, "").replace("**What moves your score**", "").replace(isTehranCard(card) ? "This is a model estimate, not a diagnosis." : "This is an estimate from a points-based score, not a diagnosis.", "");
  for (const line of [...(card.moved ?? []), ...(card.unchanged ?? [])]) text = text.replace(`- ${line}`, "").replace(line, "");
  if (isDanger(card.warnings)) text = text.replace("Some numbers in this scenario are outside a safe range, so it is not a target to aim for.", "");
  if (doctorNote(card)) {
    text = text.replace("Reaching this includes targets you would work on with your doctor.", "").replace("A bottom blood pressure number of 100 or more is lowered with your doctor.", "");
  }
  return text.replace(/[ \t]{2,}/g, " ").replace(/^[ \t]+|[ \t]+$/gm, "").replace(/\n{3,}/g, "\n\n").trim();
}
