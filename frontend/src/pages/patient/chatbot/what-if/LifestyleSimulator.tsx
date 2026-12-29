import { useCallback, useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { ArrowLeft, ChevronDown, Columns2, Info, Loader2, Lock, RotateCcw, Undo2, X } from "lucide-react";
import type { ChatbotWhatIf, ChatbotWhatIfTurn, WhatIfLevers } from "../chatbotApi";
import { FactorControls } from "./FactorControls";
import { factorSummary, factorsFor, type Factor } from "./factorValues";
import { NoPercentageError, OlderScoreError, absoluteLevers, isTehran, loadStart, type WhatIfStart } from "./fineTune";
import { RiskComparison } from "./RiskComparison";
import { ScenarioBreakdown, type BrokenDown } from "./ScenarioBreakdown";
import { compareScenarios, type ScenarioName, type SimulatorDraft } from "./scenarios";
import { resultInsight } from "./simulationInsights";
import { SimulatorActions } from "./SimulatorActions";
import { useFineTune } from "./useFineTune";
import { useSteadyPlace } from "./useSteadyPlace";
import { WarningBanner, isDanger, warningName } from "./WarningBanner";
import { WarningPointer } from "./WarningPointer";
import { WhatIfTurnCard } from "./WhatIfTurnCard";
import { HIGH_RISK_CAVEAT, LEVER_NAMES, chanceOf, checkInDate, doctorNote, leverTitle, smallCrossingText } from "./whatIfText";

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
      .catch((error: unknown) => !controller.signal.aborted && setLoaded({ status: error instanceof NoPercentageError ? "no_percentage" : error instanceof OlderScoreError ? "older_score" : "unavailable" }));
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
      className="absolute inset-0 z-20 flex flex-col bg-slate-50 outline-none"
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
            ) : loaded.status === "no_percentage" ? (
              <p className="text-sm leading-6 text-slate-700">
                Your newest check-in has no percentage, so there is no number to try changes on. Your result page explains why. Healthy habits still matter, and you can ask about them in the chat.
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
    <header className="grid shrink-0 grid-cols-[1fr_auto_1fr] items-center border-b border-slate-200 bg-white px-4 py-1 sm:py-2">
      <div className="justify-self-start">{back}</div>
      <h2 className="text-base font-bold tracking-tight text-slate-900">Lifestyle Simulator</h2>
      {onReset ? (
        <button
          type="button"
          disabled={!canReset}
          onClick={onReset}
          className="-mr-2 inline-flex min-h-[44px] items-center gap-1.5 justify-self-end rounded-full px-2 text-cyan-700 hover:bg-cyan-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 disabled:cursor-not-allowed disabled:text-slate-400 disabled:hover:bg-transparent"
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
  const rowsOf = (tried: WhatIfLevers) => factorsFor(baseline).map((factor) => ({ factor, ...factorSummary(factor, baseline, tried) }));
  const firstOf = (tried: WhatIfLevers) => (rowsOf(tried).find((row) => row.changed) ?? rowsOf(tried).find((row) => row.editable))?.factor;
  /** What is open to begin with: the first changed factor, or the first that can be changed. */
  const firstRow = (tried: WhatIfLevers) => [firstOf(tried) ?? []].flat();
  // Two filled-in scenarios (Compare in the chat, or coming back) are for reading first: the rows start closed.
  const [open, setOpen] = useState<Factor[]>(() =>
    mine?.b && Object.keys(presets.a.levers).length && Object.keys(presets.b.levers).length ? [] : firstRow(presets[active].levers),
  );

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
  const heroRef = useRef<HTMLDivElement>(null);
  const ids = useId();
  // What limits how the figure can be read stays in view; it never goes into the closed part.
  const notes = [doctorNote(shown), ...shown.small_crossings.map(smallCrossingText)].filter(Boolean);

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
  const removeB = () => {
    tunes.b.reset();
    setComparing(false);
    if (active === "b") edit("a", tunes.a.levers);
  };
  // The pressed button is gone after adding or removing: keep the keyboard in the same card.
  const wasComparing = useRef(comparing);
  useEffect(() => {
    if (wasComparing.current !== comparing) heroRef.current?.querySelector<HTMLButtonElement>(comparing ? '[role="tab"][aria-selected="true"]' : "[data-compare]")?.focus({ preventScroll: true });
    wasComparing.current = comparing;
  }, [comparing]);
  const onTabKey = (event: KeyboardEvent<HTMLButtonElement>) => {
    const next = { ArrowLeft: active === "a" ? "b" : "a", ArrowRight: active === "a" ? "b" : "a", Home: "a", End: "b" }[event.key] as ScenarioName | undefined;
    if (!next) return;
    event.preventDefault();
    if (next !== active) edit(next, tunes[next].levers);
    heroRef.current?.querySelector<HTMLButtonElement>(`[data-tab="${next}"]`)?.focus({ preventScroll: true });
  };

  // Until a new estimate arrives the last text keeps its space but can't be read, so the rows below don't jump.
  const bothKnown = resultOf("a").known && resultOf("b").known;
  const summary = compareScenarios(tunes.a.live, tunes.b.live);
  const untouched = (["a", "b"] as const).find((name) => !resultOf(name).changed);
  const takeaway = summary ?? (untouched ? `Change something in Scenario ${untouched.toUpperCase()} to compare the two.` : "The comparison shows once both estimates are ready.");
  const insight = tune.live ? resultInsight(shown) : null;
  const broken = (name: ScenarioName): BrokenDown => {
    const card = tunes[name].live;
    return { name: `Scenario ${name.toUpperCase()}`, card, insight: card && resultInsight(card), outdated: !resultOf(name).known };
  };

  const scenarioRow = (name: ScenarioName, label: string) => {
    const result = resultOf(name);
    return {
      name: label,
      estimate: result.scored ? { percentage: result.scored.scenario_percentage, label: result.scored.scenario_label } : null,
      status: result.status,
      changeText: result.shown.change_direction && !comparing ? `${result.shown.change_text} than now` : result.shown.change_text,
      direction: result.shown.change_direction,
      neutral: isDanger(result.shown.warnings),
      warning: comparing && result.scored ? warningName(result.scored) : undefined,
    };
  };

  const caption = (
    <p className={`text-[11px] leading-4 text-slate-600 ${comparing ? "mt-2" : "border-t border-slate-200 pt-1"}`}>
      Estimated 10-year chance of {chanceOf(startCard)}{startCard.assessed_at ? ` (check-in ${checkInDate(startCard.assessed_at)})` : ""}.
      {shown.high_band_caveat ? ` ${HIGH_RISK_CAVEAT}` : ""}
    </p>
  );
  // The first sentence is the result; the rest is what to make of it.
  const [, headline, advice] = /^(.*?\.)(?: (.*))?$/.exec(takeaway) ?? [null, takeaway, ""];

  return (
    <>
      <Header back={back} onReset={tune.reset} canReset={changed} />

      {/* Stays on screen while adjusting. When comparing, the rest of the card is the top of the list below, so it can scroll
          away; the same scrollbar space on both keeps the two halves in line. */}
      <div className="shrink-0 overflow-hidden px-3 pt-2 [scrollbar-gutter:stable] [scrollbar-width:thin] sm:px-4 sm:pt-3">
      <div ref={heroRef} data-hero className={`border border-slate-200 bg-white px-3 py-2 sm:py-3 ${comparing ? "rounded-t-2xl border-b-slate-100" : "rounded-2xl shadow-sm"}`}>
        {comparing ? (
          <div className="mb-2 flex items-center gap-2">
            <div role="tablist" aria-label="Scenario to change" className="grid min-w-0 flex-1 grid-cols-2 rounded-full bg-slate-100">
              {(["a", "b"] as const).map((name) => (
                <button
                  key={name}
                  type="button"
                  role="tab"
                  id={`${ids}-tab-${name}`}
                  data-tab={name}
                  aria-selected={active === name}
                  aria-controls={`${ids}-factors`}
                  tabIndex={active === name ? 0 : -1}
                  onKeyDown={onTabKey}
                  onClick={() => active !== name && edit(name, tunes[name].levers)}
                  className={`min-h-11 rounded-full px-2 transition-colors focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 ${active === name ? "bg-white text-cyan-900 shadow-sm ring-1 ring-cyan-600" : "text-slate-600 hover:text-slate-900"}`}
                >
                  <span className="text-sm font-semibold">Scenario {name.toUpperCase()}</span>
                </button>
              ))}
            </div>
            <button
              type="button"
              onClick={removeB}
              className="inline-flex min-h-11 shrink-0 items-center gap-1 rounded-full px-2 text-slate-600 hover:bg-slate-100 hover:text-slate-900 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
            >
              <X aria-hidden="true" className="h-3.5 w-3.5" />
              <span className="text-xs font-semibold">Remove B</span>
            </button>
          </div>
        ) : null}
        <div className={comparing ? "min-h-[112px] sm:min-h-[124px]" : "min-h-[84px] sm:min-h-[92px]"} aria-busy={tune.pending}>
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
        {comparing ? null : caption}
        {comparing ? null : (
          <button
            type="button"
            data-compare
            disabled={!changed || !known}
            onClick={addScenario}
            className="mt-1.5 inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 text-slate-700 transition hover:bg-slate-100 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 disabled:cursor-not-allowed disabled:text-slate-400 disabled:hover:bg-slate-50"
          >
            <Columns2 aria-hidden="true" className="h-4 w-4" />
            <span className="text-sm font-semibold">Compare another scenario</span>
          </button>
        )}
        <p className="sr-only" aria-live="polite">
          {tune.failed
            ? "The estimate can't be worked out right now."
            : tune.live && known
              ? `${letter ? `Scenario ${letter} updated` : "Updated"}: ${shown.scenario_label} with these changes. ${shown.change_text}.${isDanger(shown.warnings) ? " Some numbers are outside a safe range." : ""}`
              : ""}
        </p>
      </div>
      </div>

      <div ref={scrollRef} data-steady-scroll className="min-h-0 flex-1 overflow-y-auto px-3 pb-3 [scrollbar-gutter:stable] sm:px-4 overscroll-contain [overflow-anchor:none] [scrollbar-color:#cbd5e1_transparent] [scrollbar-width:thin]">
        <div className={`grid gap-2 ${comparing ? "pb-2" : "py-0.5 [&:not(:empty)]:py-2"}`}>
          {comparing ? (
            <div className="rounded-b-2xl border border-t-0 border-slate-200 bg-white px-3 pb-2.5 pt-2 shadow-sm">
              <p data-takeaway className="flex min-h-14 items-center rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs leading-5 text-slate-600">
                <span className={summary && !bothKnown ? "invisible" : ""}><strong className="font-bold text-slate-900">{headline}</strong>{advice ? ` ${advice}` : ""}</span>
              </p>
              <ScenarioBreakdown inCard scenarios={[broken("a"), broken("b")]} />
              {caption}
            </div>
          ) : null}
          {stale || viewingOlder ? (
            <p className="rounded-2xl bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-900">
              {stale ? "You have a newer check-in, so the changes you tried before were cleared. " : ""}
              {viewingOlder ? "The page shows an older check-in. A what-if always starts from your newest one." : ""}
            </p>
          ) : null}
          {known && shown.warnings.length ? <div className="overflow-hidden rounded-2xl"><WarningBanner warnings={shown.warnings} isScenario={changed} /></div> : null}
        </div>

        <div ref={controls} id={`${ids}-factors`} {...(comparing ? { role: "tabpanel", "aria-labelledby": `${ids}-tab-${active}` } : {})}>
        <ul className="grid gap-1.5 sm:gap-2">
          {rowsOf(levers).map(({ factor, text, value, changed: isChanged, editable }) => (
            <li key={factor} data-changed={isChanged || undefined} className={`overflow-hidden rounded-xl border ${isChanged ? "border-cyan-200 bg-white" : editable ? "border-slate-200 bg-white" : "border-slate-200 bg-slate-100"}`}>
              <div className={`flex items-center ${isChanged ? "pr-1" : ""}`}>
                {editable ? (
                  <button
                    type="button"
                    aria-expanded={open.includes(factor)}
                    aria-controls={open.includes(factor) ? `simulator-${factor}` : undefined}
                    onClick={() => setOpen((current) => (current.includes(factor) ? current.filter((item) => item !== factor) : [...current, factor]))}
                    className="flex min-h-[48px] min-w-0 flex-1 items-center gap-2 rounded-xl px-3.5 text-left hover:bg-slate-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-inset focus-visible:ring-cyan-100"
                  >
                    <span className="shrink-0 text-sm font-semibold text-slate-900">{leverTitle(factor)}</span>
                    {isChanged ? <span aria-hidden="true" data-dot className="h-[7px] w-[7px] shrink-0 rounded-full bg-cyan-700" /> : null}
                    <span className={`min-w-0 flex-1 text-right text-sm leading-5 tabular-nums ${isChanged ? "font-semibold text-cyan-700" : "text-slate-600"}`}>
                      {isChanged ? <><span aria-hidden="true">{value}</span><span className="sr-only">{text}</span></> : text}
                    </span>
                    <ChevronDown aria-hidden="true" className={`h-4 w-4 shrink-0 text-slate-400 motion-safe:transition ${open.includes(factor) ? "rotate-180" : ""}`} />
                  </button>
                ) : (
                  <p className="flex min-h-[48px] min-w-0 flex-1 items-center gap-2 px-3.5">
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
              {open.includes(factor) ? (
                // The row already gives the name and the saved value.
                <div id={`simulator-${factor}`} className="border-t border-slate-100 [&_[data-factor-title]]:hidden">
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
        </div>

        {tune.live && !tune.failed ? (
          <div className={`mt-2 grid gap-2 empty:hidden ${known ? "" : "invisible"}`}>
            {notes.map((note) => (
              <p key={note} className="px-1 text-xs leading-5 text-slate-700">{note}</p>
            ))}
            {!comparing && insight ? <p data-takeaway className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs leading-5 text-slate-700">{insight}</p> : null}
            {!comparing && shown.changes.length > 1 ? <ScenarioBreakdown scenarios={[{ card: shown }]} /> : null}
          </div>
        ) : null}
        {isTehran(baseline) ? (
          <p className="mt-2 rounded-2xl border border-teal-200 bg-teal-50/60 px-3 py-2.5 text-xs leading-5 text-teal-950">
            Weight, activity, diet and alcohol are not part of this estimate, so they can't be tried here. They still help your heart, and can improve your blood pressure, cholesterol and blood sugar.
          </p>
        ) : null}
        <p className="mt-2 flex items-start gap-2 rounded-2xl border border-slate-200 bg-white px-3 py-2.5 text-xs leading-5 text-slate-600">
          <Info aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
          <span>Only a preview: nothing is saved. {startCard.disclaimer} Talk to a healthcare professional before changing any treatment.</span>
        </p>
      </div>

      {/* Always on screen: the full warning can be scrolled away while adjusting. */}
      {known && changed && shown.warnings.length ? (
        <div className="shrink-0 px-3 pb-2 sm:px-4">
          <WarningPointer warnings={shown.warnings} onOpen={() => scrollRef.current?.scrollTo({ top: 0, behavior: "smooth" })} />
        </div>
      ) : null}
      <SimulatorActions card={shown} changed={changed} settled={known} busy={busy} name={letter} onShow={() => tune.live && onShow(tune.live)} onAsk={() => onAsk(levers)} />
    </>
  );
}
