import type { ChatbotWhatIf } from "../chatbotApi";
import { worthReaching } from "./simulationInsights";
import { HOW_TO_GET_THERE, SHOW_HOW_TO_GET_THERE } from "./whatIfText";

type SimulatorActionsProps = {
  card: ChatbotWhatIf;
  changed: boolean;
  /** False while the result belongs to other values, or could not be worked out: nothing can be done with it. */
  settled: boolean;
  busy: boolean;
  /** "A" or "B" while two scenarios are compared. */
  name?: string;
  onShow: () => void;
  onAsk: () => void;
};

/** What can be done with the result in the simulator. An unsafe or less healthy one can be shown, not asked about as a goal. */
export function SimulatorActions({ card, changed, settled, busy, name, onShow, onAsk }: SimulatorActionsProps) {
  const ready = changed && settled && !busy;
  const goal = worthReaching(card);
  return (
    <div className={`grid shrink-0 ${SHOW_HOW_TO_GET_THERE ? "grid-cols-2" : "grid-cols-1"} gap-2.5 border-t border-slate-200 bg-white px-4 pb-4 pt-3`}>
      <button
        type="button"
        disabled={!ready}
        onClick={onShow}
        className="min-h-[44px] rounded-full bg-cyan-700 px-4 text-white transition hover:bg-cyan-800 disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-500"
      >
        <span className="text-sm font-semibold">{name ? `Show ${name} in chat` : "Show in chat"}</span>
      </button>
      {SHOW_HOW_TO_GET_THERE ? (
      <button
        type="button"
        disabled={!ready || !goal}
        title={changed && !goal ? "This scenario is unsafe or less healthy, so it isn't a goal to work towards." : undefined}
        onClick={onAsk}
        className="min-h-[44px] rounded-full border border-cyan-200 px-4 text-cyan-800 transition hover:bg-cyan-50 disabled:cursor-not-allowed disabled:border-slate-200 disabled:text-slate-400"
      >
        <span className="text-sm font-semibold">{HOW_TO_GET_THERE}</span>
      </button>
      ) : null}
    </div>
  );
}
