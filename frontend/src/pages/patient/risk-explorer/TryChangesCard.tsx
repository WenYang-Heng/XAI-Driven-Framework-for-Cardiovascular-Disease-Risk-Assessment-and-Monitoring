import { MessageCircle } from "lucide-react";
import type { AssessmentHistoryItem } from "../assessment-history/AssessmentHistoryPage";
import { bpTargetFor, CARD_CUT_OFFS } from "../action-plan/targets";
import type { ChatbotChip } from "../chatbot/chatbotApi";
import { useOptionalChatbotContext } from "../chatbot/ChatbotContext";

/** What this patient could try, the same as the chat offers (server: tehran_what_if.chips). */
export function changesToTry(item: Pick<AssessmentHistoryItem, "smoking_status" | "diabetes_history" | "systolic_bp" | "total_cholesterol" | "fasting_glucose">): ChatbotChip[] {
  const target = bpTargetFor(item.diabetes_history ?? "no");
  const chips: ChatbotChip[] = [];
  if (item.smoking_status === "yes") chips.push({ label: "Quit smoking", message: "What if I quit smoking?", from_chip: true });
  if (Number(item.systolic_bp) >= target.systolic) chips.push({ label: `Reach my BP target (${target.label})`, message: "What if I reach my blood pressure target?", from_chip: true });
  if (Number(item.total_cholesterol) >= CARD_CUT_OFFS.cholesterol) chips.push({ label: "Cholesterol below 5.2 mmol/L", message: "What if my cholesterol drops below 5.2 mmol/L?", from_chip: true });
  if (Number(item.fasting_glucose) >= 100 && item.diabetes_history !== "yes") chips.push({ label: "Blood sugar in the normal range", message: "What if my blood sugar is normal?", from_chip: true });
  return chips;
}

/** The way from the result into the chat's what-ifs. Nothing is promised here: the Tehran model has no agreed best result. */
export function TryChangesCard({ item }: { item: AssessmentHistoryItem }) {
  const chat = useOptionalChatbotContext();
  const chips = changesToTry(item);
  if (!chat || !chips.length) return null;
  return (
    <section aria-label="Try a change" className="grid gap-4 rounded-[24px] border border-cyan-100 bg-cyan-50/50 p-5 sm:flex sm:items-center sm:justify-between">
      <div className="min-w-0 text-sm leading-6">
        <p className="font-semibold text-slate-900">See what a change could do</p>
        <p className="text-slate-600">{item.smoking_status === "yes" ? "Try quitting smoking or a lower reading" : "Try a lower reading"} and see how your estimate moves. Nothing is saved.</p>
      </div>
      <button
        type="button"
        onClick={() => chat.openChat(chips)}
        className="inline-flex min-h-[44px] shrink-0 items-center justify-center gap-2 rounded-full bg-cyan-600 px-5 text-white transition hover:bg-cyan-700 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
      >
        <MessageCircle aria-hidden="true" className="h-4 w-4" />
        <span className="text-sm font-semibold">Ask what if…</span>
      </button>
    </section>
  );
}
