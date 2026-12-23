import { MessageCircleQuestion, MessageSquarePlus, Pin, RotateCcw } from "lucide-react";
import type { ChatbotWhatIf } from "../chatbotApi";
import { FactorControls } from "./FactorControls";
import { FACTORS } from "./factorValues";
import { worthReaching } from "./simulationInsights";
import type { FineTune } from "./useFineTune";

type FineTunePanelProps = {
  tune: FineTune;
  /** The result being shown: decides whether it may be offered as a goal. */
  card: ChatbotWhatIf;
  busy: boolean;
  canPin: boolean;
  onPin: () => void;
  onAsk: () => void;
  /** The editor only: put the result in the conversation. */
  onShow?: () => void;
};

/** Every control, with what can be done with the result, in a hairline-divided panel inside the card. */
export function FineTunePanel({ tune, card, busy, canPin, onPin, onAsk, onShow }: FineTunePanelProps) {
  if (tune.loadError) {
    return <p className="border-t border-slate-100 px-4 py-3 text-xs leading-5 text-slate-600">{tune.loadError} You can still ask in the chat.</p>;
  }
  if (!tune.ready || !tune.baseline) {
    return <p className="border-t border-slate-100 px-4 py-3 text-xs text-slate-500">Loading your saved values…</p>;
  }

  const { levers } = tune;
  const hasChanges = Object.keys(levers).length > 0;
  const settled = !tune.pending && !tune.failed;
  const goal = worthReaching(card);

  return (
    <div className="border-t border-slate-100" aria-label="Fine-tune this scenario" role="group">
      <div className="divide-y divide-slate-100">
        <FactorControls factors={FACTORS} baseline={tune.baseline} levers={levers} setLever={tune.setLever} />
      </div>

      <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 px-4 py-3">
        {onShow ? (
          <button
            type="button"
            disabled={!hasChanges || !settled || busy}
            onClick={onShow}
            className="inline-flex min-h-[44px] items-center gap-1.5 rounded-full border border-cyan-200 px-3 text-cyan-800 hover:bg-cyan-50 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <MessageSquarePlus aria-hidden="true" className="h-3.5 w-3.5" />
            <span className="text-xs font-semibold">Show in chat</span>
          </button>
        ) : null}
        <button
          type="button"
          disabled={!hasChanges || !settled || !canPin}
          title={!canPin ? "You can pin up to 3 results" : undefined}
          onClick={onPin}
          className="inline-flex min-h-[44px] items-center gap-1.5 rounded-full border border-slate-200 px-3 text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <Pin aria-hidden="true" className="h-3.5 w-3.5" />
          <span className="text-xs font-semibold">Pin scenario</span>
        </button>
        <button
          type="button"
          disabled={!hasChanges || !settled || !goal || busy}
          title={goal ? undefined : "This scenario is unsafe or less healthy, so it isn't a goal to work towards."}
          onClick={onAsk}
          className="inline-flex min-h-[44px] items-center gap-1.5 rounded-full bg-cyan-600 px-3 text-white hover:bg-cyan-700 disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-500"
        >
          <MessageCircleQuestion aria-hidden="true" className="h-3.5 w-3.5" />
          <span className="text-xs font-semibold">Ask AI how to reach this</span>
        </button>
        <button
          type="button"
          disabled={!tune.dirty}
          onClick={tune.reset}
          className="inline-flex min-h-[44px] items-center gap-1.5 rounded-full px-3 text-slate-600 hover:bg-slate-100 disabled:opacity-40"
        >
          <RotateCcw aria-hidden="true" className="h-3.5 w-3.5" />
          <span className="text-xs font-semibold">Reset</span>
        </button>
      </div>
    </div>
  );
}
