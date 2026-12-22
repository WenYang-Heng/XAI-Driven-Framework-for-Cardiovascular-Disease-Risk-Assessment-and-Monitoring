import type { ChatbotSource, ChatbotWhatIf, ChatbotWhatIfTurn, WhatIfLevers } from "./chatbotApi";

/**
 * Keeps the chat across page changes and reloads in sessionStorage: it lasts until the tab closes,
 * belongs to one signed-in user, and is cleared on sign-out. Never sent anywhere or written to the database.
 */
const STORAGE_PREFIX = "cardioxai.chatbot.";
const STORAGE_KEY = `${STORAGE_PREFIX}conversation.v1`;
const MAX_STORED_MESSAGES = 40;

export type StoredChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  tone?: "normal" | "error";
  sources?: ChatbotSource[];
  whatIf?: ChatbotWhatIf | null;
  whatIfTurn?: ChatbotWhatIfTurn | null;
  /** Pinned what-if card, for Compare (at most 3 in a conversation). */
  pinned?: boolean;
  /** Emergency guidance (999): no suggestions or actions under it. */
  urgent?: boolean;
  /** Links into the app that fit the question; none for greetings and unrelated questions. */
  actions?: string[];
  /** The page a reply was given on: its next questions are only offered there. */
  page?: string;
};

/**
 * The scenario follow-ups build on: the last card's levers, tied to the assessment they were scored on.
 * A new assessment (Risk Explorer retake) makes it stale, so it is dropped instead of sent.
 */
export type WhatIfState = { assessmentId: string; levers: WhatIfLevers };

/** A fine-tuned result pinned for Compare (it has no chat message of its own). */
export type TunedPin = { id: string; whatIf: ChatbotWhatIf };

type StoredConversation = {
  owner: string;
  messages: StoredChatMessage[];
  suggestedQuestions: string[];
  whatIfState?: WhatIfState | null;
  tunedPins?: TunedPin[];
};

export function loadConversation(owner: string): StoredConversation | null {
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as StoredConversation;
    if (parsed.owner !== owner || !Array.isArray(parsed.messages)) return null;
    return {
      owner,
      messages: parsed.messages.filter((message) => message && typeof message.content === "string"),
      suggestedQuestions: Array.isArray(parsed.suggestedQuestions) ? parsed.suggestedQuestions : [],
      whatIfState:
        parsed.whatIfState && typeof parsed.whatIfState.assessmentId === "string" && parsed.whatIfState.levers
          ? parsed.whatIfState
          : null,
      tunedPins: Array.isArray(parsed.tunedPins) ? parsed.tunedPins.filter((pin) => pin && typeof pin.id === "string" && pin.whatIf) : [],
    };
  } catch {
    return null;
  }
}

export function saveConversation(
  owner: string,
  messages: StoredChatMessage[],
  suggestedQuestions: string[],
  whatIfState: WhatIfState | null = null,
  tunedPins: TunedPin[] = [],
) {
  try {
    const conversation: StoredConversation = {
      owner,
      messages: messages.slice(-MAX_STORED_MESSAGES),
      suggestedQuestions,
      whatIfState,
      tunedPins,
    };
    window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(conversation));
  } catch {
    // Storage can be full or blocked (private mode); the chat still works for this page view.
  }
}

/** The levers to send with the next message, or null when they belong to an older assessment. */
export function scopedLevers(state: WhatIfState | null, latestAssessmentId: unknown): WhatIfLevers | null {
  if (!state) return null;
  if (typeof latestAssessmentId === "string" && latestAssessmentId && latestAssessmentId !== state.assessmentId) return null;
  return state.levers;
}

/** Called on sign-out so the next person in this tab never sees the conversation. */
export function clearChatbotConversation() {
  try {
    for (let index = window.sessionStorage.length - 1; index >= 0; index -= 1) {
      const key = window.sessionStorage.key(index);
      if (key?.startsWith(STORAGE_PREFIX)) window.sessionStorage.removeItem(key);
    }
  } catch {
    // Nothing stored, or storage unavailable.
  }
}
