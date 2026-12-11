import { API_BASE_URL } from "../../domain-expert/constants";
import type { ChatbotPageContext } from "./ChatbotContext";

export type ChatbotMessage = {
  role: "user" | "assistant";
  content: string;
};

/** A guideline the reply cites; the server checks it against the excerpts it retrieved. */
export type ChatbotSource = {
  name: string;
  section: string;
  region: string;
};

export type ChatbotReply = {
  reply: string;
  suggested_questions: string[];
  sources: ChatbotSource[];
};

type ChatbotRequest = {
  message: string;
  pageContext: ChatbotPageContext;
  conversationHistory: ChatbotMessage[];
};

const HISTORY_LIMIT = 6;
const HISTORY_MESSAGE_CHARS = 500;

function requestBody({ message, pageContext, conversationHistory }: ChatbotRequest) {
  return JSON.stringify({
    message,
    page_context: pageContext,
    conversation_history: conversationHistory.slice(-HISTORY_LIMIT).map((historyMessage) => ({
      role: historyMessage.role,
      content: historyMessage.content.slice(0, HISTORY_MESSAGE_CHARS),
    })),
  });
}

async function errorDetail(response: Response) {
  try {
    const payload = await response.json();
    if (typeof payload.detail === "string") return payload.detail;
  } catch {
    // Keep the generic message if the backend does not return JSON.
  }
  return "Unable to send chatbot message.";
}

function normaliseReply(payload: Partial<ChatbotReply>): ChatbotReply {
  return {
    reply: String(payload.reply ?? ""),
    suggested_questions: Array.isArray(payload.suggested_questions) ? payload.suggested_questions : [],
    sources: Array.isArray(payload.sources) ? payload.sources : [],
  };
}

export async function sendChatbotMessage(request: ChatbotRequest, signal?: AbortSignal): Promise<ChatbotReply> {
  const response = await fetch(`${API_BASE_URL}/api/chatbot/message`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: requestBody(request),
    signal,
  });

  if (!response.ok) {
    throw new Error(await errorDetail(response));
  }
  return normaliseReply(await response.json());
}

/**
 * Streams a reply as server-sent events: `onDelta` receives text as the model writes it, and the
 * promise resolves with the final reply (citations checked by the server), which replaces the
 * streamed text. Falls back to the non-streaming endpoint if the server has no stream route.
 */
export async function streamChatbotMessage(
  request: ChatbotRequest & { onDelta: (text: string) => void },
  signal?: AbortSignal,
): Promise<ChatbotReply> {
  const response = await fetch(`${API_BASE_URL}/api/chatbot/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: requestBody(request),
    signal,
  });

  if (response.status === 404 || response.status === 405 || !response.body) {
    return sendChatbotMessage(request, signal);
  }
  if (!response.ok) {
    throw new Error(await errorDetail(response));
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  for (;;) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done });

    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const block = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      const event = parseEvent(block);
      if (event?.name === "delta" && typeof event.data.text === "string") {
        request.onDelta(event.data.text);
      } else if (event?.name === "done") {
        return normaliseReply(event.data as Partial<ChatbotReply>);
      } else if (event?.name === "error") {
        throw new Error(typeof event.data.detail === "string" ? event.data.detail : "Unable to generate chatbot reply.");
      }
      boundary = buffer.indexOf("\n\n");
    }

    if (done) break;
  }

  throw new Error("The reply was interrupted. Please try again.");
}

function parseEvent(block: string): { name: string; data: Record<string, unknown> } | null {
  let name = "message";
  const dataLines: string[] = [];
  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith("event:")) name = line.slice(6).trim();
    else if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
  }
  if (!dataLines.length) return null;
  try {
    return { name, data: JSON.parse(dataLines.join("\n")) };
  } catch {
    return null;
  }
}
