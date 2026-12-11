import type { ChatbotSource } from "./chatbotApi";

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
};

type StoredConversation = {
  owner: string;
  messages: StoredChatMessage[];
  suggestedQuestions: string[];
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
    };
  } catch {
    return null;
  }
}

export function saveConversation(owner: string, messages: StoredChatMessage[], suggestedQuestions: string[]) {
  try {
    const conversation: StoredConversation = {
      owner,
      messages: messages.slice(-MAX_STORED_MESSAGES),
      suggestedQuestions,
    };
    window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(conversation));
  } catch {
    // Storage can be full or blocked (private mode); the chat still works for this page view.
  }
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
