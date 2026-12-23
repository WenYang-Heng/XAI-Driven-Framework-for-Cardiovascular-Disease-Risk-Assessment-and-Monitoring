import type { RefObject } from "react";
import { ArrowLeft } from "lucide-react";

type StepHeaderProps = {
  step: number;
  total?: number;
  title: string;
  onBack: () => void;
  backLabel: string;
  /** Focused when the step changes so screen-reader and keyboard users land on the new step. */
  headingRef?: RefObject<HTMLHeadingElement | null>;
};

const RADIUS = 18;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

export function StepHeader({ step, total = 3, title, onBack, backLabel, headingRef }: StepHeaderProps) {
  return (
    <div className="flex items-center justify-between gap-4">
      <div className="flex min-w-0 items-center gap-3">
        <button
          type="button"
          onClick={onBack}
          aria-label={backLabel}
          className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl border border-slate-200 bg-white text-slate-700 transition hover:border-cyan-200 hover:bg-cyan-50 focus:outline-none focus:ring-4 focus:ring-cyan-100"
        >
          <ArrowLeft aria-hidden="true" className="h-5 w-5" />
        </button>
        <h2
          ref={headingRef}
          tabIndex={-1}
          className="truncate text-2xl font-bold tracking-tight text-slate-950 focus:outline-none md:text-3xl"
        >
          {title}
        </h2>
      </div>

      <div className="flex shrink-0 items-center gap-3">
        <span className="hidden text-sm font-semibold text-slate-500 sm:inline">
          Step {step} of {total}
        </span>
        <svg
          viewBox="0 0 44 44"
          className="h-11 w-11 -rotate-90"
          role="img"
          aria-label={`Step ${step} of ${total}`}
        >
          <circle cx="22" cy="22" r={RADIUS} fill="none" strokeWidth="4" className="stroke-slate-200" />
          <circle
            cx="22"
            cy="22"
            r={RADIUS}
            fill="none"
            strokeWidth="4"
            strokeLinecap="round"
            strokeDasharray={CIRCUMFERENCE}
            strokeDashoffset={CIRCUMFERENCE * (1 - step / total)}
            className="stroke-cyan-600 transition-[stroke-dashoffset] duration-500"
          />
        </svg>
      </div>
    </div>
  );
}
