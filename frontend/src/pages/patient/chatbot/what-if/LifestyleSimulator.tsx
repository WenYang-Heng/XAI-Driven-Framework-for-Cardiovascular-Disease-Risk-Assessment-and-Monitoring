import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { ArrowLeft, ChevronDown, Columns2, Loader2, Lock, RotateCcw, Undo2 } from "lucide-react";
import type { ChatbotWhatIf, ChatbotWhatIfTurn, WhatIfLevers } from "../chatbotApi";
import { FactorContributions } from "./FactorContributions";
import { FactorControls } from "./FactorControls";
import { FACTORS, factorSummary, type Factor } from "./factorValues";
import { absoluteLevers, loadStart, type WhatIfStart } from "./fineTune";
import { RiskComparison } from "./RiskComparison";
import { ScenarioTable } from "./ScenarioTable";
import type { ScenarioName, SimulatorDraft } from "./scenarios";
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
  draft: SimulatorDraft | null;
  onDraft: (draft: SimulatorDraft) => void;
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
  const { baseline, card: startCard } = start;
  const assessmentId = startCard.assessment_id;
  // Fixed for as long as the simulator is open; the draft itself changes with every tap.
  const [mine] = useState(() => (draft?.assessmentId === assessmentId ? draft : null));
  const [stale] = useState(() => Boolean(draft && !mine && [draft.a, draft.b ?? {}].some((levers) => Object.keys(levers).length)));
  const [presets] = useState(() => ({ a: { baseline, levers: absoluteLevers(mine?.a ?? {}, baseline) }, b: { baseline, levers: absoluteLevers(mine?.b ?? {}, baseline) } }));
  // Each scenario has its own changes and its own result, so editing one can't touch the other and switching asks nothing.
  const tunes = { a: useFineTune(startCard, undefined, true, presets.a), b: useFineTune(startCard, undefined, true, presets.b) };
  const [comparing, setComparing] = useState(Boolean(mine?.b));
  const [active, setActive] = useState<ScenarioName>(mine?.b ? mine.active : "a");

  const tune = tunes[active];
  const { levers } = tune;
  const rowsOf = (tried: WhatIfLevers) => FACTORS.map((factor) => ({ factor, ...factorSummary(factor, baseline, tried) }));
  const firstRow = (tried: WhatIfLevers) => (rowsOf(tried).find((row) => row.changed) ?? rowsOf(tried).find((row) => row.editable))?.factor ?? null;
  // Two filled-in scenarios (Compare in the chat, or coming back) are for reading first: the rows start closed.
  const [reading, setReading] = useState(() => Boolean(mine?.b) && Object.keys(presets.a.levers).length > 0 && Object.keys(presets.b.levers).length > 0);
  const [open, setOpen] = useState<Factor | null>(() => (reading ? null : firstRow(presets[active].levers)));

  // The last result belongs to other changes: until the new one arrives nothing of it is shown.
  const resultOf = (name: ScenarioName) => {
    const { live, pending, failed } = tunes[name];
    const changed = Object.keys(tunes[name].levers).length > 0;
    const known = !pending && !failed;
    return { shown: live ?? startCard, changed, known, scored: changed && known ? live : null, status: failed ? "Can't be worked out right now" : pending ? "Calculating…" : "Change something below" };
  };
  const { shown, changed, known } = resultOf(active);
  const letter = comparing ? active.toUpperCase() : undefined;
  const { controls, hold } = useSteadyPlace(known);
  const scrollRef = useRef<HTMLDivElement>(null);
  const switchRef = useRef<HTMLDivElement>(null);
  const notes = [resultInsight(shown), doctorNote(shown), ...shown.small_crossings.map(smallCrossingText)].filter(Boolean);

  const [a, b] = [tunes.a.levers, comparing ? tunes.b.levers : null];
  const keepDraft = useCallback(() => onDraft({ assessmentId, a, b, active }), [assessmentId, a, b, active, onDraft]);
  useEffect(keepDraft, [keepDraft]);

  const edit = (name: ScenarioName, tried: WhatIfLevers) => {
    setActive(name);
    setOpen(firstRow(tried));
    scrollRef.current?.scrollTo({ top: 0 });
  };
  const addScenario = () => {
    setComparing(true);
    edit("b", tunes.b.levers);
  };
  // The one that stays is Scenario A from then on.
  const removeActive = () => {
    const rest = active === "a" ? tunes.b.levers : tunes.a.levers;
    if (active === "a") tunes.a.replace(rest);
    tunes.b.reset();
    setComparing(false);
    edit("a", rest);
  };
  const compareRef = useRef<HTMLDivElement>(null);
  const bothScored = Boolean(resultOf("a").scored && resultOf("b").scored);
  useEffect(() => {
    if (!reading || !bothScored) return;
    setReading(false);
    const scroller = scrollRef.current;
    if (scroller && compareRef.current) scroller.scrollTop += compareRef.current.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
  }, [reading, bothScored]);
  // The pressed button is gone after adding or removing: keep the keyboard on the choice of scenario.
  const wasComparing = useRef(comparing);
  useEffect(() => {
    if (wasComparing.current !== comparing) switchRef.current?.querySelector<HTMLButtonElement>(comparing ? 'button[aria-pressed="true"]' : "button")?.focus({ preventScroll: true });
    wasComparing.current = comparing;
  }, [comparing]);

  const scenarioRow = (name: ScenarioName, label: string) => {
    const result = resultOf(name);
    return {
      name: label,
      estimate: result.scored ? { percentage: result.scored.scenario_percentage, label: result.scored.scenario_label } : null,
      status: result.status,
      changeText: result.shown.change_text,
      direction: result.shown.change_direction,
      neutral: isDanger(result.shown.warnings),
    };
  };

  return (
    <>
      <Header back={back} onReset={tune.reset} canReset={changed} />

      <div className="shrink-0 border-b border-slate-100 px-4 pb-2.5 pt-2">
        <div ref={switchRef} className="pb-2">
          {comparing ? (
            <div role="group" aria-label="Scenario to change" className="grid grid-cols-2 rounded-full bg-slate-100">
              {(["a", "b"] as const).map((name) => (
                <button
                  key={name}
                  type="button"
                  aria-pressed={active === name}
                  onClick={() => active !== name && edit(name, tunes[name].levers)}
                  className={`min-h-11 rounded-full px-3 transition-colors focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 ${active === name ? "bg-white text-slate-900 shadow-sm ring-1 ring-slate-200" : "text-slate-600 hover:text-slate-900"}`}
                >
                  <span className="text-sm font-semibold">Scenario {name.toUpperCase()}</span>
                </button>
              ))}
            </div>
          ) : (
            <button
              type="button"
              disabled={!changed || !known}
              onClick={addScenario}
              className="inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-full border border-cyan-200 px-3 text-cyan-800 transition hover:bg-cyan-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 disabled:cursor-not-allowed disabled:border-slate-200 disabled:text-slate-500"
            >
              <Columns2 aria-hidden="true" className="h-4 w-4" />
              <span className="text-sm font-semibold">Compare another scenario</span>
            </button>
          )}
        </div>
        <div className={comparing ? "min-h-[130px]" : "min-h-[98px]"} aria-busy={tune.pending}>
          <RiskComparison
            now={{ percentage: startCard.baseline_percentage, label: startCard.baseline_label }}
            scenarios={comparing ? [scenarioRow("a", "Scenario A"), scenarioRow("b", "Scenario B")] : [scenarioRow("a", "With changes")]}
            active={comparing && active === "b" ? 1 : 0}
          />
          {tune.failed ? (
            <button type="button" onClick={tune.retry} className="mt-1 inline-flex min-h-[44px] items-center gap-1.5 rounded-full border border-slate-200 px-3 text-slate-700 hover:bg-slate-50">
              <RotateCcw aria-hidden="true" className="h-3.5 w-3.5" />
              <span className="text-xs font-semibold">Try again</span>
            </button>
          ) : null}
        </div>
        <p className="text-[11px] leading-4 text-slate-600">
          Estimated 10-year chance of a heart attack or stroke{startCard.assessed_at ? ` (check-in ${checkInDate(startCard.assessed_at)})` : ""}.
          {shown.high_band_caveat ? ` ${HIGH_RISK_CAVEAT}` : ""}
        </p>
        <p className="sr-only" aria-live="polite">
          {tune.failed
            ? "The estimate can't be worked out right now."
            : tune.live && known
              ? `${letter ? `Scenario ${letter} updated` : "Updated"}: ${shown.scenario_label} with these changes. ${shown.change_text}.${isDanger(shown.warnings) ? " Some numbers are outside a safe range." : ""}`
              : ""}
        </p>
      </div>

      <div ref={scrollRef} data-steady-scroll className="min-h-0 flex-1 overflow-y-auto overscroll-contain [overflow-anchor:none] [scrollbar-color:#cbd5e1_transparent] [scrollbar-width:thin]">
        <div>
          {stale || viewingOlder ? (
            <p className="mx-4 mt-3 rounded-lg bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-900">
              {stale ? "You have a newer check-in, so the changes you tried before were cleared. " : ""}
              {viewingOlder ? "The page shows an older check-in. A what-if always starts from your newest one." : ""}
            </p>
          ) : null}
          {known ? <WarningBanner warnings={shown.warnings} isScenario={changed} /> : null}
        </div>

        <ul className="divide-y divide-slate-100 border-b border-slate-100">
          {rowsOf(levers).map(({ factor, text, changed: isChanged, editable }) => (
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
                    baseline={baseline}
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

        {comparing ? (
          <div ref={compareRef} className="grid gap-1 px-4 pt-3">
            <ScenarioTable a={resultOf("a").scored} b={resultOf("b").scored} />
            <button type="button" onClick={removeActive} className="-ml-2 min-h-11 justify-self-start rounded-full px-2 text-slate-600 hover:bg-slate-100 hover:text-slate-900">
              <span className="text-xs font-semibold">Remove Scenario {letter}</span>
            </button>
          </div>
        ) : null}
        {changed && !tune.failed && tune.live ? (
          <div className={`grid gap-3 px-4 pt-3 ${known ? "" : "invisible"}`}>
            {notes.map((note) => (
              <p key={note} className="text-sm leading-5 text-slate-700">{note}</p>
            ))}
            <FactorContributions card={shown} scenario={letter} />
          </div>
        ) : null}
        <p className="px-4 py-4 text-xs leading-5 text-slate-500">
          Only a preview: nothing is saved. {startCard.disclaimer} Talk to a healthcare professional before changing any treatment.
        </p>
      </div>

      {/* Always on screen: the full warning can be scrolled away while adjusting. */}
      {known && changed && shown.warnings.length ? (
        <div className="shrink-0 px-4 pt-2">
          <WarningPointer warnings={shown.warnings} onOpen={() => scrollRef.current?.scrollTo({ top: 0, behavior: "smooth" })} />
        </div>
      ) : null}
      <SimulatorActions card={shown} changed={changed} settled={known} busy={busy} name={letter} onShow={() => tune.live && onShow(tune.live)} onAsk={() => onAsk(levers)} />
    </>
  );
}
