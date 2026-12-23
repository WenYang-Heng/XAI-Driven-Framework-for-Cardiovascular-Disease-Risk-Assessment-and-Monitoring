import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { ArrowDown, ArrowRight, BookOpen, Bot, ExternalLink, MessageCircle, Plus, RotateCcw, Send, ShieldAlert, SlidersHorizontal, Square, SquarePen, X } from "lucide-react";
import { useChatbotContext } from "./ChatbotContext";
import { ChatMarkdown } from "./ChatMarkdown";
import {
  type ChatbotChip,
  type ChatbotMessage,
  type ChatbotWhatIf,
  type ChatbotWhatIfTurn,
  type ChatbotSource,
  type WhatIfLevers,
  WhatIfLeversRejected,
  streamChatbotMessage,
} from "./chatbotApi";
import { loadConversation, saveConversation, scopedLevers, type StoredChatMessage, type TunedPin, type WhatIfState } from "./chatbotStorage";
import { WhatIfCard } from "./what-if/WhatIfCard";
import { ComparePanel, CompareDock } from "./what-if/WhatIfCompare";
import { WhatIfSkeleton } from "./what-if/WhatIfSkeleton";
import { LifestyleSimulator } from "./what-if/LifestyleSimulator";
import { WhatIfTurnCard } from "./what-if/WhatIfTurnCard";
import { adviceText, triedText } from "./what-if/replyText";
import { sameLevers } from "./what-if/fineTune";
import { worthReaching } from "./what-if/simulationInsights";
import { HOW_TO_GET_THERE, MAX_PINNED, looksLikeWhatIf } from "./what-if/whatIfText";
import { pageKey, pageQuestions } from "./guidedQuestions";
import { keepScrollInside } from "./keepScrollInside";
import { replyActions, type ChatAction } from "./chatPersonalisation";
import { StartCards } from "./StartCards";
import { SuggestionRow } from "./SuggestionRow";

type ChatbotUiMessage = StoredChatMessage & {
  /** True while the reply is still arriving. */
  streaming?: boolean;
  /** For error bubbles: the question to send again. */
  retryOf?: string;
  /** A what-if is likely: show a card-shaped placeholder while the reply arrives. */
  expectCard?: boolean;
  /** The scenario was reset from this card (its one-tap changes are gone). */
  cleared?: boolean;
};

type SendOptions = {
  /** Sent from a what-if chip: builds on the last card without "also". */
  fromChip?: boolean;
  /** Levers to send instead of the stored scenario (e.g. after removing one). */
  levers?: WhatIfLevers | null;
  /** Label of the chip being sent, for its inline spinner. */
  chipLabel?: string;
};

const NEAR_BOTTOM_PX = 120;

const MAX_MESSAGE_CHARS = 500;
const COUNTER_FROM_CHARS = 350;
const HISTORY_MESSAGES = 6;

const welcomeMessage: ChatbotUiMessage = {
  id: "welcome",
  role: "assistant",
  content:
    "Hi, I'm your Virtual Care Navigator. I answer from Malaysian and international heart-health guidelines.",
};

const PAGE_LABELS: Record<string, string> = {
  assessment_form: "Health check-in",
  assessment_result: "Risk Explorer",
  action_plan: "Action Plan",
  reminders: "Reminders",
  appointments: "Appointments",
};

export function VirtualCareChatbot({ userId, onAction }: { userId?: string; onAction?: (action: ChatAction) => void }) {
  const { pageContext, openRequest } = useChatbotContext();
  const owner = userId ?? "anonymous";
  const stored = useMemo(() => loadConversation(owner), [owner]);
  const [isOpen, setIsOpen] = useState(false);
  const [messages, setMessages] = useState<ChatbotUiMessage[]>(() => [welcomeMessage, ...(stored?.messages ?? [])]);
  const [serverQuestions, setServerQuestions] = useState<string[]>(() => stored?.suggestedQuestions ?? []);
  const [input, setInput] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [confirmingReset, setConfirmingReset] = useState(false);
  const [whatIfState, setWhatIfState] = useState<WhatIfState | null>(() => stored?.whatIfState ?? null);
  /** What the latest card shows after adjusting it; null while that is worked out. */
  const [shownCard, setShownCard] = useState<{ original: ChatbotWhatIf; card: ChatbotWhatIf | null } | null>(null);
  const [pendingChip, setPendingChip] = useState<string | null>(null);
  /** Fine-tuned results pinned for Compare; they share the 3-pin limit with pinned cards. */
  const [tunedPins, setTunedPins] = useState<TunedPin[]>(() => stored?.tunedPins ?? []);
  /** One at a time: the conversation, the simulator over all of it, or the pinned results. */
  const [view, setView] = useState<"chat" | "simulator" | "compare">("chat");
  const [showNewResult, setShowNewResult] = useState(false);
  /** What-if chips a page asked to offer when it opened the chat (Risk Explorer "Ask what if…"). */
  const [starterChips, setStarterChips] = useState<ChatbotChip[]>([]);
  /** The changes made in the simulator so far: they are kept while it is closed. */
  const [draft, setDraft] = useState<WhatIfState | null>(null);
  /** What opened the simulator, for the keyboard on the way back. */
  const openedFromRef = useRef<HTMLElement | null>(null);
  const tryButtonRef = useRef<HTMLButtonElement | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const threadRef = useRef<HTMLDivElement | null>(null);
  const nearBottomRef = useRef(true);
  const forceScrollRef = useRef(false);
  const latestAssessmentId = pageContext.latest_assessment_id;

  const currentPage = String(pageContext.page ?? "unknown");
  const pageLabel = PAGE_LABELS[currentPage] ?? PAGE_LABELS[String(pageContext.active_page ?? "")] ?? "Dashboard";
  const hasConversation = messages.some((message) => message.id !== welcomeMessage.id);
  const lastMessage = messages[messages.length - 1];
  const page = pageKey(pageContext);
  // On the page a reply was given: the server's next questions for it (a what-if card brings its own chips). On any other
  // page, and before the first message: that page's own questions, without what was already asked.
  const answeredHere = lastMessage?.role === "assistant" && lastMessage.page === page;
  const followUps = hasConversation && answeredHere;
  const lastCardMessage = [...messages].reverse().find((message) => message.whatIf);
  const lastCardId = lastCardMessage?.id;
  const lastCard = shownCard && shownCard.original === lastCardMessage?.whatIf ? shownCard.card : lastCardMessage?.whatIf;
  const guidedQuestions = hasConversation && (lastMessage?.urgent || lastMessage?.tone === "error" || (answeredHere && lastMessage.whatIfTurn))
    ? []
    : followUps
      ? serverQuestions.filter((question) => question !== HOW_TO_GET_THERE || !lastCard || worthReaching(lastCard))
      : pageQuestions(pageContext, messages.filter((message) => message.role === "user").map((message) => message.content));
  const lastReplyId = [...messages].reverse().find((message) => message.role === "assistant")?.id;
  const pinnedCards = messages.filter((message) => message.pinned && message.whatIf);
  const pinned = [...pinnedCards.map((message) => ({ id: message.id, whatIf: message.whatIf! })), ...tunedPins];
  const showTypingDots = isLoading && !messages.some((message) => message.streaming && message.content);

  useEffect(() => {
    setIsOpen(false);
    setView("chat");
    setInput("");
    setConfirmingReset(false);
  }, [currentPage]);

  useEffect(() => {
    if (!messages.some((message) => message.streaming)) {
      saveConversation(
        owner,
        messages
          .filter((message) => message.id !== welcomeMessage.id)
          .map(({ id, role, content, tone, sources, whatIf, whatIfTurn, pinned: isPinned, urgent, actions, page }) => ({
            id, role, content, tone, sources, whatIf, whatIfTurn, pinned: isPinned, urgent, actions, page,
          })),
        serverQuestions,
        whatIfState,
        tunedPins,
      );
    }
  }, [messages, owner, serverQuestions, whatIfState, tunedPins]);

  // A new assessment (Risk Explorer retake) makes the stored scenario stale: follow-ups start fresh.
  useEffect(() => {
    if (whatIfState && typeof latestAssessmentId === "string" && latestAssessmentId && latestAssessmentId !== whatIfState.assessmentId) {
      setWhatIfState(null);
    }
  }, [latestAssessmentId, whatIfState]);

  // Follow the conversation only when the reader is already near the bottom (or just sent something);
  // otherwise leave their place and offer a "New result" pill. A layout effect, so the decision is made
  // before the browser paints and fires scroll events for the new content.
  useLayoutEffect(() => {
    if (!isOpen) return;
    if (forceScrollRef.current || nearBottomRef.current) {
      endRef.current?.scrollIntoView({ block: "end" });
      forceScrollRef.current = false;
      nearBottomRef.current = true;
      setShowNewResult(false);
    } else {
      setShowNewResult(true);
    }
  }, [isOpen, messages, isLoading]);

  useEffect(() => {
    if (isOpen) inputRef.current?.focus();
    else setStarterChips([]);
  }, [isOpen]);

  // A page asked to open the chat (with what-if chips to offer).
  useEffect(() => {
    if (!openRequest) return;
    setIsOpen(true);
    setView("chat");
    setStarterChips(openRequest.chips);
    forceScrollRef.current = true;
  }, [openRequest]);

  useEffect(() => () => abortRef.current?.abort(), []);

  const panelRef = useRef<HTMLElement>(null);
  useEffect(() => (panelRef.current ? keepScrollInside(panelRef.current) : undefined), [isOpen]);

  // Back to a single row once the message is sent (autoGrow sets an inline height while typing).
  useEffect(() => {
    if (!input && inputRef.current) inputRef.current.style.height = "";
  }, [input]);

  const sendMessage = async (content: string, options: SendOptions = {}) => {
    const trimmed = content.trim().slice(0, MAX_MESSAGE_CHARS);
    if (!trimmed || isLoading) return;
    setView("chat"); // the reply must be in view
    const levers = options.levers !== undefined ? options.levers : scopedLevers(whatIfState, latestAssessmentId);
    const expectCard = Boolean(options.fromChip) || looksLikeWhatIf(trimmed);

    // Only completed, successful turns go back to the model as history.
    const completed = messages.filter((message) => message.id !== welcomeMessage.id && message.tone !== "error" && !message.streaming);
    // A retried question is still the last user message here; it is sent as the message, not as history.
    const lastCompleted = completed[completed.length - 1];
    if (lastCompleted?.role === "user" && lastCompleted.content === trimmed) completed.pop();
    const history: ChatbotMessage[] = completed
      .slice(-HISTORY_MESSAGES)
      .map(({ role, content: text, whatIf }) => ({ role, content: text, what_if_card: Boolean(whatIf) }));
    const replyId = crypto.randomUUID();
    const askedOn = page;

    setMessages((current) => [
      ...current.filter((message) => message.tone !== "error"),
      { id: crypto.randomUUID(), role: "user", content: trimmed },
      { id: replyId, role: "assistant", content: "", streaming: true, expectCard },
    ]);
    setInput("");
    setConfirmingReset(false);
    setIsLoading(true);
    setPendingChip(options.chipLabel ?? null);
    forceScrollRef.current = true;
    const controller = new AbortController();
    abortRef.current = controller;

    const updateReply = (update: (message: ChatbotUiMessage) => ChatbotUiMessage) =>
      setMessages((current) => current.map((message) => (message.id === replyId ? update(message) : message)));

    const ask = (whatIfLevers: WhatIfLevers | null) =>
      streamChatbotMessage(
        {
          message: trimmed,
          pageContext,
          conversationHistory: history,
          whatIfLevers,
          fromChip: options.fromChip,
          onDelta: (text) => updateReply((message) => ({ ...message, content: message.content + text })),
        },
        controller.signal,
      );

    try {
      let response;
      try {
        response = await ask(levers);
      } catch (caught) {
        // Stale or rejected scenario: drop it and ask once more from the current values.
        if (!(caught instanceof WhatIfLeversRejected) || !levers) throw caught;
        setWhatIfState(null);
        updateReply((message) => ({ ...message, content: "" }));
        response = await ask(null);
      }
      updateReply((message) => ({
        ...message,
        content: response.reply,
        sources: response.sources,
        whatIf: response.what_if,
        whatIfTurn: response.what_if_turn,
        urgent: response.urgent,
        actions: response.actions,
        page: askedOn,
        streaming: false,
        expectCard: false,
      }));
      setServerQuestions(response.suggested_questions);
      if (response.urgent) setStarterChips([]);
      if (response.what_if) {
        setWhatIfState({ assessmentId: response.what_if.assessment_id, levers: response.what_if.levers });
      } else if (response.what_if_turn?.status === "no_assessment") {
        setWhatIfState(null);
      }
    } catch (caught) {
      if (controller.signal.aborted) {
        // Stopped by the user: keep what arrived, or drop the empty bubble.
        setMessages((current) =>
          current
            .map((message) => (message.id === replyId ? { ...message, streaming: false } : message))
            .filter((message) => message.id !== replyId || message.content.trim()),
        );
      } else {
        const errorMessage = caught instanceof Error ? caught.message : "I couldn't respond right now. Please try again.";
        updateReply(() => ({
          id: replyId,
          role: "assistant",
          content: errorMessage,
          tone: "error",
          retryOf: trimmed,
        }));
      }
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
      setIsLoading(false);
      setPendingChip(null);
    }
  };

  const sendChip = (chip: ChatbotChip) => {
    setStarterChips([]);
    // Starter chips begin a new scenario; card chips build on the last one, and its questions ("How do I get there?") are about it.
    const starter = starterChips.includes(chip);
    void sendMessage(
      chip.message,
      starter ? { levers: null, fromChip: chip.from_chip, chipLabel: chip.label } : { fromChip: chip.from_chip, chipLabel: chip.label },
    );
  };

  /** The latest card was adjusted: follow-up questions are about what it shows now. The message itself keeps its first result. */
  const adjustCard = useCallback((original: ChatbotWhatIf, levers: WhatIfLevers, card: ChatbotWhatIf | null) => {
    setShownCard({ original, card });
    setWhatIfState((current) => (!current || sameLevers(current.levers, levers) ? current : { assessmentId: original.assessment_id, levers }));
  }, []);

  const openSimulator = () => {
    openedFromRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setView("simulator");
  };

  const simulateFrom = (assessmentId: string, levers: WhatIfLevers) => {
    setDraft({ assessmentId, levers });
    openSimulator();
  };

  const resetScenario = (messageId: string) => {
    setWhatIfState(null);
    setMessages((current) => current.map((message) => (message.id === messageId ? { ...message, cleared: true } : message)));
  };

  const togglePin = (messageId: string) => {
    if (tunedPins.some((pin) => pin.id === messageId)) {
      setTunedPins((current) => current.filter((pin) => pin.id !== messageId));
      return;
    }
    setMessages((current) => {
      const count = current.filter((message) => message.pinned).length + tunedPins.length;
      return current.map((message) =>
        message.id === messageId ? { ...message, pinned: message.pinned ? false : count < MAX_PINNED } : message,
      );
    });
  };

  const pinTuned = (whatIf: ChatbotWhatIf) => {
    if (pinned.length >= MAX_PINNED) return;
    setTunedPins((current) => [...current, { id: `tuned-${crypto.randomUUID()}`, whatIf }]);
  };

  // Back from the simulator: the conversation is as it was, and so is the keyboard.
  const lastViewRef = useRef(view);
  useEffect(() => {
    if (lastViewRef.current === "simulator" && view === "chat") {
      const from = openedFromRef.current;
      (from?.isConnected && !from.hasAttribute("disabled") ? from : tryButtonRef.current)?.focus({ preventScroll: true });
    }
    lastViewRef.current = view;
  }, [view]);

  /** The simulator's result as a card in the conversation, made here (no request, no AI). Follow-up questions build on it. */
  const showTuned = (whatIf: ChatbotWhatIf) => {
    setMessages((current) => [
      ...current.filter((message) => message.tone !== "error"),
      {
        id: crypto.randomUUID(),
        role: "assistant",
        content: triedText(whatIf),
        whatIf,
        whatIfTurn: {
          status: "card",
          assessment_id: whatIf.assessment_id,
          chips: worthReaching(whatIf) ? [{ label: HOW_TO_GET_THERE, message: HOW_TO_GET_THERE, from_chip: false }] : [],
          unscored: [],
          salt_substitute: false,
          notes: [],
        },
        page,
      },
    ]);
    setWhatIfState({ assessmentId: whatIf.assessment_id, levers: whatIf.levers });
    setStarterChips([]);
    forceScrollRef.current = true;
    openedFromRef.current = null;
    setView("chat");
  };

  /** One focused message with the exact levers, so the reply coaches towards that scenario. */
  const askTuned = (levers: WhatIfLevers) => void sendMessage("How can I get there with these changes?", { fromChip: true, levers });

  /** The user question a reply answered, to send again from a "Try again" button. */
  const questionBefore = (messageId: string) => {
    const index = messages.findIndex((message) => message.id === messageId);
    return [...messages.slice(0, index)].reverse().find((message) => message.role === "user")?.content;
  };

  const retry = (question: string) => {
    // Remove the failed exchange, then ask again.
    setMessages((current) => {
      const withoutError = current.filter((message) => message.tone !== "error");
      const last = withoutError[withoutError.length - 1];
      return last?.role === "user" && last.content === question ? withoutError.slice(0, -1) : withoutError;
    });
    void sendMessage(question);
  };

  const startNewChat = () => {
    abortRef.current?.abort();
    setMessages([welcomeMessage]);
    setServerQuestions([]);
    setWhatIfState(null);
    setTunedPins([]);
    setView("chat");
    setDraft(null);
    setInput("");
    setConfirmingReset(false);
  };

  if (!isOpen) {
    return (
      <button
        type="button"
        aria-label="Open Virtual Care Navigator"
        onClick={() => setIsOpen(true)}
        className="fixed bottom-5 right-5 z-50 grid h-14 w-14 place-items-center rounded-full bg-cyan-600 text-white shadow-xl shadow-cyan-900/20 transition hover:bg-cyan-700 focus:outline-none focus:ring-4 focus:ring-cyan-100"
      >
        <MessageCircle className="h-6 w-6" />
      </button>
    );
  }

  return (
    <section
      ref={panelRef}
      role="dialog"
      aria-label="Virtual Care Navigator"
      className="fixed inset-y-0 right-0 z-50 flex h-dvh w-full flex-col border-l border-slate-200 bg-white shadow-[-8px_0_24px_rgb(15_23_42/0.08)] sm:max-w-[520px]"
    >
      {/* Behind the simulator the conversation keeps its place, but can't be seen or reached. */}
      <div inert={view === "simulator"} className={`contents ${view === "simulator" ? "invisible" : ""}`}>
      <header className="shrink-0 border-b border-slate-100 bg-white px-5 pb-3 pt-4">
        <div className="flex items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-3">
            <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full border border-cyan-100 bg-cyan-50 text-cyan-700">
              <Bot className="h-5 w-5" />
            </span>
            <div className="min-w-0">
              <h2 className="text-base font-bold tracking-tight text-slate-900">Virtual Care Navigator</h2>
              <p className="truncate text-xs font-medium text-slate-600">
                Helping with: <span className="text-cyan-800">{pageLabel}</span>
              </p>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-1">
            <button
              type="button"
              aria-label="New chat"
              title={hasConversation ? "New chat: clear this conversation" : "New chat"}
              disabled={!hasConversation || confirmingReset}
              onClick={() => setConfirmingReset(true)}
              className="grid h-9 w-9 place-items-center rounded-full text-slate-500 transition hover:bg-slate-100 hover:text-slate-800 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 disabled:cursor-default disabled:opacity-40 disabled:hover:bg-transparent"
            >
              <SquarePen aria-hidden="true" className="h-4 w-4" />
            </button>
            <button
              type="button"
              aria-label="Close chatbot"
              title="Close"
              onClick={() => {
                setIsOpen(false);
                setView("chat");
              }}
              className="grid h-9 w-9 place-items-center rounded-full text-slate-500 transition hover:bg-slate-100 hover:text-slate-800 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
            >
              <X aria-hidden="true" className="h-4 w-4" />
            </button>
          </div>
        </div>

        {confirmingReset ? (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-700">
            <span>Clear this conversation and start again?</span>
            <span className="flex gap-2">
              <button
                type="button"
                onClick={() => setConfirmingReset(false)}
                className="rounded-md px-2.5 py-1 text-xs font-semibold text-slate-600 hover:bg-slate-200"
              >
                Keep chatting
              </button>
              <button
                type="button"
                onClick={startNewChat}
                className="rounded-md bg-cyan-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-cyan-700"
              >
                Start new chat
              </button>
            </span>
          </div>
        ) : (
          <p className="mt-3 flex items-start gap-2 rounded-lg bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-900 ring-1 ring-amber-100">
            <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>
              General guidance only, not a diagnosis. For chest pain, fainting or stroke signs, call 999 now.
            </span>
          </p>
        )}
      </header>

      <div className="relative flex min-h-0 flex-1 flex-col">
        {/* Only the thread scrolls; a thin light scrollbar keeps the drawer edge clean. The what-if editor covers it. */}
        <div className="relative flex min-h-0 flex-1 flex-col">
        <div
          ref={threadRef}
          data-steady-scroll
          onScroll={(event) => {
            const element = event.currentTarget;
            nearBottomRef.current = element.scrollHeight - element.scrollTop - element.clientHeight < NEAR_BOTTOM_PX;
            if (nearBottomRef.current) setShowNewResult(false);
          }}
          className="flex min-h-0 flex-1 flex-col overflow-y-auto overscroll-contain bg-white px-4 py-5 [overflow-anchor:none] [scrollbar-color:#cbd5e1_transparent] [scrollbar-width:thin] sm:px-5"
          aria-live="polite"
          aria-busy={isLoading}
        >
          {/* mt-auto anchors the conversation to the bottom (next to the composer) while it is short; once it
              overflows the margin collapses, so older messages stay scrollable. */}
          <div className="mt-auto grid gap-3">
          {messages.map((message) => {
            const bubble = message.streaming && !message.content ? null : (
              <ChatBubble
                message={message}
                text={message.whatIf ? adviceText(message.content, message.whatIf) : message.content}
                onRetry={retry}
                retryDisabled={isLoading}
                actions={
                  onAction && message.id === lastReplyId && message.id !== welcomeMessage.id && !message.streaming && message.tone !== "error" && !message.urgent
                    ? replyActions(message.actions ?? [], pageContext)
                    : []
                }
                onAction={(action) => {
                  setIsOpen(false);
                  onAction?.(action);
                }}
              />
            );
            return (
            <div key={message.id} className="grid min-w-0 gap-2">
              {message.whatIf ? null : bubble}
              {message.streaming && message.expectCard ? <WhatIfSkeleton /> : null}
              {message.whatIf ? (
                <WhatIfCard
                  whatIf={message.whatIf}
                  turn={message.whatIfTurn ? withoutSuggested(message.whatIfTurn, guidedQuestions) : null}
                  isLatest={message.id === lastCardId}
                  isCurrent={
                    !(typeof latestAssessmentId === "string" && latestAssessmentId && latestAssessmentId !== message.whatIf.assessment_id)
                  }
                  cleared={Boolean(message.cleared) || !whatIfState}
                  pinned={Boolean(message.pinned)}
                  canPin={pinned.length < MAX_PINNED}
                  busy={isLoading}
                  pendingChip={pendingChip}
                  onChip={sendChip}
                  onReset={() => resetScenario(message.id)}
                  onTogglePin={() => togglePin(message.id)}
                  userId={userId}
                  onPinTuned={pinTuned}
                  resume={message.id === lastCardId && whatIfState?.assessmentId === message.whatIf.assessment_id ? whatIfState.levers : undefined}
                  onAdjust={adjustCard}
                  onOpenSimulator={(levers) => simulateFrom(message.whatIf!.assessment_id, levers)}
                  howOffered={guidedQuestions.includes(HOW_TO_GET_THERE)}
                />
              ) : message.whatIfTurn && !message.streaming ? (
                <WhatIfTurnCard
                  turn={turnWithoutRepeats(message.whatIfTurn, message.content)}
                  isLatest={message.id === lastReplyId}
                  busy={isLoading}
                  pendingChip={pendingChip}
                  onChip={sendChip}
                  onRetry={() => {
                    const question = questionBefore(message.id);
                    if (question) void sendMessage(question);
                  }}
                  onOpenRiskExplorer={() => {
                    setIsOpen(false);
                    onAction?.("open_risk_explorer");
                  }}
                />
              ) : null}
              {/* A result comes first: the text under it only adds to what the card says. */}
              {message.whatIf ? bubble : null}
            </div>
            );
          })}
          {!hasConversation && !starterChips.length ? (
            <StartCards
              context={pageContext}
              onAsk={(question) => void sendMessage(question)}
              onWhatIf={openSimulator}
            />
          ) : null}
          {showTypingDots ? <TypingDots /> : null}
          <div ref={endRef} />
          </div>
        </div>
        </div>

        {showNewResult || (pinned.length >= 2 && view !== "compare") ? (
          <div className="flex shrink-0 flex-wrap items-center justify-center gap-2 px-4 pt-2">
            {showNewResult ? (
              <button
                type="button"
                onClick={() => {
                  endRef.current?.scrollIntoView({ block: "end", behavior: "smooth" });
                  setShowNewResult(false);
                }}
                className="mb-2 inline-flex min-h-[44px] items-center gap-1.5 rounded-full bg-cyan-600 px-4 text-xs font-semibold text-white shadow-md hover:bg-cyan-700"
              >
                <span className="text-xs font-semibold">New result</span>
                <ArrowDown aria-hidden="true" className="h-3.5 w-3.5" />
              </button>
            ) : null}
            {pinned.length >= 2 && view !== "compare" ? <CompareDock count={pinned.length} onOpen={() => setView("compare")} /> : null}
          </div>
        ) : null}
        {view === "compare" && pinned.length >= 2 ? (
          <ComparePanel
            pinned={pinned}
            onClose={() => setView("chat")}
            onUnpin={(id) => togglePin(id)}
          />
        ) : null}

        <div className="shrink-0 border-t border-slate-100 bg-white px-4 pb-4 pt-3 sm:px-5">
          {!isLoading && starterChips.length ? (
            <div className="mb-2 grid gap-1.5">
              <p className="text-xs font-semibold text-slate-600">Try a what-if on your own score</p>
              <div className="flex flex-wrap gap-2" role="list" aria-label="What-if suggestions">
                {starterChips.map((chip) => (
                  <button
                    key={chip.message}
                    type="button"
                    role="listitem"
                    onClick={() => sendChip(chip)}
                    className="inline-flex min-h-[44px] items-center rounded-full border border-cyan-200 bg-white px-3 text-cyan-800 transition-colors hover:bg-cyan-50"
                  >
                    <span className="text-xs font-semibold">{chip.label}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : null}
          {!isLoading && !starterChips.length && guidedQuestions.length ? (
            <SuggestionRow questions={guidedQuestions} onAsk={(question) => void sendMessage(question)} />
          ) : null}

          <form
            onSubmit={(event) => {
              event.preventDefault();
              void sendMessage(input);
            }}
          >
            <div className="rounded-2xl border border-slate-200 bg-white p-1 transition focus-within:border-cyan-300 focus-within:ring-4 focus-within:ring-cyan-50">
              <textarea
                ref={inputRef}
                rows={1}
                value={input}
                maxLength={MAX_MESSAGE_CHARS}
                aria-label="Message the Virtual Care Navigator"
                placeholder="Ask about your heart health…"
                onChange={(event) => {
                  setInput(event.target.value);
                  autoGrow(event.target);
                }}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                    event.preventDefault();
                    void sendMessage(input);
                  }
                }}
                className="block max-h-[120px] min-h-[44px] w-full resize-none bg-transparent px-3 py-3 text-sm leading-5 text-slate-800 outline-none placeholder:text-slate-400"
              />
              <div className="flex items-center justify-between gap-2">
                {/* Always here, on every page and in every conversation; not next to emergency advice. */}
                {lastMessage?.urgent ? <span /> : (
                  <button
                    ref={tryButtonRef}
                    type="button"
                    disabled={isLoading}
                    onClick={openSimulator}
                    className="inline-flex min-h-[44px] items-center gap-2 rounded-xl bg-cyan-50 px-3 text-cyan-800 transition-colors hover:bg-cyan-100 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 disabled:opacity-50"
                  >
                    <SlidersHorizontal aria-hidden="true" className="h-4 w-4" />
                    <span className="text-sm font-semibold">Try a what-if</span>
                  </button>
                )}
                {isLoading ? (
                  <button
                    type="button"
                    aria-label="Stop the reply"
                    title="Stop the reply"
                    onClick={() => abortRef.current?.abort()}
                    className="mb-0.5 grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-slate-800 text-white transition hover:bg-slate-900"
                  >
                    <Square className="h-3.5 w-3.5 fill-current" />
                  </button>
                ) : (
                  <button
                    type="submit"
                    aria-label="Send message"
                    disabled={!input.trim()}
                    className={`mb-0.5 grid h-10 w-10 shrink-0 place-items-center rounded-xl transition-colors duration-200 ${
                      input.trim() ? "bg-cyan-600 text-white hover:bg-cyan-700" : "cursor-not-allowed bg-slate-100 text-slate-400"
                    }`}
                  >
                    <Send className="h-4 w-4" />
                  </button>
                )}
              </div>
            </div>
            <div className="mt-1.5 flex items-center justify-between px-1 text-[11px] text-slate-500">
              <span className="hidden sm:inline">Enter to send · Shift+Enter for a new line</span>
              {input.length >= COUNTER_FROM_CHARS ? (
                <span className={input.length >= MAX_MESSAGE_CHARS ? "font-semibold text-amber-700" : ""}>
                  {input.length}/{MAX_MESSAGE_CHARS}
                </span>
              ) : null}
            </div>
          </form>
        </div>
      </div>
      </div>
      {view === "simulator" ? (
        <LifestyleSimulator
          // A new or deleted check-in while it is open: load again and start from the newest one.
          key={String(latestAssessmentId ?? "")}
          userId={userId}
          draft={draft}
          onDraft={setDraft}
          viewingOlder={pageContext.assessment_status === "past"}
          busy={isLoading}
          onShow={showTuned}
          onAsk={askTuned}
          onOpenRiskExplorer={() => {
            setIsOpen(false);
            setView("chat");
            onAction?.("open_risk_explorer");
          }}
          onBack={() => setView("chat")}
        />
      ) : null}
    </section>
  );
}

/** A question already offered next to the message box is not offered on the card as well. */
function withoutSuggested(turn: ChatbotWhatIfTurn, suggested: string[]): ChatbotWhatIfTurn {
  return { ...turn, chips: turn.chips.filter((chip) => !suggested.includes(chip.message)) };
}

/** The reply usually states the notes already: the card shows only the ones it does not. */
function turnWithoutRepeats(turn: ChatbotWhatIfTurn, reply: string): ChatbotWhatIfTurn {
  return { ...turn, explanations: turn.explanations?.filter((line) => !reply.includes(line)) };
}

function ChatBubble({
  message,
  text,
  onRetry,
  retryDisabled,
  actions,
  onAction,
}: {
  message: ChatbotUiMessage;
  /** What to show of the reply; empty when a card already says all of it. */
  text: string;
  onRetry: (question: string) => void;
  retryDisabled: boolean;
  actions: { id: ChatAction; label: string }[];
  onAction: (action: ChatAction) => void;
}) {
  if (message.role === "user") {
    return (
      <div className="max-w-[85%] justify-self-end whitespace-pre-wrap break-words rounded-2xl rounded-tr-sm bg-cyan-600 px-4 py-2.5 text-sm leading-6 text-white">
        {message.content}
      </div>
    );
  }

  if (message.tone === "error") {
    return (
      <div className="max-w-[90%] justify-self-start rounded-2xl rounded-tl-sm border border-amber-200 bg-amber-50 px-4 py-3 text-sm leading-6 text-amber-900">
        <p>{message.content}</p>
        {message.retryOf ? (
          <button
            type="button"
            disabled={retryDisabled}
            onClick={() => onRetry(message.retryOf as string)}
            className="mt-2 inline-flex items-center gap-1.5 rounded-md border border-amber-300 bg-white px-2.5 py-1 text-xs font-semibold text-amber-800 transition hover:bg-amber-100 disabled:opacity-60"
          >
            <RotateCcw className="h-3 w-3" />
            Try again
          </button>
        ) : null}
      </div>
    );
  }

  if (message.urgent) {
    return (
      <div
        role="alert"
        className="flex max-w-[95%] items-start gap-3 justify-self-start break-words rounded-2xl rounded-tl-sm border-2 border-red-600 bg-red-50 px-4 py-3 text-sm leading-6 text-red-950"
      >
        <ShieldAlert aria-hidden="true" className="mt-0.5 h-5 w-5 shrink-0 text-red-700" />
        <div className="min-w-0">
          <ChatMarkdown text={message.content} />
        </div>
      </div>
    );
  }

  if (!text && !message.streaming && !message.sources?.length && !actions.length) return null;
  return (
    <div className="grid min-w-0 max-w-[90%] grid-cols-[minmax(0,1fr)] gap-2 justify-self-start">
      {text || message.streaming ? (
        <div className="break-words rounded-2xl rounded-tl-sm border border-slate-200/80 bg-slate-50 px-4 py-3 text-sm leading-6 text-slate-800 shadow-none">
          <ChatMarkdown text={text} />
          {message.streaming ? <span className="ml-0.5 inline-block h-4 w-1.5 animate-pulse rounded-sm bg-cyan-500 align-middle" aria-hidden="true" /> : null}
        </div>
      ) : null}
      {message.sources?.length ? <SourceChips sources={message.sources} /> : null}
      {actions.length ? (
        <div className="flex flex-wrap gap-2 pl-1">
          {actions.map((action) => (
            <button
              key={action.id}
              type="button"
              onClick={() => onAction(action.id)}
              className="inline-flex items-center gap-1.5 rounded-full bg-cyan-600 px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-cyan-700 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
            >
              {action.id === "new_reminder" ? <Plus aria-hidden="true" className="h-3.5 w-3.5" /> : null}
              {action.label}
              {action.id === "new_reminder" ? null : <ArrowRight aria-hidden="true" className="h-3.5 w-3.5" />}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function SourceChips({ sources }: { sources: ChatbotSource[] }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5 pl-1 text-xs text-slate-600">
      <span className="font-medium">Based on:</span>
      {sources.map((source) => {
        const label = (
          <>
            <BookOpen aria-hidden="true" className="h-3 w-3 shrink-0 text-cyan-600" />
            <span className="truncate">
              {source.name}
              {source.section ? <span className="text-slate-400"> · {source.section}</span> : null}
            </span>
          </>
        );
        const title = source.region ? `Issued by: ${source.region}` : undefined;
        const chip = "inline-flex max-w-full items-center gap-1 rounded-full border border-slate-200 bg-white px-2 py-0.5 text-slate-600";
        return source.url?.startsWith("https://") ? (
          <a key={source.name} href={source.url} target="_blank" rel="noopener noreferrer" title={title} className={`${chip} hover:border-cyan-300 hover:text-cyan-800`}>
            {label}
            <ExternalLink aria-hidden="true" className="h-3 w-3 shrink-0" />
            <span className="sr-only"> (opens the page in a new tab)</span>
          </a>
        ) : (
          <span key={source.name} title={title} className={chip}>
            {label}
          </span>
        );
      })}
    </div>
  );
}

function TypingDots() {
  return (
    <div className="justify-self-start rounded-2xl rounded-tl-sm border border-slate-200/80 bg-slate-50 px-4 py-3" role="status" aria-label="Navigator is typing">
      <style>
        {`
          @keyframes chatbot-dot-pulse {
            0%, 80%, 100% { opacity: 0.35; transform: translateY(0); }
            40% { opacity: 1; transform: translateY(-3px); }
          }
        `}
      </style>
      <div className="flex items-center gap-1.5">
        {[0, 120, 240].map((delay) => (
          <span
            key={delay}
            className="h-2 w-2 rounded-full bg-cyan-600 [animation:chatbot-dot-pulse_1.1s_ease-in-out_infinite]"
            style={{ animationDelay: `${delay}ms` }}
          />
        ))}
      </div>
    </div>
  );
}

function autoGrow(element: HTMLTextAreaElement) {
  element.style.height = "auto";
  element.style.height = `${Math.min(element.scrollHeight, 120)}px`;
}
