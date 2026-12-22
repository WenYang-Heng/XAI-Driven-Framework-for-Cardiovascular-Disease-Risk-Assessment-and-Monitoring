import type { ChatbotPageContext } from "./ChatbotContext";

const MAX_QUESTIONS = 4;

/** The page being shown; pages the chat has no context for ("unknown") are told apart by their tab. */
export function pageKey(context: ChatbotPageContext) {
  return context.page === "unknown" ? String(context.active_page ?? "unknown") : String(context.page);
}

/**
 * Questions to offer on a page before anything was asked there. The page's own come first, because only two or three
 * fit in the row. `asked`: what the patient has already asked, which is left out.
 */
export function pageQuestions(context: ChatbotPageContext, asked: string[] = []) {
  // No result (or it could not be loaded): nothing here may refer to a score the patient doesn't have.
  const noResult = context.assessment_status === "none" || context.assessment_status === "unavailable";
  const done = new Set(asked.map(sameQuestion));
  const seen = new Set<string>();
  return questionsFor(context, noResult)
    .filter((question) => {
      const key = sameQuestion(question);
      if (done.has(key) || seen.has(key)) return false;
      seen.add(key);
      return true;
    })
    .slice(0, MAX_QUESTIONS);
}

function questionsFor(context: ChatbotPageContext, noResult: boolean): string[] {
  const doctor = typeof context.assigned_doctor === "string" && context.assigned_doctor.trim() ? context.assigned_doctor.trim() : null;
  switch (pageKey(context)) {
    case "assessment_result":
      return noResult ? NO_RESULT : resultQuestions(context);
    case "action_plan":
      return noResult
        ? ["How do action plans work?", "How do I take the risk assessment?"]
        : ["Which action should I start with?", "How can I make this easier?", "Can you explain this action plan?", "Give me examples for this action"];
    case "reminders":
      return [
        ...(Array.isArray(context.reminders) && context.reminders.length ? ["What reminders are due soon?"] : []),
        "How do reminders work?",
        "Can I change or cancel a reminder?",
        "What should I do today?",
      ];
    case "appointments":
      return [doctor ? `What should I ask ${doctor} at my next visit?` : "What should I ask my doctor at my next visit?", "When is my next appointment?", "How do I book an appointment?"];
    case "assessment_form":
      return ["What if I don't know my blood pressure?", "Can I leave some values unknown?", "How should I choose my activity level?"];
    default:
      return noResult ? NO_RESULT : ["How do I use this app?", "What can this chatbot help with?", "What is a CVD risk score?"];
  }
}

const NO_RESULT = ["How do I take the risk assessment?", "What does the risk assessment ask?", "What is a CVD risk score?", "Can I leave some values unknown?"];

function resultQuestions(context: ChatbotPageContext) {
  // Only the newest check-in: "my 57% risk score" is not the patient's when an older one is open.
  const score = context.assessment_status !== "past" && typeof context.risk_score === "number" ? Math.round(context.risk_score) : null;
  const driver = textList(context.modifiable_factors)[0];
  const rank = driver ? textList(context.top_factors).indexOf(driver) + 1 : 0;
  return [
    score === null ? "What does my risk score mean?" : `What does my ${score}% risk score mean?`,
    ...(driver ? [`How can I manage ${lowerFirst(driver)}${rank ? `, my #${rank} risk driver` : ""}?`] : []),
    "What changes would help most?",
    ...(textList(context.missing_inputs).length ? ["What missing values should I add?"] : []),
    "What should I focus on first?",
  ];
}

function textList(value: unknown) {
  return Array.isArray(value) ? value.map(String).filter(Boolean) : [];
}

/** "Diagnosed high blood pressure" → "diagnosed high blood pressure" (keeps acronyms such as BP). */
function lowerFirst(text: string) {
  return /^[A-Z]{2}/.test(text) ? text : text.charAt(0).toLowerCase() + text.slice(1);
}

/** "What does my 16% risk score mean?" and "What does my risk score mean?" are the same question. */
function sameQuestion(question: string) {
  return question.toLowerCase().replace(/\d+(\.\d+)?%\s*/g, "").replace(/\s+/g, " ").trim();
}
