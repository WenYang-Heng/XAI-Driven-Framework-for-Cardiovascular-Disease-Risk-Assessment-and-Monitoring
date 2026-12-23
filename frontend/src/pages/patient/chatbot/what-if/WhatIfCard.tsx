import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { ChevronDown, Info, Loader2, Pin, PinOff, Plus, RotateCcw, TriangleAlert, X } from "lucide-react";
import type { ChatbotChip, ChatbotWhatIf, ChatbotWhatIfTurn, WhatIfLevers } from "../chatbotApi";
import { InlineControls } from "./InlineControls";
import { FACTORS, cardFactors } from "./factorValues";
import { sameLevers } from "./fineTune";
import { RiskComparison } from "./RiskComparison";
import { resultInsight, worthReaching } from "./simulationInsights";
import { useFineTune } from "./useFineTune";
import { useSteadyPlace } from "./useSteadyPlace";
import { WarningBanner, isDanger } from "./WarningBanner";
import { HABIT_NAMES, HOW_TO_GET_THERE, LEVER_NAMES, checkInDate, doctorNote, leverTitle, scenarioTitle, smallCrossingText } from "./whatIfText";

type WhatIfCardProps = {
  whatIf: ChatbotWhatIf;
  turn: ChatbotWhatIfTurn | null;
  /** Only the latest card can stack, remove or reset changes; older cards keep Pin. */
  isLatest: boolean;
  /** False when the card was scored on an assessment that is no longer the latest. */
  isCurrent: boolean;
  cleared: boolean;
  pinned: boolean;
  canPin: boolean;
  busy: boolean;
  pendingChip: string | null;
  onChip: (chip: ChatbotChip) => void;
  /** Leave this scenario: the next what-if starts from the current values. */
  onReset: () => void;
  onTogglePin: () => void;
  /** Pin an adjusted result (it has no message of its own). */
  onPinTuned: (whatIf: ChatbotWhatIf) => void;
  /** Signed-in patient, to load the saved values the controls start from. */
  userId?: string;
  /** Changes made on this card before the chat was closed. */
  resume?: WhatIfLevers;
  /** What the card shows now, so that follow-up questions are about it. `card` is null while it is worked out. */
  onAdjust: (original: ChatbotWhatIf, levers: WhatIfLevers, card: ChatbotWhatIf | null) => void;
  /** All factors, starting from these changes. */
  onOpenEditor: (levers: WhatIfLevers) => void;
  /** "How do I get there?" is already offered next to the message box. */
  howOffered?: boolean;
};

/**
 * A what-if result in the conversation: what was tried, both estimates, the difference, the one thing worth knowing and,
 * for one or two changes, a control for each. The rest opens on request, one part at a time. Warnings and what is needed to read the estimate are never behind a tap.
 * Every number is the server's (whole percentages, percentage points); nothing is calculated here.
 */
export function WhatIfCard(props: WhatIfCardProps) {
  const { turn, isLatest, isCurrent, cleared, pinned, canPin, busy, pendingChip } = props;
  const interactive = isLatest && isCurrent && !cleared;
  const [open, setOpen] = useState<"why" | "more" | null>(null);
  const [pinnedLevers, setPinnedLevers] = useState<WhatIfLevers | null>(null);
  const partId = useId();
  const articleRef = useRef<HTMLElement>(null);
  // Only the latest card can be adjusted; older ones show the figures they were given.
  const tune = useFineTune(props.whatIf, props.userId, interactive, undefined, interactive ? props.resume : undefined);
  const adjusted = interactive && tune.dirty;
  const whatIf = adjusted && tune.live ? tune.live : props.whatIf;
  // Fixed by the original result, so a change that was taken back can be tried again.
  const { factors, inline } = cardFactors(props.whatIf);
  // While a change is being scored (or could not be), the last result belongs to other values: nothing of it is shown.
  const failed = interactive && tune.failed;
  const pending = interactive && tune.pending;
  const known = !pending && !failed;
  const danger = isDanger(whatIf.warnings);
  const { controls, hold } = useSteadyPlace(known);
  const checkIn = whatIf.assessed_at ?? props.whatIf.assessed_at;

  const title = known ? scenarioTitle(whatIf) : Object.keys(tune.levers).map(leverTitle).join(" · ");
  const insight = resultInsight(whatIf);
  const reasons = whatIf.unchanged ?? [];
  // "It isn't harmless" must not wait behind a tap.
  const ignoredButWorse = whatIf.changes.some((change) => change.worse && change.effect === 0);
  const inView = [insight, ...(ignoredButWorse && !danger ? reasons : []), doctorNote(whatIf), ...whatIf.small_crossings.map(smallCrossingText)].filter(
    (line, index, lines): line is string => Boolean(line) && lines.indexOf(line) === index,
  );
  const why = [...(whatIf.moved ?? []), ...reasons].filter((line) => !insight?.includes(line) && !inView.includes(line));
  const unscored = turn?.unscored ?? [];

  const goal = worthReaching(whatIf);
  const { onAdjust, whatIf: original } = props;
  // The original keeps its own wording ("lose 2 kg", not "80 kg"): "also lose 3 kg" builds on that.
  const reported = !interactive ? null : tune.loadError || (tune.ready && !tune.dirty) ? original.levers : tune.ready ? tune.levers : null;
  useEffect(() => {
    if (reported) onAdjust(original, reported, known ? whatIf : null);
  }, [original, reported, known, whatIf, onAdjust]);
  const chips = turn?.chips ?? [];
  const how = goal && whatIf.changes.length + Number(whatIf.best_achievable_only) > 0 && !props.howOffered;
  const more = chips.filter((chip) => chip.message !== HOW_TO_GET_THERE && (chip.from_chip ? !danger : goal && whatIf.changes.length !== 1));
  const levers = tune.ready ? tune.levers : props.whatIf.levers;
  const pinnedNow = adjusted ? Boolean(pinnedLevers && sameLevers(pinnedLevers, tune.levers)) : pinned;
  const toggle = (part: typeof open) => () => setOpen((current) => (current === part ? null : part));

  return (
    <article ref={articleRef} aria-label="What-if result" className="grid min-w-0 overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-sm">
      {failed ? null : <WarningBanner warnings={whatIf.warnings} outdated={!known} />}

      <div className="grid gap-3 px-4 pb-3 pt-3">
        <div className="grid gap-0.5">
        <div className="flex items-start justify-between gap-2">
          <h3 className="min-w-0 text-sm font-bold leading-5 text-slate-900">
            {/* Each change stays on one line where it fits. */}
            {title.split(" · ").map((part, index) => (
              <span key={part}>
                {index ? " · " : ""}
                <span className="inline-block">{part}</span>
              </span>
            ))}
          </h3>
          {/* Pins what is shown: the card's own result, or the adjusted one. */}
          <button
            type="button"
            aria-pressed={pinnedNow}
            disabled={!known || (adjusted ? pinnedNow || !canPin : !pinned && !canPin)}
            title={pinnedNow ? (adjusted ? "Pinned" : "Unpin") : canPin ? "Pin to compare" : "You can pin up to 3 results"}
            onClick={() => {
              if (!adjusted) props.onTogglePin();
              else if (tune.live) {
                props.onPinTuned(tune.live);
                setPinnedLevers(tune.levers);
              }
            }}
            className={`-mb-3 -mr-2 -mt-3 inline-flex min-h-[44px] shrink-0 items-center gap-1 rounded-full px-3 transition ${pinnedNow ? "bg-cyan-600 text-white" : "text-slate-600 hover:bg-slate-100 disabled:opacity-40"}`}
          >
            {pinnedNow && !adjusted ? <PinOff aria-hidden="true" className="h-3.5 w-3.5" /> : <Pin aria-hidden="true" className="h-3.5 w-3.5" />}
            <span className="text-xs font-semibold">{pinnedNow ? "Pinned" : "Pin"}</span>
          </button>
        </div>
        <p className="text-xs leading-5 text-slate-500">
          Estimated 10-year chance of a heart attack or stroke{checkIn ? ` (check-in ${checkInDate(checkIn)})` : ""}
        </p>
        </div>

        <div aria-busy={pending}>
          <RiskComparison
            now={{ percentage: whatIf.baseline_percentage, label: whatIf.baseline_label }}
            next={known ? { percentage: whatIf.scenario_percentage, label: whatIf.scenario_label } : null}
            nextName={whatIf.best_achievable_only ? "Best possible" : "With changes"}
            status={failed ? "Can't be worked out right now" : "Calculating…"}
            changeText={whatIf.change_text}
            direction={whatIf.change_direction}
            neutral={danger}
          />
        </div>
        {failed ? (
          <button type="button" onClick={tune.retry} className="inline-flex min-h-[44px] items-center gap-1.5 justify-self-start rounded-full border border-slate-200 px-3 text-slate-700 hover:bg-slate-50">
            <RotateCcw aria-hidden="true" className="h-3.5 w-3.5" />
            <span className="text-xs font-semibold">Try again</span>
          </button>
        ) : (
          // Kept in place while calculating, so the controls below don't jump.
          <div className={`grid gap-1.5 text-sm leading-5 text-slate-700 empty:hidden ${known ? "" : "invisible"}`}>
            {inView.map((line) => (
              <p key={line}>{line}</p>
            ))}
            {whatIf.high_band_caveat ? <p className="text-xs leading-5 text-slate-600">This estimate may be less accurate at higher risk levels.</p> : null}
          </div>
        )}
        {interactive ? (
          <p className="sr-only" aria-live="polite">
            {failed
              ? "The estimate can't be worked out right now."
              : tune.live && !pending
                ? `Updated: ${whatIf.scenario_label} with these changes. ${whatIf.change_text}.${danger ? " Some numbers are outside a safe range." : ""}`
                : ""}
          </p>
        ) : null}

        {unscored.length ? (
          <p className="flex items-start gap-2 text-xs leading-5 text-teal-800">
            <Info aria-hidden="true" className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>
              {unscored.map((habit) => HABIT_NAMES[habit] ?? habit).join(", ")} {unscored.length === 1 ? "isn't" : "aren't"} part of this score, so
              {unscored.length === 1 ? " it doesn't" : " they don't"} change the number, but still help your heart.
            </span>
          </p>
        ) : null}
        {turn?.salt_substitute ? (
          <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs font-semibold leading-5 text-amber-900">
            Salt substitutes are not recommended here; cutting down on salt and salty sauces is the safer way.
          </p>
        ) : null}
        {cleared && isLatest ? <p className="text-xs text-slate-500">Scenario cleared. Your next what-if starts from your current values.</p> : null}
        {!isCurrent ? <p className="text-xs text-slate-500">From an earlier assessment. Ask again to use your latest values.</p> : null}

        {interactive && inline ? (
          <div ref={controls} data-inline-controls={factors.join(" ")} role="group" aria-label="Adjust this what-if" className="grid gap-1 border-t border-slate-100 pt-2">
            {tune.loadError ? (
              <p className="text-xs leading-5 text-slate-600">{tune.loadError} You can still ask in the chat.</p>
            ) : tune.ready && tune.baseline ? (
              <InlineControls
                factors={factors}
                baseline={tune.baseline}
                levers={tune.levers}
                setLever={(factor, spec) => {
                  hold();
                  tune.setLever(factor, spec);
                }}
              />
            ) : (
              // Same height as the controls, so nothing moves when the saved values arrive.
              factors.map((factor) => <span key={factor} className={`block rounded-full bg-slate-50 ${factor === "blood_pressure" ? "h-[92px]" : "h-11"}`} />)
            )}
          </div>
        ) : null}

        {adjusted && known && whatIf.warnings.length ? (
          // The warning itself is the card's first block; on a phone that can be above the screen while adjusting.
          <button
            type="button"
            onClick={() => articleRef.current?.scrollIntoView({ block: "start", behavior: "smooth" })}
            className={`flex min-h-[44px] items-center gap-2 rounded-lg px-3 text-left ${danger ? "bg-rose-50 text-rose-900" : "bg-amber-50 text-amber-900"}`}
          >
            <TriangleAlert aria-hidden="true" className="h-4 w-4 shrink-0" />
            <span className="text-xs font-semibold leading-5">
              <span className="sr-only">Warning: </span>
              {(whatIf.warnings.find((warning) => warning.severity === "danger") ?? whatIf.warnings[0]).title}
              <span className="font-normal"> · read more above</span>
            </span>
          </button>
        ) : null}

        <div className="flex flex-wrap items-center gap-y-1">
          {interactive && how ? (
            <button
              type="button"
              disabled={busy || !known}
              onClick={() => props.onChip({ label: HOW_TO_GET_THERE, message: HOW_TO_GET_THERE, from_chip: false })}
              className="mr-1 inline-flex min-h-[44px] items-center gap-1.5 rounded-full bg-cyan-700 px-3 text-white transition hover:bg-cyan-800 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {pendingChip === HOW_TO_GET_THERE ? <Loader2 aria-hidden="true" className="h-3.5 w-3.5 motion-safe:animate-spin" /> : null}
              <span className="text-xs font-semibold">{HOW_TO_GET_THERE}</span>
            </button>
          ) : null}
          {interactive && factors.length > 0 && !inline ? (
            <button
              type="button"
              disabled={busy}
              onClick={() => props.onOpenEditor(levers)}
              className="mr-1 inline-flex min-h-[44px] items-center rounded-full border border-cyan-200 px-3 text-cyan-800 hover:bg-cyan-50 disabled:opacity-50"
            >
              <span className="text-xs font-semibold">Adjust these changes</span>
            </button>
          ) : null}
          {known ? (
            <Toggle open={open === "why"} controls={`${partId}-why`} onClick={toggle("why")}>
              Why<span className="sr-only"> this changed</span>
            </Toggle>
          ) : null}
          {interactive ? (
            <Toggle open={open === "more"} controls={`${partId}-more`} onClick={toggle("more")}>
              More
            </Toggle>
          ) : null}
          {adjusted ? (
            <button type="button" onClick={tune.reset} className="inline-flex min-h-[44px] items-center rounded-full px-2 text-slate-600 hover:bg-slate-50 hover:text-slate-900">
              <span className="text-xs font-semibold">Reset</span>
            </button>
          ) : null}
        </div>
      </div>

      {open === "why" && known ? (
        <ul id={`${partId}-why`} className="grid gap-2 border-t border-slate-100 bg-slate-50 px-4 py-3 text-xs leading-5 text-slate-700">
          {why.map((line) => (
            <li key={line}>{line}</li>
          ))}
          {whatIf.changes.length > 1 ? (
            <li>
              On its own, each change makes this difference:
              <ul className="mt-1 grid gap-0.5">
                {whatIf.changes.map((change) => (
                  <li key={change.lever} className="flex justify-between gap-3">
                    <span>{leverTitle(change.lever)}</span>
                    <span className="text-right font-semibold tabular-nums">{change.change_text}</span>
                  </li>
                ))}
              </ul>
            </li>
          ) : null}
          <li>The score adds points for a few risk factors, each with a fixed cut-off. Only a change that crosses a cut-off moves it.</li>
          {whatIf.notes.includes("glucose_with_doctor") ? <li>With diagnosed diabetes, blood sugar is managed with your doctor.</li> : null}
          {!whatIf.best_achievable_only ? (
            <li>
              If every factor you can change were below its cut-off, your estimate would be <span className="font-semibold tabular-nums">{whatIf.best_label}</span>.
            </li>
          ) : null}
          {whatIf.high_band_caveat ? (
            <li>
              In the high-risk group used to test this score, the average predicted risk was about 34%, while about 24% had a heart attack or
              stroke. Your individual risk may differ.
            </li>
          ) : null}
          <li>{whatIf.disclaimer} Talk to a healthcare professional before changing any treatment.</li>
        </ul>
      ) : null}

      {open === "more" && interactive ? (
        <div id={`${partId}-more`} className="flex flex-wrap gap-2 border-t border-slate-100 bg-slate-50 px-4 py-3">
          {more.map((chip) => (
            <ChipButton key={chip.message + chip.label} chip={chip} busy={busy} pending={pendingChip === chip.label} onClick={props.onChip} stack={chip.from_chip} />
          ))}
          {tune.ready && factors.length > 1
            ? Object.keys(tune.levers).map((lever) => <RemoveButton key={lever} lever={lever} disabled={busy} onClick={() => tune.setLever(lever, null)} />)
            : null}
          {factors.length < FACTORS.length ? (
            <button type="button" disabled={busy} onClick={() => props.onOpenEditor(levers)} className="inline-flex min-h-[44px] items-center rounded-full border border-slate-200 bg-white px-3 text-slate-700 hover:bg-slate-50 disabled:opacity-40">
              <span className="text-xs font-semibold">Change other factors</span>
            </button>
          ) : null}
          <button
            type="button"
            disabled={busy}
            onClick={props.onReset}
            className="inline-flex min-h-[44px] items-center gap-1.5 rounded-full px-3 text-slate-600 hover:bg-slate-100 disabled:opacity-40"
          >
            <RotateCcw aria-hidden="true" className="h-3.5 w-3.5" />
            <span className="text-xs font-semibold">Start over</span>
          </button>
        </div>
      ) : null}
    </article>
  );
}

function Toggle({ open, controls, onClick, children }: { open: boolean; controls: string; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-expanded={open}
      aria-controls={open ? controls : undefined}
      onClick={onClick}
      className={`inline-flex min-h-[44px] items-center rounded-full px-2 transition-colors ${open ? "bg-slate-100 text-slate-900" : "text-slate-600 hover:bg-slate-50 hover:text-slate-900"}`}
    >
      <span className="inline-flex items-center gap-0.5 text-xs font-semibold">
        {children}
        <ChevronDown aria-hidden="true" className={`h-3.5 w-3.5 text-slate-400 motion-safe:transition ${open ? "rotate-180" : ""}`} />
      </span>
    </button>
  );
}

function RemoveButton({ lever, disabled, onClick }: { lever: string; disabled?: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      aria-label={`Remove the ${LEVER_NAMES[lever] ?? lever} change`}
      disabled={disabled}
      onClick={onClick}
      className="inline-flex min-h-[44px] items-center gap-1.5 rounded-full border border-slate-200 bg-white px-3 text-slate-700 hover:bg-slate-50 disabled:opacity-40"
    >
      <X aria-hidden="true" className="h-3.5 w-3.5" />
      <span className="text-xs font-semibold">{leverTitle(lever)}</span>
    </button>
  );
}

function ChipButton({
  chip,
  busy,
  pending,
  onClick,
  stack = false,
}: {
  chip: ChatbotChip;
  busy: boolean;
  pending: boolean;
  onClick: (chip: ChatbotChip) => void;
  stack?: boolean;
}) {
  const label = stack ? chip.label.replace(/^\+\s*/, "") : chip.label;
  return (
    <button
      type="button"
      disabled={busy}
      onClick={() => onClick(chip)}
      className={`inline-flex min-h-[44px] min-w-0 max-w-full items-center gap-1.5 rounded-full border px-3 text-left text-xs font-semibold transition disabled:cursor-not-allowed disabled:opacity-50 ${
        stack ? "border-cyan-200 bg-white text-cyan-800 hover:bg-cyan-50" : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
      }`}
    >
      {pending ? (
        <Loader2 aria-hidden="true" className="h-3.5 w-3.5 shrink-0 motion-safe:animate-spin" />
      ) : stack && chip.label.startsWith("+") ? (
        <Plus aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
      ) : null}
      <span className="min-w-0 break-words text-xs font-semibold leading-4">{label}</span>
    </button>
  );
}

export { ChipButton };
