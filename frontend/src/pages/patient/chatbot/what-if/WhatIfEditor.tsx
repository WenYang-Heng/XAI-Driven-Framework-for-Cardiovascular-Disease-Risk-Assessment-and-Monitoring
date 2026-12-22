import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowRight, Loader2, RotateCcw, X } from "lucide-react";
import { RiskPill } from "../../risk-display";
import type { ChatbotWhatIf, ChatbotWhatIfTurn, WhatIfLevers } from "../chatbotApi";
import type { WhatIfState } from "../chatbotStorage";
import { FineTunePanel } from "./FineTunePanel";
import { loadStart, type WhatIfStart } from "./fineTune";
import { useFineTune } from "./useFineTune";
import { WarningBanner, isDanger } from "./WarningBanner";
import { WhatIfTurnCard } from "./WhatIfTurnCard";
import { LEVER_NAMES, MAX_PINNED, MOVES_IN_STEPS, checkInDate, leverTitle, smallCrossingText } from "./whatIfText";

type WhatIfEditorProps = {
  userId?: string;
  /** Changes made before the editor was closed; dropped when they belong to an older check-in. */
  draft: WhatIfState | null;
  onDraft: (draft: WhatIfState) => void;
  /** An older check-in is open on the page; what-ifs still start from the newest. */
  viewingOlder: boolean;
  pinnedCount: number;
  onPin: (whatIf: ChatbotWhatIf) => void;
  onShow: (whatIf: ChatbotWhatIf) => void;
  onAsk: (levers: WhatIfLevers) => void;
  onOpenRiskExplorer: () => void;
  onClose: () => void;
};

type Loaded = WhatIfStart | { status: "loading" | "signed_out" | "unavailable" };

const statusTurn = (status: ChatbotWhatIfTurn["status"], notes: string[] = []): ChatbotWhatIfTurn => ({
  status, assessment_id: null, chips: [], unscored: [], salt_substitute: false, notes,
});

/**
 * A what-if without typing: every control at once, starting from the newest check-in. Covers the conversation while it is
 * open. No chat message and no AI: the numbers come from /simulate, and nothing is saved.
 */
export function WhatIfEditor(props: WhatIfEditorProps) {
  const { userId, draft, onDraft, onClose } = props;
  const [loaded, setLoaded] = useState<Loaded>({ status: userId ? "loading" : "signed_out" });
  const [attempt, setAttempt] = useState(0);
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => closeRef.current?.focus(), []);

  useEffect(() => {
    if (!userId) return;
    const controller = new AbortController();
    loadStart(userId, controller.signal)
      .then((start) => !controller.signal.aborted && setLoaded(start))
      .catch(() => !controller.signal.aborted && setLoaded({ status: "unavailable" }));
    return () => controller.abort();
  }, [userId, attempt]);

  return (
    <section
      role="region"
      aria-label="Try a what-if"
      tabIndex={-1}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.stopPropagation();
          onClose();
        }
      }}
      className="absolute inset-0 z-10 overflow-y-auto overscroll-contain bg-white outline-none [scrollbar-color:#cbd5e1_transparent] [scrollbar-width:thin]"
    >
      <header className="flex items-start justify-between gap-2 px-4 pt-3">
        <div className="min-w-0">
          <h3 className="text-sm font-bold text-slate-900">Try a what-if</h3>
          <p className="text-xs leading-5 text-slate-600">
            {loaded.status === "ready"
              ? `From your ${loaded.card.assessed_at ? `check-in of ${checkInDate(loaded.card.assessed_at)}` : "newest check-in"}. Only a preview: nothing is saved.`
              : "See how a change could move your estimate."}
          </p>
        </div>
        <button
          ref={closeRef}
          type="button"
          aria-label="Close the what-if"
          onClick={onClose}
          className="grid h-[44px] w-[44px] shrink-0 place-items-center rounded-full text-slate-500 hover:bg-slate-100 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
        >
          <X aria-hidden="true" className="h-4 w-4" />
        </button>
      </header>

      {loaded.status === "ready" ? (
        <Editor {...props} start={loaded} draft={draft} onDraft={onDraft} />
      ) : (
        <div className="px-4 py-3" role="status">
          {loaded.status === "loading" ? (
            <p className="flex items-center gap-2 text-xs text-slate-500">
              <Loader2 aria-hidden="true" className="h-4 w-4 text-cyan-700 motion-safe:animate-spin" />
              Loading your saved values…
            </p>
          ) : loaded.status === "signed_out" ? (
            <p className="text-sm leading-6 text-slate-700">
              A what-if starts from your own check-in, so please sign in first. You can still ask general questions about heart health below.
            </p>
          ) : (
            <WhatIfTurnCard
              turn={loaded.status === "unavailable" ? statusTurn("unavailable") : statusTurn("no_assessment", loaded.status === "older_score" ? ["older_score"] : [])}
              isLatest
              busy={false}
              pendingChip={null}
              onChip={() => undefined}
              onRetry={() => {
                setLoaded({ status: "loading" });
                setAttempt((value) => value + 1);
              }}
              onOpenRiskExplorer={props.onOpenRiskExplorer}
            />
          )}
        </div>
      )}
    </section>
  );
}

function Editor({ start, draft, onDraft, viewingOlder, pinnedCount, onPin, onShow, onAsk }: WhatIfEditorProps & { start: Extract<WhatIfStart, { status: "ready" }> }) {
  const assessmentId = start.card.assessment_id;
  // Fixed for as long as the editor is open; the draft itself changes with every tap.
  const [stale] = useState(() => Boolean(draft && draft.assessmentId !== assessmentId && Object.keys(draft.levers).length));
  const [preset] = useState(() => ({ baseline: start.baseline, levers: draft?.assessmentId === assessmentId ? draft.levers : {} }));
  const tune = useFineTune(start.card, undefined, true, preset);
  const { levers } = tune;
  const shown = tune.live ?? start.card;
  const changed = Object.keys(levers);
  const danger = isDanger(shown.warnings);
  // The last result belongs to other changes: until the new one arrives no figure, band, reason or warning is shown for these.
  // What was there keeps its space, so the controls don't jump under the finger.
  const waiting = tune.pending || (tune.dirty && !tune.live && !tune.failed);
  const whenKnown = waiting ? "invisible" : "";

  const keepDraft = useCallback(() => onDraft({ assessmentId, levers }), [assessmentId, levers, onDraft]);
  useEffect(keepDraft, [keepDraft]);

  return (
    <>
      <div className="sticky top-0 z-10 border-b border-slate-100 bg-white">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2" aria-busy={tune.pending}>
          <span className="text-xs text-slate-500">
            Now <span className="text-base font-semibold tabular-nums text-slate-600">{shown.baseline_label}</span>
          </span>
          {tune.failed ? (
            <span className="inline-flex flex-wrap items-center gap-2 text-xs font-semibold text-slate-700" role="status">
              Can't be worked out right now
              <button type="button" onClick={tune.retry} className="inline-flex min-h-[44px] items-center gap-1.5 rounded-full border border-slate-200 px-3 hover:bg-slate-50">
                <RotateCcw aria-hidden="true" className="h-3.5 w-3.5" />
                <span className="text-xs font-semibold">Try again</span>
              </button>
            </span>
          ) : changed.length ? (
            <>
              <ArrowRight aria-hidden="true" className="h-4 w-4 shrink-0 text-slate-400" />
              <span className="text-xs text-slate-500">
                With these changes{" "}
                {waiting ? (
                  <span className="text-sm font-semibold leading-8 text-slate-700">Calculating…</span>
                ) : (
                  <span data-scenario-label className="text-2xl font-bold tabular-nums text-slate-950">{shown.scenario_label}</span>
                )}
              </span>
              <span className={whenKnown}><RiskPill level={shown.scenario_band} compact /></span>
              <span data-change-text className={`text-xs font-semibold tabular-nums text-slate-700 ${whenKnown}`}>{shown.change_text}</span>
            </>
          ) : (
            <>
              <RiskPill level={shown.baseline_band} compact />
              <span className="text-xs text-slate-600">Change something below to see the difference.</span>
            </>
          )}
        </div>
        {tune.failed ? null : (
          <WarningBanner warnings={shown.warnings} isScenario={changed.length > 0} outdated={waiting} />
        )}
      </div>
      <p className="sr-only" aria-live="polite">
        {tune.live && !tune.pending ? `Updated: ${shown.scenario_label} with these changes, ${shown.scenario_band} risk. ${shown.change_text}.` : ""}
      </p>

      {stale || viewingOlder ? (
        <p className="mx-4 mt-3 rounded-lg bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-900">
          {stale ? "You have a newer check-in, so the changes you tried before were cleared. " : ""}
          {viewingOlder ? "The page shows an older check-in. A what-if always starts from your newest one." : ""}
        </p>
      ) : null}

      {changed.length ? (
        <ul className="flex flex-wrap gap-1.5 px-4 pt-3" aria-label="Changes you are trying">
          {changed.map((lever) => {
            const change = waiting ? undefined : shown.changes.find((item) => item.lever === lever);
            const name = LEVER_NAMES[lever] ?? lever;
            return (
              <li key={lever} className="inline-flex min-w-0 max-w-full items-center rounded-full bg-cyan-50 pl-3 text-xs font-semibold text-cyan-800">
                <span className="min-w-0 truncate">{change ? `${change.label}: ${change.to_value}` : leverTitle(lever)}</span>
                <button
                  type="button"
                  aria-label={`Undo the ${name} change`}
                  onClick={(event) => {
                    // This button goes away with the change: keep the keyboard inside the editor.
                    event.currentTarget.closest("section")?.focus({ preventScroll: true });
                    tune.setLever(lever, null);
                  }}
                  className="grid h-[44px] w-9 shrink-0 place-items-center rounded-full text-cyan-700 hover:text-cyan-950"
                >
                  <X aria-hidden="true" className="h-3.5 w-3.5" />
                </button>
              </li>
            );
          })}
        </ul>
      ) : null}
      {tune.live ? (
        <div className={`grid gap-1.5 px-4 pt-2 text-xs leading-5 text-slate-600 ${whenKnown}`}>
          <p>{shown.natural_frequency} with these values would have a heart attack or stroke in the next 10 years.</p>
          {shown.change_direction === 0 ? <p>{MOVES_IN_STEPS}</p> : null}
          {shown.small_crossings.map((crossing) => (
            <p key={crossing.field}>{smallCrossingText(crossing)}</p>
          ))}
        </div>
      ) : null}

      <div className="mt-3">
        <FineTunePanel
          tune={tune}
          danger={danger}
          busy={false}
          canPin={pinnedCount < MAX_PINNED}
          onPin={() => tune.live && onPin(tune.live)}
          onAsk={() => onAsk(levers)}
          onShow={() => tune.live && onShow(tune.live)}
        />
      </div>
      <div className="grid gap-1.5 px-4 pb-4 text-[11px] leading-4 text-slate-500">
        <p role="status">{pinnedCount ? `${pinnedCount} of ${MAX_PINNED} pinned. ${pinnedCount === 1 ? "Pin another to compare them." : "Press Compare below to see them side by side."}` : ""}</p>
        <p>{start.card.disclaimer} Talk to a healthcare professional before changing any treatment.</p>
      </div>
    </>
  );
}
