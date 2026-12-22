import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";

/** Questions to press, in one row that slides: swipe, mouse wheel, or the arrows, which only show when there is more that way. */
export function SuggestionRow({ questions, onAsk }: { questions: string[]; onAsk: (question: string) => void }) {
  const rowRef = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState({ left: false, right: false });

  useEffect(() => {
    const row = rowRef.current;
    if (!row) return;
    const update = () => setMore({ left: row.scrollLeft > 4, right: row.scrollLeft < row.scrollWidth - row.clientWidth - 4 });
    row.scrollLeft = 0;
    update();
    row.addEventListener("scroll", update, { passive: true });
    const resized = new ResizeObserver(update);
    resized.observe(row);
    return () => {
      row.removeEventListener("scroll", update);
      resized.disconnect();
    };
  }, [questions.join("|")]);

  const slide = (direction: 1 | -1) => rowRef.current?.scrollBy({ left: direction * rowRef.current.clientWidth * 0.7, behavior: "smooth" });

  return (
    <div className="relative mb-2">
      <div
        ref={rowRef}
        role="list"
        aria-label="Suggested questions"
        onWheel={(event) => {
          if (Math.abs(event.deltaY) > Math.abs(event.deltaX)) event.currentTarget.scrollLeft += event.deltaY;
        }}
        className="-mx-1 flex items-center gap-2 overflow-x-auto overscroll-contain px-1 py-1 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
      >
        {questions.map((question) => (
          <button
            key={question}
            type="button"
            role="listitem"
            onClick={() => onAsk(question)}
            // White with a cyan tint so they read as actions, distinct from the grey assistant bubbles.
            className="min-h-11 shrink-0 cursor-pointer whitespace-nowrap rounded-full border border-cyan-200 bg-white px-4 text-cyan-800 transition-colors hover:border-cyan-300 hover:bg-cyan-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-cyan-200"
          >
            {/* The size sits on a span: the global button rule beats Tailwind text classes on the button. */}
            <span className="block text-sm font-medium">{question}</span>
          </button>
        ))}
      </div>
      {more.left ? <Arrow side="left" onClick={() => slide(-1)} /> : null}
      {more.right ? <Arrow side="right" onClick={() => slide(1)} /> : null}
    </div>
  );
}

function Arrow({ side, onClick }: { side: "left" | "right"; onClick: () => void }) {
  const Icon = side === "left" ? ChevronLeft : ChevronRight;
  return (
    <div
      className={`pointer-events-none absolute inset-y-0 flex w-16 items-center from-white via-white/90 to-transparent ${
        side === "left" ? "-left-1 justify-start bg-linear-to-r" : "-right-1 justify-end bg-linear-to-l"
      }`}
    >
      <button
        type="button"
        aria-label={side === "left" ? "Earlier suggestions" : "More suggestions"}
        onClick={onClick}
        className="pointer-events-auto grid h-9 w-9 place-items-center rounded-full border border-slate-200 bg-white text-slate-700 shadow-sm transition hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-cyan-200"
      >
        <Icon aria-hidden="true" className="h-4 w-4" />
      </button>
    </div>
  );
}
