/** Questions to press, wrapped so each one can be read in full. They are part of the conversation and scroll with it. */
export function SuggestedQuestions({ title, questions, onAsk }: { title?: string; questions: string[]; onAsk: (question: string) => void }) {
  return (
    <div className="grid gap-2.5">
      {title ? <h3 className="text-[13px] font-bold text-slate-600">{title}</h3> : null}
      <ul aria-label="Suggested questions" className="flex flex-wrap gap-2">
        {questions.map((question) => (
          <li key={question} className="max-w-full">
            <button
              type="button"
              onClick={() => onAsk(question)}
              // White with a cyan tint so they read as actions, distinct from the grey assistant bubbles.
              // The area to press is 44 px high; the chip itself is smaller.
              className="relative min-h-9 max-w-full rounded-[18px] border border-cyan-200 bg-white px-[13px] py-[7px] text-left text-cyan-700 after:absolute after:inset-x-0 after:-inset-y-[5px] transition-colors hover:border-cyan-300 hover:bg-cyan-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
            >
              {/* The size sits on a span: the global button rule beats Tailwind text classes on the button. */}
              <span className="block text-[13px] font-medium leading-5">{question}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
