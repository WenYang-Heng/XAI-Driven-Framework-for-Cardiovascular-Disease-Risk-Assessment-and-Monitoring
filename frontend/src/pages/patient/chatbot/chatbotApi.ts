import { API_BASE_URL } from "../../domain-expert/constants";
import { sessionFetch } from "../../../lib/supabase";
import type { RiskBand } from "../risk-display";
import type { ChatbotPageContext } from "./ChatbotContext";

export type ChatbotMessage = {
  role: "user" | "assistant";
  content: string;
  /** This reply showed a what-if card, so "why?" and "how do I get there?" are about that scenario. */
  what_if_card?: boolean;
};

/** A guideline the reply cites; the server checks it against the excerpts it retrieved. */
export type ChatbotSource = {
  name: string;
  section: string;
  region: string;
  /** Only for pages written for the public: the chip opens it. */
  url?: string;
};

/** A tappable suggestion; `from_chip` chips are what-ifs sent with from_chip=true (they build on the last card). */
export type ChatbotChip = { label: string; message: string; from_chip: boolean };

export type WhatIfLevers = Record<string, Record<string, unknown>>;

export type WhatIfWarning = { code: string; lever: string | null; severity: "danger" | "caution" | "info"; title: string; message: string };

/** A scored what-if (server-api chatbot_what_if_view.py). Every number comes from the risk score. */
export type ChatbotWhatIf = {
  /** Which model scored it; missing on chats stored before there were two (the score card). */
  method?: "score_card" | "tehran_network";
  assessment_id: string;
  card_version: string | null;
  levers: WhatIfLevers;
  best_achievable_only: boolean;
  baseline_percentage: number;
  scenario_percentage: number;
  /** Null for the Tehran model, like the two below. */
  best_percentage: number | null;
  baseline_label: string;
  scenario_label: string;
  best_label: string | null;
  baseline_band: RiskBand;
  scenario_band: RiskBand;
  best_band: RiskBand | null;
  change_text: string;
  change_direction: -1 | 0 | 1;
  natural_frequency: string;
  changes: { lever: string; label: string; from_value: string; to_value: string; change_text: string; rank: number; small_crossing: boolean; effect?: -1 | 0 | 1; worse?: boolean }[];
  with_your_doctor: string[];
  small_crossings: { lever: string; field: string; label: string; threshold: number; from_value: number; to_value: number }[];
  warnings: WhatIfWarning[];
  high_band_caveat: boolean;
  notes: string[];
  disclaimer: string;
  /** Why a change did not move the score; missing on chats stored before this field existed. */
  unchanged?: string[];
  /** With two or more changes: which of them moved the estimate. Always stated in the reply. */
  moved?: string[];
  /** When the check-in behind "now" was made (ISO). */
  assessed_at?: string | null;
  /** Percentages to one decimal, for comparing results; show them with `formatPercent`. `alone` is each change by itself.
   * Only on results scored in the browser: the chat's own cards describe each change in words. */
  estimates?: { baseline: number; scenario: number; alone: Record<string, number> };
};

export type WhatIfStatus = "card" | "unscored" | "clarify" | "no_assessment" | "unavailable" | "no_change";

export type ChatbotWhatIfTurn = {
  status: WhatIfStatus;
  assessment_id: string | null;
  chips: ChatbotChip[];
  unscored: string[];
  salt_substitute: boolean;
  notes: string[];
  /** What was left out of the estimate and why; missing on chats stored before this field existed. */
  explanations?: string[];
};

export type ChatbotReply = {
  reply: string;
  suggested_questions: string[];
  sources: ChatbotSource[];
  what_if: ChatbotWhatIf | null;
  what_if_turn: ChatbotWhatIfTurn | null;
  /** A possible medical emergency: fixed 999 guidance, shown on its own. */
  urgent: boolean;
  /** False when links into the app would have nothing to do with the reply (greetings, unrelated questions). */
  show_actions: boolean;
  /** Links that fit the question (book_appointment, new_reminder, open_action_plan). */
  actions: string[];
};

type ChatbotRequest = {
  message: string;
  pageContext: ChatbotPageContext;
  conversationHistory: ChatbotMessage[];
  /** The last card's levers, for follow-ups; the server re-checks them. */
  whatIfLevers?: WhatIfLevers | null;
  fromChip?: boolean;
};

const HISTORY_LIMIT = 6;
const HISTORY_MESSAGE_CHARS = 500;

/** Only what the server uses: the page, which check-in is open, and what the suggested questions depend on. Answers use the
 * records the server loads itself, so plan items, reminders and explanations are not sent. */
const PAGE_CONTEXT_KEYS = ["page", "active_page", "assessment_status", "assessment_date", "risk_category", "confidence_level", "top_factors", "missing_inputs"];

function whatThePageShows(context: ChatbotPageContext) {
  return Object.fromEntries(PAGE_CONTEXT_KEYS.filter((key) => key in context).map((key) => [key, context[key]]));
}

function requestBody({ message, pageContext, conversationHistory, whatIfLevers, fromChip }: ChatbotRequest) {
  return JSON.stringify({
    message,
    page_context: whatThePageShows(pageContext),
    conversation_history: conversationHistory.slice(-HISTORY_LIMIT).map((historyMessage) => ({
      role: historyMessage.role,
      content: historyMessage.content.slice(0, HISTORY_MESSAGE_CHARS),
      what_if_card: Boolean(historyMessage.what_if_card),
    })),
    what_if_levers: whatIfLevers ?? null,
    from_chip: Boolean(fromChip),
  });
}

/**
 * POST with the session token, if there is one (signed out, the chat still answers general questions). An expired
 * session is refreshed once; if that fails the patient is asked to sign in, and the question is not sent again.
 */
function postChat(path: string, body: string, signal: AbortSignal | undefined, accept?: string) {
  return sessionFetch(`${API_BASE_URL}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(accept ? { Accept: accept } : {}) },
    body,
    signal,
  });
}

/** The server rejected the follow-up levers (stale or invalid): the caller drops the scenario and asks again. */
export class WhatIfLeversRejected extends Error {}

async function throwForStatus(response: Response): Promise<never> {
  if (response.status === 422) {
    const payload = await response.clone().json().catch(() => null);
    if (payload?.detail?.code === "INVALID_WHAT_IF") throw new WhatIfLeversRejected(String(payload.detail.message ?? ""));
  }
  throw new Error(await errorDetail(response));
}

async function errorDetail(response: Response) {
  try {
    const payload = await response.json();
    if (typeof payload.detail === "string") return payload.detail;
    if (typeof payload.detail?.message === "string") return payload.detail.message;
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
    what_if: payload.what_if && typeof payload.what_if === "object" ? payload.what_if : null,
    what_if_turn: payload.what_if_turn && typeof payload.what_if_turn === "object" ? payload.what_if_turn : null,
    urgent: payload.urgent === true,
    show_actions: payload.show_actions !== false,
    actions: Array.isArray(payload.actions) && payload.show_actions !== false ? payload.actions : [],
  };
}

export async function sendChatbotMessage(request: ChatbotRequest, signal?: AbortSignal): Promise<ChatbotReply> {
  const response = await postChat("/api/chatbot/message", requestBody(request), signal);

  if (!response.ok) {
    await throwForStatus(response);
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
  const response = await postChat("/api/chatbot/stream", requestBody(request), signal, "text/event-stream");

  if (response.status === 404 || response.status === 405 || !response.body) {
    return sendChatbotMessage(request, signal);
  }
  if (!response.ok) {
    await throwForStatus(response);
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
