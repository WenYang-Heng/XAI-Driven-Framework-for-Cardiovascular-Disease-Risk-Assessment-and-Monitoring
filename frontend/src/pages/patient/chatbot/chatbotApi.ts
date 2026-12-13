import { API_BASE_URL } from "../../domain-expert/constants";
import { sessionHeaders, supabase } from "../../../lib/supabase";
import type { RiskBand } from "../risk-display";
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

/** A tappable suggestion; `from_chip` chips are what-ifs sent with from_chip=true (they build on the last card). */
export type ChatbotChip = { label: string; message: string; from_chip: boolean };

export type WhatIfLevers = Record<string, Record<string, unknown>>;

export type WhatIfWarning = { code: string; lever: string | null; severity: "danger" | "caution" | "info"; title: string; message: string };

/** A scored what-if (server-api chatbot_what_if_view.py). Every number comes from the risk score. */
export type ChatbotWhatIf = {
  assessment_id: string;
  card_version: string | null;
  levers: WhatIfLevers;
  best_achievable_only: boolean;
  baseline_percentage: number;
  scenario_percentage: number;
  best_percentage: number;
  baseline_label: string;
  scenario_label: string;
  best_label: string;
  baseline_band: RiskBand;
  scenario_band: RiskBand;
  best_band: RiskBand;
  change_text: string;
  change_direction: -1 | 0 | 1;
  natural_frequency: string;
  changes: { lever: string; label: string; from_value: string; to_value: string; change_text: string; rank: number; small_crossing: boolean }[];
  with_your_doctor: string[];
  small_crossings: { lever: string; field: string; label: string; threshold: number; from_value: number; to_value: number }[];
  warnings: WhatIfWarning[];
  high_band_caveat: boolean;
  notes: string[];
  disclaimer: string;
};

export type WhatIfStatus = "card" | "unscored" | "clarify" | "no_assessment" | "unavailable" | "no_change";

export type ChatbotWhatIfTurn = {
  status: WhatIfStatus;
  assessment_id: string | null;
  chips: ChatbotChip[];
  unscored: string[];
  salt_substitute: boolean;
  notes: string[];
};

export type ChatbotReply = {
  reply: string;
  suggested_questions: string[];
  sources: ChatbotSource[];
  what_if: ChatbotWhatIf | null;
  what_if_turn: ChatbotWhatIfTurn | null;
  /** True when the session had expired and the reply was answered signed out (no what-if on the patient's score). */
  signed_out: boolean;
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

function requestBody({ message, pageContext, conversationHistory, whatIfLevers, fromChip }: ChatbotRequest) {
  return JSON.stringify({
    message,
    page_context: pageContext,
    conversation_history: conversationHistory.slice(-HISTORY_LIMIT).map((historyMessage) => ({
      role: historyMessage.role,
      content: historyMessage.content.slice(0, HISTORY_MESSAGE_CHARS),
    })),
    what_if_levers: whatIfLevers ?? null,
    from_chip: Boolean(fromChip),
  });
}

/**
 * POST with the session token. On 401 (expired or bad token) the session is refreshed once and the request
 * retried; if that still fails it is sent signed out, so the chat keeps working (without what-ifs on the
 * patient's own score) and the reply is flagged `signed_out`.
 */
async function postChat(path: string, body: string, signal: AbortSignal | undefined, accept?: string) {
  const send = (auth: Record<string, string>) =>
    fetch(`${API_BASE_URL}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...(accept ? { Accept: accept } : {}), ...auth },
      body,
      signal,
    });

  const auth = await sessionHeaders();
  let response = await send(auth);
  if (response.status !== 401 || !auth.Authorization) return { response, signedOut: false };

  const refreshed = await supabase?.auth.refreshSession().catch(() => null);
  const token = refreshed?.data.session?.access_token;
  if (token) {
    response = await send({ Authorization: `Bearer ${token}` });
    if (response.status !== 401) return { response, signedOut: false };
  }
  return { response: await send({}), signedOut: true };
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

function normaliseReply(payload: Partial<ChatbotReply>, signedOut = false): ChatbotReply {
  return {
    reply: String(payload.reply ?? ""),
    suggested_questions: Array.isArray(payload.suggested_questions) ? payload.suggested_questions : [],
    sources: Array.isArray(payload.sources) ? payload.sources : [],
    what_if: payload.what_if && typeof payload.what_if === "object" ? payload.what_if : null,
    what_if_turn: payload.what_if_turn && typeof payload.what_if_turn === "object" ? payload.what_if_turn : null,
    signed_out: signedOut,
  };
}

export async function sendChatbotMessage(request: ChatbotRequest, signal?: AbortSignal): Promise<ChatbotReply> {
  const { response, signedOut } = await postChat("/api/chatbot/message", requestBody(request), signal);

  if (!response.ok) {
    await throwForStatus(response);
  }
  return normaliseReply(await response.json(), signedOut);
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
  const { response, signedOut } = await postChat("/api/chatbot/stream", requestBody(request), signal, "text/event-stream");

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
        return normaliseReply(event.data as Partial<ChatbotReply>, signedOut);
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
