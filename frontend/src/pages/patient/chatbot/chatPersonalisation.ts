import type { ChatbotPageContext } from "./ChatbotContext";

/** Where an action chip under a reply takes the user. Handled by the dashboard (PatientDashboard.tsx). */
export type ChatAction = "book_appointment" | "new_reminder" | "open_action_plan" | "open_risk_explorer";

export type ChatActionChip = { id: ChatAction; label: string };

const asNumber = (value: unknown) => (typeof value === "number" && Number.isFinite(value) ? value : null);
const asString = (value: unknown) => (typeof value === "string" && value.trim() ? value.trim() : null);
const asList = (value: unknown) => (Array.isArray(value) ? value.map(String).filter(Boolean) : []);

/** "Diagnosed high blood pressure" → "diagnosed high blood pressure" (keeps acronyms such as BP). */
const lowerFirst = (text: string) => (/^[A-Z]{2}/.test(text) ? text : text.charAt(0).toLowerCase() + text.slice(1));

/**
 * Starter questions that use what the current page knows: the risk %, the strongest factor the user can
 * change, and the assigned doctor. Each one is only added when its value is loaded, so a page without data
 * falls back to the general questions in guidedQuestions.ts.
 */
export function personalisedStarters(context: ChatbotPageContext): string[] {
  const questions: string[] = [];
  // Only the newest check-in: "my 57% risk score" is not the patient's when an older one is open.
  const score = context.assessment_status === "past" ? null : asNumber(context.risk_score);
  const topFactors = asList(context.top_factors);
  const changeable = asList(context.modifiable_factors);
  const doctor = asString(context.assigned_doctor);
  const category = String(context.risk_category ?? context.latest_risk_category ?? "").toLowerCase();
  const page = String(context.page ?? "");

  if (score !== null && (page === "assessment_result" || page === "unknown")) {
    questions.push(`What does my ${Math.round(score)}% risk score mean?`);
  }

  const driver = changeable[0];
  if (driver) {
    const rank = topFactors.indexOf(driver) + 1;
    questions.push(
      rank > 0
        ? `How can I manage ${lowerFirst(driver)}, my #${rank} risk driver?`
        : `How can I manage ${lowerFirst(driver)}?`,
    );
  }

  if (doctor && (page === "action_plan" || category.includes("high"))) {
    questions.push(`What safe light activities should I ask ${doctor} about?`);
  }
  if (doctor && String(context.active_page ?? "") === "appointments") {
    questions.push(`What should I ask ${doctor} at my next visit?`);
  }

  return questions;
}

/**
 * Optional buttons under the latest reply, chosen from what the reply talks about. The server reply has no
 * structured actions, so this reads the text; at most two chips, and never one for the page already open.
 */
export function replyActions(reply: string, context: ChatbotPageContext): ChatActionChip[] {
  const text = reply.toLowerCase();
  const doctor = asString(context.assigned_doctor);
  const page = String(context.page ?? "");
  const activePage = String(context.active_page ?? "");
  const chips: ChatActionChip[] = [];

  if (
    activePage !== "appointments" &&
    /\b(appointment|check-?up|see (a|your) doctor|healthcare (professional|provider)|clinic|doctor)\b/.test(text)
  ) {
    chips.push({ id: "book_appointment", label: doctor ? `Book a session with ${doctor}` : "Book a session" });
  }
  if (page !== "reminders" && /\bremind(er|ers)?\b/.test(text)) {
    chips.push({ id: "new_reminder", label: "Set a reminder" });
  }
  if (page !== "action_plan" && /\baction plan\b/.test(text)) {
    chips.push({ id: "open_action_plan", label: "View Action Plan" });
  }
  return chips.slice(0, 2);
}

/** Short labels for known questions; the chip shows the label and still sends the full question. */
const CHIP_LABELS: Record<string, string> = {
  "what does my risk score mean?": "Explain my risk",
  "how can i monitor blood pressure?": "Blood pressure tips",
  "how do i track my blood pressure?": "Blood pressure tips",
  "what should i focus on first?": "Top priority first",
  "what does it mean if some inputs are missing?": "Missing inputs?",
  "how can i lower my risk safely?": "Lower my risk safely",
  "what changes would help most?": "Most helpful changes",
  "how can i keep my risk low?": "Keep my risk low",
  "what missing values should i add?": "Values to add",
  "how can i improve my cholesterol?": "Cholesterol tips",
  "what fibre-rich foods can i try?": "Fibre-rich foods",
  "how can i increase activity safely?": "Safe activity ideas",
  "what is a realistic walking goal?": "Walking goal",
  "how do i set a reminder for this?": "Set a reminder",
  "what reminders are due soon?": "Reminders due soon",
  "which action should i start with?": "Where to start",
  "give me examples for this action": "Action examples",
  "how can i make this easier?": "Make it easier",
  "how do reminders work?": "How reminders work",
  "can i change or cancel a reminder?": "Change a reminder",
  "why did my projected risk change?": "Why it changed",
  "which change should i start with?": "Best first change",
  "is this scenario realistic for me?": "Is this realistic?",
  "what if i don't know my blood pressure?": "Unknown blood pressure",
  "how should i choose my activity level?": "Pick activity level",
  "can i leave some values unknown?": "Skip unknown values",
  "summarize my latest result": "Summarise my result",
  "what should i do today?": "What to do today",
  "what does my risk category mean?": "Explain my category",
  "how do i use this app?": "How to use the app",
  "what is a cvd risk score?": "What is CVD risk?",
  "what can this chatbot help with?": "What can you do?",
};

/** A crisp 2–4 word chip label for a suggested question (personalised ones keep their numbers). */
export function chipLabel(question: string): string {
  const score = /^What does my (\d+(?:\.\d+)?)% risk score mean\?$/i.exec(question);
  if (score) return `Explain my ${score[1]}% risk`;
  const driver = /^How can I manage (.+?)(?:, my #(\d+) risk driver)?\?$/i.exec(question);
  if (driver) {
    // "smoking 10 or more cigarettes a day" → "smoking"; "weight / BMI" stays.
    const topic = driver[1].split(/\s+\d/)[0].split(/\s+/).slice(0, 3).join(" ");
    return driver[2] ? `#${driver[2]} driver: ${topic}` : `Manage ${topic}`;
  }
  if (/^What safe light activities should I ask .+ about\?$/i.test(question)) return "Safe activities to ask";
  if (/^What should I ask .+ at my next visit\?$/i.test(question)) return "Questions for my visit";
  const known = CHIP_LABELS[question.trim().toLowerCase()];
  if (known) return known;
  const words = question.replace(/\?$/, "").split(/\s+/);
  return words.length <= 4 ? question : `${words.slice(0, 4).join(" ")}…`;
}
