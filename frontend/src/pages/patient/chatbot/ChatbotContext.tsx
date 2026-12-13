import { createContext, useCallback, useContext, useMemo, useState } from "react";
import type { ReactNode } from "react";
import type { ChatbotChip } from "./chatbotApi";

export type ChatbotPageContext = {
  page: string;
  [key: string]: unknown;
};

/** A page asking the chat to open, optionally with what-if chips to offer (e.g. Risk Explorer "Ask what if…"). */
export type ChatOpenRequest = { id: number; chips: ChatbotChip[] };

type ChatbotContextValue = {
  pageContext: ChatbotPageContext;
  setChatbotContext: (context: ChatbotPageContext) => void;
  openRequest: ChatOpenRequest | null;
  openChat: (chips?: ChatbotChip[]) => void;
};

const ChatbotContext = createContext<ChatbotContextValue | null>(null);

export function ChatbotContextProvider({ children }: { children: ReactNode }) {
  const [pageContext, setPageContext] = useState<ChatbotPageContext>({ page: "unknown" });
  const [openRequest, setOpenRequest] = useState<ChatOpenRequest | null>(null);
  const openChat = useCallback((chips: ChatbotChip[] = []) => setOpenRequest({ id: Date.now(), chips }), []);

  const value = useMemo(
    () => ({
      pageContext,
      setChatbotContext: setPageContext,
      openRequest,
      openChat,
    }),
    [pageContext, openRequest, openChat],
  );

  return <ChatbotContext.Provider value={value}>{children}</ChatbotContext.Provider>;
}

export function useChatbotContext() {
  const context = useContext(ChatbotContext);
  if (!context) {
    throw new Error("useChatbotContext must be used inside ChatbotContextProvider");
  }
  return context;
}

/** For pages that may render outside the provider (returns null instead of throwing). */
export function useOptionalChatbotContext() {
  return useContext(ChatbotContext);
}
