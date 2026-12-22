import type { ReactNode } from "react";
import { ArrowRight, ClipboardList, CloudOff, Leaf, MessageCircleQuestion, RotateCcw } from "lucide-react";
import type { ChatbotChip, ChatbotWhatIfTurn } from "../chatbotApi";
import { ChipButton } from "./WhatIfCard";
import { WhatIfExplanations } from "./WhatIfExplanations";
import { HABIT_NAMES } from "./whatIfText";

type WhatIfTurnCardProps = {
  turn: ChatbotWhatIfTurn;
  /** Chips and buttons only work on the latest reply. */
  isLatest: boolean;
  busy: boolean;
  pendingChip: string | null;
  onChip: (chip: ChatbotChip) => void;
  onRetry: () => void;
  onOpenRiskExplorer: () => void;
};

/**
 * What-if turns without a scored card: unscored habits (Healthy Habit Guide), a clarification, no current
 * assessment, scoring unavailable, or nothing to change. None of these ever shows a risk number.
 */
export function WhatIfTurnCard({ turn, isLatest, busy, pendingChip, onChip, onRetry, onOpenRiskExplorer }: WhatIfTurnCardProps) {
  const chips = isLatest ? turn.chips : [];
  const chipRow = chips.length ? (
    <div className="flex flex-wrap gap-2">
      {chips.map((chip) => (
        <ChipButton key={chip.message + chip.label} chip={chip} busy={busy} pending={pendingChip === chip.label} onClick={onChip} stack={chip.from_chip} />
      ))}
    </div>
  ) : null;
  const saltNote = turn.salt_substitute ? (
    <p className="rounded-xl bg-amber-50 px-3 py-2 text-xs font-semibold leading-5 text-amber-900">
      Salt substitutes are not recommended here; cutting down on salt and salty sauces is the safer way.
    </p>
  ) : null;

  if (turn.status === "unscored") {
    return (
      <article aria-label="Healthy Habit Guide" className="grid min-w-0 gap-3 rounded-2xl border border-teal-200 bg-teal-50/60 p-4">
        <p className="flex items-center gap-2 text-sm font-bold text-teal-900">
          <Leaf aria-hidden="true" className="h-4 w-4 shrink-0" />
          Healthy Habit Guide
        </p>
        <ul className="flex flex-wrap gap-1.5" aria-label="Habits you asked about">
          {turn.unscored.map((habit) => (
            <li key={habit} className="rounded-full bg-white px-3 py-1 text-xs font-semibold text-teal-800 ring-1 ring-teal-200">
              {HABIT_NAMES[habit] ?? habit}
            </li>
          ))}
        </ul>
        <p className="text-sm leading-6 text-teal-950">
          These habits aren't part of the 8-rule score, so they don't change your number, but they help your heart and can help you
          reach your blood pressure and weight goals.
        </p>
        {saltNote}
        {chips.length ? (
          <div className="grid gap-2 border-t border-teal-200/70 pt-3">
            <p className="flex items-center gap-1.5 text-xs font-semibold text-teal-900">
              See what changes your 10-year score <ArrowRight aria-hidden="true" className="h-3.5 w-3.5" />
            </p>
            {chipRow}
          </div>
        ) : null}
      </article>
    );
  }

  if (turn.notes.includes("high_reading")) return null; // the reply says what to do; there is nothing to try out
  if (turn.status === "clarify") {
    return (
      <article aria-label="Pick an option" className="grid min-w-0 gap-3 rounded-2xl border border-slate-200/80 bg-white p-4 shadow-sm">
        <p className="flex items-center gap-2 text-sm font-semibold text-slate-800">
          <MessageCircleQuestion aria-hidden="true" className="h-4 w-4 shrink-0 text-cyan-700" />
          {turn.notes.includes("offer") ? "Is this what you mean?" : turn.explanations?.length ? "This needs a different question" : "Pick an option to try"}
        </p>
        <WhatIfExplanations lines={turn.explanations} />
        {chipRow ?? <p className="text-xs text-slate-500">Ask again with a number, for example "What if I lose 5 kg?"</p>}
        {saltNote}
      </article>
    );
  }

  if (turn.status === "no_assessment") {
    const older = turn.notes.includes("older_score");
    return (
      <StatusCard icon={ClipboardList} title={older ? "Your latest result used an older score" : "Take your risk assessment first"}>
        <p>
          {older
            ? "Retake the assessment so what-if changes use the current score."
            : "What-if changes start from your own saved values, so I need a risk assessment first."}
        </p>
        {isLatest ? (
          <button
            type="button"
            onClick={onOpenRiskExplorer}
            className="inline-flex min-h-[44px] w-fit items-center gap-1.5 rounded-full bg-cyan-600 px-4 text-xs font-semibold text-white hover:bg-cyan-700"
          >
            <span className="text-xs font-semibold">Open Risk Explorer</span>
            <ArrowRight aria-hidden="true" className="h-3.5 w-3.5" />
          </button>
        ) : null}
      </StatusCard>
    );
  }

  if (turn.status === "unavailable") {
    return (
      <StatusCard icon={CloudOff} title="Estimate unavailable right now" muted>
        <p>Your risk estimate can't be worked out right now. Please try again in a few minutes.</p>
        {isLatest ? (
          <button
            type="button"
            disabled={busy}
            onClick={onRetry}
            className="inline-flex min-h-[44px] w-fit items-center gap-1.5 rounded-full border border-slate-300 bg-white px-4 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <RotateCcw aria-hidden="true" className="h-3.5 w-3.5" />
            <span className="text-xs font-semibold">Try again</span>
          </button>
        ) : null}
      </StatusCard>
    );
  }

  // no_change: e.g. already a non-smoker, or blood sugar managed with a doctor.
  if (!chips.length && !turn.salt_substitute && !turn.explanations?.length) return null;
  return (
    <article aria-label="No change" className="grid min-w-0 gap-3 rounded-2xl border border-slate-200/80 bg-white p-4 shadow-sm">
      <WhatIfExplanations lines={turn.explanations} />
      {chips.length ? (
        <p className="flex items-center gap-1.5 text-xs font-semibold text-slate-700">
          See what changes your 10-year score <ArrowRight aria-hidden="true" className="h-3.5 w-3.5" />
        </p>
      ) : null}
      {chipRow}
      {saltNote}
    </article>
  );
}

function StatusCard({
  icon: Icon,
  title,
  muted = false,
  children,
}: {
  icon: typeof ClipboardList;
  title: string;
  muted?: boolean;
  children: ReactNode;
}) {
  return (
    <article
      aria-label={title}
      className={`grid min-w-0 gap-2 rounded-2xl border p-4 text-sm leading-6 ${muted ? "border-slate-200 bg-slate-50 text-slate-600" : "border-cyan-100 bg-cyan-50/50 text-slate-700"}`}
    >
      <p className="flex items-center gap-2 font-semibold text-slate-800">
        <Icon aria-hidden="true" className="h-4 w-4 shrink-0 text-slate-500" />
        {title}
      </p>
      {children}
    </article>
  );
}
