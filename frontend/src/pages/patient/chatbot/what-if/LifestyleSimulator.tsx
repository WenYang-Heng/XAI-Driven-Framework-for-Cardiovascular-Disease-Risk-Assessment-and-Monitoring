import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { ArrowLeft, ChevronDown, Loader2, Lock, RotateCcw, Undo2 } from "lucide-react";
import type { ChatbotWhatIf, ChatbotWhatIfTurn, WhatIfLevers } from "../chatbotApi";
import type { WhatIfState } from "../chatbotStorage";
import { FactorContributions } from "./FactorContributions";
import { FactorControls } from "./FactorControls";
import { FACTORS, factorSummary, type Factor } from "./factorValues";
import { absoluteLevers, loadStart, type WhatIfStart } from "./fineTune";
import { RiskComparison } from "./RiskComparison";
import { resultInsight } from "./simulationInsights";
import { SimulatorActions } from "./SimulatorActions";
import { useFineTune } from "./useFineTune";
import { useSteadyPlace } from "./useSteadyPlace";
import { WarningBanner, isDanger } from "./WarningBanner";
import { WarningPointer } from "./WarningPointer";
import { WhatIfTurnCard } from "./WhatIfTurnCard";
import { HIGH_RISK_CAVEAT, LEVER_NAMES, checkInDate, doctorNote, leverTitle, smallCrossingText } from "./whatIfText";

type LifestyleSimulatorProps = {
  userId?: string;
  /** Changes to start with: made here before, or on a result in the chat. Dropped when they belong to an older check-in. */
  draft: WhatIfState | null;
  onDraft: (draft: WhatIfState) => void;
  /** An older check-in is open on the page; what-ifs still start from the newest. */
  viewingOlder: boolean;
  busy: boolean;
  onShow: (whatIf: ChatbotWhatIf) => void;
  onAsk: (levers: WhatIfLevers) => void;
  onOpenRiskExplorer: () => void;
  onBack: () => void;
};

type Loaded = WhatIfStart | { status: "loading" | "signed_out" | "unavailable" };

const statusTurn = (status: ChatbotWhatIfTurn["status"], notes: string[] = []): ChatbotWhatIfTurn => ({
  status, assessment_id: null, chips: [], unscored: [], salt_substitute: false, notes,
});

/**
 * The whole chat panel as a simulator: every changeable factor, the result, and what each change does by itself. The
 * conversation stays as it was behind it. No message and no AI: the numbers come from /simulate, and nothing is saved.
 */
export function LifestyleSimulator(props: LifestyleSimulatorProps) {
  const { userId, onBack } = props;
  const [loaded, setLoaded] = useState<Loaded>({ status: userId ? "loading" : "signed_out" });
  const [attempt, setAttempt] = useState(0);
  const panelRef = useRef<HTMLElement>(null);
  const backRef = useRef<HTMLButtonElement>(null);

  // On opening, and again when the loaded simulator replaces the button that had the focus.
  useEffect(() => {
    if (!panelRef.current?.contains(document.activeElement)) backRef.current?.focus();
  }, [loaded.status]);

  useEffect(() => {
    if (!userId) return;
    const controller = new AbortController();
    loadStart(userId, controller.signal)
      .then((start) => !controller.signal.aborted && setLoaded(start))
      .catch(() => !controller.signal.aborted && setLoaded({ status: "unavailable" }));
    return () => controller.abort();
  }, [userId, attempt]);

  const back = (
    <button
      ref={backRef}
      type="button"
      onClick={onBack}
      className="-ml-2 inline-flex min-h-[44px] items-center gap-1.5 rounded-full px-2 text-slate-700 hover:bg-slate-100 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
    >
      <ArrowLeft aria-hidden="true" className="h-4 w-4" />
      <span className="text-sm font-semibold">Back<span className="sr-only"> to the chat</span></span>
    </button>
  );

  return (
    <section
      ref={panelRef}
      role="region"
      aria-label="Lifestyle Simulator"
      tabIndex={-1}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.stopPropagation();
          onBack();
        }
      }}
      className="absolute inset-0 z-20 flex flex-col bg-white outline-none"
    >
      {loaded.status === "ready" ? (
        <Simulator {...props} start={loaded} back={back} />
      ) : (
        <>
          <Header back={back} />
          <div className="px-4 py-4" role="status">
            {loaded.status === "loading" ? (
              <p className="flex items-center gap-2 text-sm text-slate-600">
                <Loader2 aria-hidden="true" className="h-4 w-4 text-cyan-700 motion-safe:animate-spin" />
                Loading your saved values…
              </p>
            ) : loaded.status === "signed_out" ? (
              <p className="text-sm leading-6 text-slate-700">
                A what-if starts from your own check-in, so please sign in first. You can still ask general questions about heart health in the chat.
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
        </>
      )}
    </section>
  );
}

function Header({ back, onReset, canReset = false }: { back: ReactNode; onReset?: () => void; canReset?: boolean }) {
  return (
    <header className="grid shrink-0 grid-cols-[1fr_auto_1fr] items-center border-b border-slate-100 px-4 py-2">
      <div className="justify-self-start">{back}</div>
      <h2 className="text-base font-bold tracking-tight text-slate-900">Lifestyle Simulator</h2>
      {onReset ? (
        <button
          type="button"
          disabled={!canReset}
          onClick={onReset}
          className="-mr-2 inline-flex min-h-[44px] items-center gap-1.5 justify-self-end rounded-full px-2 text-slate-700 hover:bg-slate-100 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 disabled:opacity-40"
        >
          <RotateCcw aria-hidden="true" className="h-4 w-4" />
          <span className="text-sm font-semibold">Reset</span>
        </button>
      ) : null}
    </header>
  );
}

function Simulator({ start, back, draft, onDraft, viewingOlder, busy, onShow, onAsk }: LifestyleSimulatorProps & { start: Extract<WhatIfStart, { status: "ready" }>; back: ReactNode }) {
  const assessmentId = start.card.assessment_id;
  // Fixed for as long as the simulator is open; the draft itself changes with every tap.
  const [stale] = useState(() => Boolean(draft && draft.assessmentId !== assessmentId && Object.keys(draft.levers).length));
  const [preset] = useState(() => ({ baseline: start.baseline, levers: draft?.assessmentId === assessmentId ? absoluteLevers(draft.levers, start.baseline) : {} }));
  const tune = useFineTune(start.card, undefined, true, preset);
  const { levers } = tune;
  const summaries = FACTORS.map((factor) => ({ factor, ...factorSummary(factor, start.baseline, levers) }));
  const [open, setOpen] = useState<Factor | null>(() => (summaries.find((row) => row.changed) ?? summaries.find((row) => row.editable))?.factor ?? null);

  const shown = tune.live ?? start.card;
  const changed = Object.keys(levers).length > 0;
  // The last result belongs to other changes: until the new one arrives nothing of it is shown.
  const known = !tune.pending && !tune.failed;
  const { controls, hold } = useSteadyPlace(known);
  const topRef = useRef<HTMLDivElement>(null);
  const notes = [resultInsight(shown), doctorNote(shown), ...shown.small_crossings.map(smallCrossingText)].filter(Boolean);

  const keepDraft = useCallback(() => onDraft({ assessmentId, levers }), [assessmentId, levers, onDraft]);
  useEffect(keepDraft, [keepDraft]);

  return (
    <>
      <Header back={back} onReset={tune.reset} canReset={changed} />

      <div className="shrink-0 border-b border-slate-100 px-4 py-3">
        <div className="min-h-[98px]" aria-busy={tune.pending}>
          <RiskComparison
            now={{ percentage: shown.baseline_percentage, label: shown.baseline_label }}
            next={changed && known ? { percentage: shown.scenario_percentage, label: shown.scenario_label } : null}
            nextName="With changes"
            status={tune.failed ? "Can't be worked out right now" : tune.pending ? "Calculating…" : "Change something below"}
            changeText={shown.change_text}
            direction={shown.change_direction}
            neutral={isDanger(shown.warnings)}
          />
          {tune.failed ? (
            <button type="button" onClick={tune.retry} className="mt-1 inline-flex min-h-[44px] items-center gap-1.5 rounded-full border border-slate-200 px-3 text-slate-700 hover:bg-slate-50">
              <RotateCcw aria-hidden="true" className="h-3.5 w-3.5" />
              <span className="text-xs font-semibold">Try again</span>
            </button>
          ) : null}
        </div>
        <p className="text-xs leading-5 text-slate-600">
          Estimated 10-year chance of a heart attack or stroke{start.card.assessed_at ? ` (check-in ${checkInDate(start.card.assessed_at)})` : ""}.
          {shown.high_band_caveat ? ` ${HIGH_RISK_CAVEAT}` : ""}
        </p>
        <p className="sr-only" aria-live="polite">
          {tune.failed
            ? "The estimate can't be worked out right now."
            : tune.live && known
              ? `Updated: ${shown.scenario_label} with these changes. ${shown.change_text}.${isDanger(shown.warnings) ? " Some numbers are outside a safe range." : ""}`
              : ""}
        </p>
      </div>

      <div data-steady-scroll className="min-h-0 flex-1 overflow-y-auto overscroll-contain [overflow-anchor:none] [scrollbar-color:#cbd5e1_transparent] [scrollbar-width:thin]">
        <div ref={topRef}>
          {stale || viewingOlder ? (
            <p className="mx-4 mt-3 rounded-lg bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-900">
              {stale ? "You have a newer check-in, so the changes you tried before were cleared. " : ""}
              {viewingOlder ? "The page shows an older check-in. A what-if always starts from your newest one." : ""}
            </p>
          ) : null}
          {known ? <WarningBanner warnings={shown.warnings} isScenario={changed} /> : null}
        </div>

        <ul className="divide-y divide-slate-100 border-b border-slate-100">
          {summaries.map(({ factor, text, changed: isChanged, editable }) => (
            <li key={factor}>
              <div className="flex items-center pr-2">
                {editable ? (
                  <button
                    type="button"
                    aria-expanded={open === factor}
                    aria-controls={open === factor ? `simulator-${factor}` : undefined}
                    onClick={() => setOpen((current) => (current === factor ? null : factor))}
                    className="flex min-h-[48px] min-w-0 flex-1 items-center gap-2 px-4 text-left hover:bg-slate-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-inset focus-visible:ring-cyan-100"
                  >
                    <span className="shrink-0 text-sm font-semibold text-slate-900">{leverTitle(factor)}</span>
                    <span className={`min-w-0 flex-1 text-right text-sm leading-5 tabular-nums ${isChanged ? "font-semibold text-cyan-800" : "text-slate-600"}`}>{text}</span>
                    <ChevronDown aria-hidden="true" className={`h-4 w-4 shrink-0 text-slate-400 motion-safe:transition ${open === factor ? "rotate-180" : ""}`} />
                  </button>
                ) : (
                  <p className="flex min-h-[48px] min-w-0 flex-1 items-center gap-2 px-4">
                    <span className="shrink-0 text-sm font-semibold text-slate-900">{leverTitle(factor)}</span>
                    <span className="min-w-0 flex-1 text-right text-sm leading-5 text-slate-600">{text}</span>
                    <Lock aria-hidden="true" className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                  </p>
                )}
                {isChanged ? (
                  <button
                    type="button"
                    aria-label={`Undo the ${LEVER_NAMES[factor]} change`}
                    title="Undo"
                    onClick={(event) => {
                      // This button goes away with the change: keep the keyboard on its row.
                      event.currentTarget.parentElement?.querySelector("button")?.focus({ preventScroll: true });
                      hold();
                      tune.setLever(factor, null);
                    }}
                    className="grid h-11 w-11 shrink-0 place-items-center rounded-full text-slate-500 hover:bg-slate-100 hover:text-slate-900"
                  >
                    <Undo2 aria-hidden="true" className="h-4 w-4" />
                  </button>
                ) : null}
              </div>
              {open === factor ? (
                // The row already gives the name and the saved value.
                <div ref={controls} id={`simulator-${factor}`} className="bg-slate-50/60 pb-1 [&_[data-factor-title]]:hidden">
                  <FactorControls
                    factors={[factor]}
                    baseline={start.baseline}
                    levers={levers}
                    setLever={(name, spec) => {
                      hold();
                      tune.setLever(name, spec);
                    }}
                  />
                </div>
              ) : null}
            </li>
          ))}
        </ul>

        {changed && !tune.failed && tune.live ? (
          <div className={`grid gap-3 px-4 pt-3 ${known ? "" : "invisible"}`}>
            {notes.map((note) => (
              <p key={note} className="text-sm leading-5 text-slate-700">{note}</p>
            ))}
            <FactorContributions card={shown} />
          </div>
        ) : null}
        <p className="px-4 py-4 text-xs leading-5 text-slate-500">
          Only a preview: nothing is saved. {start.card.disclaimer} Talk to a healthcare professional before changing any treatment.
        </p>
      </div>

      {/* Always on screen: the full warning can be scrolled away while adjusting. */}
      {known && changed && shown.warnings.length ? (
        <div className="shrink-0 px-4 pt-2">
          <WarningPointer warnings={shown.warnings} onOpen={() => topRef.current?.scrollIntoView({ block: "start", behavior: "smooth" })} />
        </div>
      ) : null}
      <SimulatorActions card={shown} changed={changed} settled={known} busy={busy} onShow={() => tune.live && onShow(tune.live)} onAsk={() => onAsk(levers)} />
    </>
  );
}
