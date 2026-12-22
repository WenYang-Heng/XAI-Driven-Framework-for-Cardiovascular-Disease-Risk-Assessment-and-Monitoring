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

/** Topics of the "Learn about CVD" list: what is shown, and what is asked. All general, so no saved value is involved. */
export const LEARN_TOPICS = [
  { label: "What heart disease is", question: "What is cardiovascular disease?" },
  { label: "Heart attack: what causes it", question: "What causes a heart attack?" },
  { label: "Stroke: the warning signs", question: "What are the warning signs of a stroke?" },
  { label: "Cholesterol and your arteries", question: "What does high cholesterol do to my arteries?" },
  { label: "High blood pressure", question: "Why is high blood pressure dangerous?" },
  { label: "Smoking and the heart", question: "How does smoking damage my heart?" },
  { label: "Prevention: keeping arteries healthy", question: "How can I keep my arteries healthy?" },
];

/** A saved check-in to talk about. Every page knows its id; not every page knows its status. */
export function hasResult(context: ChatbotPageContext) {
  return Boolean(context.latest_assessment_id) && context.assessment_status !== "none" && context.assessment_status !== "unavailable";
}

/** The "Understand my results" list. Without a result nothing in it refers to one. */
export function resultStarters(context: ChatbotPageContext) {
  return hasResult(context)
    ? ["What is my latest risk?", "Why is my risk at this level?", "What does my risk score mean?", "Has my risk changed since last time?"]
    : ["How do I take the risk assessment?", "What does the risk assessment ask?", "What is a CVD risk score?"];
}

function questionsFor(context: ChatbotPageContext, noResult: boolean): string[] {
  const doctor = typeof context.assigned_doctor === "string" && context.assigned_doctor.trim() ? context.assigned_doctor.trim() : null;
  switch (pageKey(context)) {
    case "assessment_result":
      return noResult ? NO_RESULT : resultQuestions(context);
    case "action_plan":
      return noResult
        ? ["How do action plans work?", "How do I take the risk assessment?"]
        : [...ownFactors(context).slice(0, 1).map((own) => own.action), "Why does my plan have these actions?", ...ownFactors(context).slice(0, 1).flatMap((own) => own.tryOut ?? []), "Which action should I start with?", "What should I do today?"];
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
      return noResult ? NO_RESULT : ["What is cardiovascular disease?", "How do I use this app?", "What can this chatbot help with?", "What is a CVD risk score?"];
  }
}

const NO_RESULT = ["What is cardiovascular disease?", "How do I take the risk assessment?", "What does the risk assessment ask?", "What is a CVD risk score?", "Can I leave some values unknown?"];

function resultQuestions(context: ChatbotPageContext) {
  // Only the newest check-in: "my 57% risk score" is not the patient's when an older one is open.
  const score = context.assessment_status !== "past" && typeof context.risk_score === "number" ? Math.round(context.risk_score) : null;
  const own = ownFactors(context);
  return [
    score === null ? "What does my risk score mean?" : `What does my ${score}% risk score mean?`,
    ...own.slice(0, 1).flatMap((factor) => [factor.learn, factor.tryOut ?? factor.manage]),
    ...own.slice(1, 2).map((factor) => factor.tryOut ?? factor.manage),
    "What changes would help most?",
    ...(textList(context.missing_inputs).length ? ["What missing values should I add?"] : []),
    "What should I focus on first?",
  ];
}

/** Questions about the factors that raise this patient's own estimate and can be changed, biggest first. */
const FACTOR_QUESTIONS: { match: RegExp; manage: string; action: string; learn: string; tryOut?: string }[] = [
  { match: /smok/i, manage: "How can I quit smoking?", action: "Which action helps me quit smoking?", learn: "How does smoking damage my heart?", tryOut: "What if I quit smoking?" },
  { match: /bmi|weight/i, manage: "How can I lose weight?", action: "Which action helps my weight most?", learn: "How does extra weight affect my heart?", tryOut: "What if I lose 5 kg?" },
  { match: /cholesterol/i, manage: "How can I lower my cholesterol?", action: "Which action helps my cholesterol most?", learn: "What does high cholesterol do to my arteries?", tryOut: "What if my cholesterol was normal?" },
  { match: /blood pressure/i, manage: "How can I lower my blood pressure?", action: "Which action helps my blood pressure most?", learn: "Why is high blood pressure dangerous?" },
  { match: /blood sugar|glucose/i, manage: "How can I lower my blood sugar?", action: "Which action helps my blood sugar most?", learn: "How does blood sugar affect my heart?" },
];

function ownFactors(context: ChatbotPageContext) {
  return textList(context.modifiable_factors).flatMap((label) => FACTOR_QUESTIONS.filter((item) => item.match.test(label)).slice(0, 1));
}

function textList(value: unknown) {
  return Array.isArray(value) ? value.map(String).filter(Boolean) : [];
}

/** "What does my 16% risk score mean?" and "What does my risk score mean?" are the same question. */
function sameQuestion(question: string) {
  return question.toLowerCase().replace(/\d+(\.\d+)?%\s*/g, "").replace(/\s+/g, " ").trim();
}
