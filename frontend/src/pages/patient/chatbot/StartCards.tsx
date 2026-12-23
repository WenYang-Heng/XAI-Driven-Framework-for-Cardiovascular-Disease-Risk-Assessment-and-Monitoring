import { useEffect, useRef, useState } from "react";
import { ArrowRight, BookOpen, ChevronLeft, ClipboardList, SlidersHorizontal } from "lucide-react";
import type { ChatbotPageContext } from "./ChatbotContext";
import { LEARN_TOPICS, hasResult, resultStarters } from "./guidedQuestions";

type StartCardsProps = {
  context: ChatbotPageContext;
  onAsk: (question: string) => void;
  onWhatIf: () => void;
};

type List = "learn" | "results";

/** The first thing in an empty chat: who answers, and from what. */
export function GreetingCard({ text }: { text: string }) {
  return (
    <div className="rounded-2xl border border-cyan-200 bg-linear-to-b from-cyan-50 to-white p-4">
      <p className="text-[14.5px] leading-[1.55] text-slate-900">{text}</p>
      <p className="mt-2.5 inline-flex items-center gap-1.5 rounded-full border border-cyan-200 bg-white px-2.5 py-1 text-xs font-semibold leading-4 text-cyan-700">
        <BookOpen aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
        Malaysian &amp; international heart-health guidelines
      </p>
    </div>
  );
}

/**
 * Three ways into an empty chat. The first two open a short list in the same place: nothing is asked until a question is
 * chosen, and the text box stays free for the patient's own.
 */
export function StartCards({ context, onAsk, onWhatIf }: StartCardsProps) {
  const [list, setList] = useState<List | null>(null);
  const [cameFrom, setCameFrom] = useState<List | null>(null);
  const backRef = useRef<HTMLButtonElement>(null);
  const cardRefs = useRef<Partial<Record<List, HTMLButtonElement | null>>>({});

  // The pressed button is gone after each step: keep the keyboard where the reader is.
  useEffect(() => {
    if (list) backRef.current?.focus();
    else if (cameFrom) cardRefs.current[cameFrom]?.focus();
  }, [list, cameFrom]);

  const known = hasResult(context);
  if (list) {
    const title = list === "learn" ? "Learn about CVD" : "Understand my results";
    const items = list === "learn" ? LEARN_TOPICS : resultStarters(context).map((question) => ({ label: question, question }));
    return (
      <section aria-label={title} className="grid gap-2">
        <button
          ref={backRef}
          type="button"
          aria-label="Back to the three choices"
          onClick={() => {
            setCameFrom(list);
            setList(null);
          }}
          className="inline-flex min-h-[44px] items-center gap-1 justify-self-start rounded-full pr-3 text-slate-700 hover:bg-slate-100 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
        >
          <ChevronLeft aria-hidden="true" className="h-4 w-4" />
          <span className="text-sm font-bold">{title}</span>
        </button>
        <ul className="grid gap-2">
          {items.map((item) => (
            <li key={item.question}>
              <button
                type="button"
                onClick={() => onAsk(item.question)}
                className="flex min-h-[44px] w-full items-center justify-between gap-3 rounded-xl border border-cyan-200 bg-white px-4 py-2 text-left text-cyan-900 transition-colors hover:bg-cyan-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
              >
                <span className="text-sm font-medium leading-5">{item.label}</span>
                <ArrowRight aria-hidden="true" className="h-4 w-4 shrink-0 text-cyan-600" />
              </button>
            </li>
          ))}
        </ul>
      </section>
    );
  }

  const cards = [
    { key: "learn", icon: BookOpen, title: "Learn about CVD", text: "What it is, what raises risk, prevention", onClick: () => setList("learn") },
    {
      key: "results", icon: ClipboardList, title: "Understand my results",
      text: known ? "Your estimate and what drives it" : "First: how the risk assessment works", onClick: () => setList("results"),
    },
    { key: "what-if", icon: SlidersHorizontal, title: "Try a what-if", text: "How a change could move your estimate", onClick: onWhatIf },
  ];
  return (
    <section aria-label="Ways to start" className="grid gap-2.5">
      <h3 className="text-[13px] font-bold text-slate-600">What would you like to understand today?</h3>
      {cards.map(({ key, icon: Icon, title, text, onClick }) => (
        <button
          key={key}
          ref={(element) => {
            if (key !== "what-if") cardRefs.current[key as List] = element;
          }}
          type="button"
          onClick={onClick}
          className="flex w-full items-center gap-3 rounded-xl border border-slate-200 bg-white px-3.5 py-[13px] text-left shadow-[0_1px_2px_rgb(15_23_42/0.04)] transition hover:border-cyan-200 hover:bg-[#faffff] hover:shadow-[0_4px_12px_rgb(14_116_144/0.08)] motion-safe:hover:-translate-y-px focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
        >
          <span className="grid h-[38px] w-[38px] shrink-0 place-items-center rounded-[10px] bg-cyan-50 text-cyan-700">
            <Icon aria-hidden="true" className="h-4 w-4" />
          </span>
          <span className="min-w-0 flex-1">
            <span className="block text-[14.5px] font-semibold leading-5 text-slate-900">{title}</span>
            <span className="mt-0.5 block text-[12.5px] leading-4 text-slate-500">{text}</span>
          </span>
          <ArrowRight aria-hidden="true" className="h-4 w-4 shrink-0 text-slate-400" />
        </button>
      ))}
    </section>
  );
}
