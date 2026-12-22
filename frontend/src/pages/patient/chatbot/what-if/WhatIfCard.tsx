import { useState, type ReactNode } from "react";
import { ArrowRight, ChevronDown, Info, Loader2, OctagonAlert, Pin, PinOff, Plus, RotateCcw, SlidersHorizontal, TriangleAlert, X } from "lucide-react";
import { RiskPill } from "../../risk-display";
import type { ChatbotChip, ChatbotWhatIf, ChatbotWhatIfTurn, WhatIfLevers } from "../chatbotApi";
import { FineTunePanel } from "./FineTunePanel";
import { PeopleGrid } from "./PeopleGrid";
import { useFineTune } from "./useFineTune";
import { WhatIfExplanations } from "./WhatIfExplanations";
import { DOCTOR_NAMES, HABIT_NAMES, HOW_TO_REACH, LEVER_NAMES } from "./whatIfText";

type WhatIfCardProps = {
  /** Text of the reply above the card: notes it already states are not repeated. */
  reply: string;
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
  onAsk: (message: string) => void;
  onRemoveLever: (lever: string) => void;
  onReset: () => void;
  onTogglePin: () => void;
  /** Signed-in patient, to load the saved values fine-tune starts from. */
  userId?: string;
  /** Pin a fine-tuned result into Pin & Compare (no chat message). */
  onPinTuned: (whatIf: ChatbotWhatIf) => void;
  /** Ask the assistant how to reach the fine-tuned levers (one chat message). */
  onAskTuned: (levers: WhatIfLevers) => void;
};

/** "13 Dec 2026". Times without a zone are UTC, as the server stores them. */
function checkInDate(value: string) {
  const date = new Date(/(?:Z|[+-]\d\d:?\d\d)$/.test(value) ? value : `${value}Z`);
  return Number.isNaN(date.getTime()) ? "saved" : date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

const DELTA_TONE = {
  [-1]: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  [0]: "bg-slate-100 text-slate-700 ring-slate-200",
  [1]: "bg-rose-50 text-rose-800 ring-rose-200",
} as const;

/**
 * A scored what-if, in six zones: safety banner, active changes + pin, the estimate pair with a slim
 * Now -> New -> Best bar, the natural frequency, one-tap changes (latest card only), and two drawers.
 * Every number is the server's (whole percentages, percentage points); nothing is calculated here.
 */
export function WhatIfCard(props: WhatIfCardProps) {
  const { turn, isLatest, isCurrent, cleared, pinned, canPin, busy, pendingChip } = props;
  const interactive = isLatest && isCurrent && !cleared;
  // Fine-tune: latest card only. Older cards always show the numbers they were given (frozen).
  const [tuning, setTuning] = useState(false);
  const tune = useFineTune(props.whatIf, props.userId, interactive && tuning);
  const tuneOn = interactive && (tuning || tune.dirty);
  const whatIf = tuneOn && tune.live ? tune.live : props.whatIf;
  const tuneFailed = tuneOn && tune.failed;
  const tunePending = tuneOn && tune.pending;
  const warnings = [...whatIf.warnings].sort((a, b) => (a.severity === "danger" ? -1 : 0) - (b.severity === "danger" ? -1 : 0));
  const danger = warnings.some((warning) => warning.severity === "danger");
  const levers = Object.keys(whatIf.levers);
  const changeFor = (lever: string) => whatIf.changes.find((change) => change.lever === lever);
  const targetLabel = whatIf.best_achievable_only ? "Best achievable" : "With these changes";
  // An unsafe scenario is never something to build on: no "+" changes on it, and its change is shown neutrally.
  // While fine-tuning, the card's own chips (built on its original levers) step aside.
  const chipsShown = !tuneOn;
  const stackChips = danger ? [] : (turn?.chips ?? []).filter((chip) => chip.from_chip);
  const questionChips = (turn?.chips ?? []).filter((chip) => !chip.from_chip);
  const doctorNote = whatIf.best_achievable_only && whatIf.with_your_doctor.length
    ? `Reaching this includes ${whatIf.with_your_doctor.map((item) => DOCTOR_NAMES[item] ?? item).join(" and ")} targets worked on with your doctor.`
    : whatIf.notes.includes("bp_with_doctor")
      ? "A bottom blood pressure number of 100 or more is lowered with your doctor, usually with treatment."
      : null;
  const unscored = turn?.unscored ?? [];
  const notes = tuneOn && tune.live
    ? (whatIf.change_direction === 0 && levers.length ? ["This score moves in steps, so a change can leave the number where it was. It can still make a difference to your heart."] : [])
    : [...(turn?.explanations ?? []), ...(whatIf.unchanged ?? [])].filter((line) => !props.reply.includes(line));
  const checkIn = whatIf.assessed_at ?? props.whatIf.assessed_at;

  return (
    <article
      aria-label="What-if result"
      className="grid min-w-0 overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-sm"
    >
      <p className="sr-only">
        {targetLabel}: estimated 10-year chance of a heart attack or stroke {whatIf.scenario_label}, {whatIf.scenario_band} risk,
        compared with {whatIf.baseline_label} now. {whatIf.change_text}. {whatIf.natural_frequency} with these values.
        {danger ? " Some numbers are outside a safe range." : ""}
      </p>

      {/* 1. Safety first: never hidden in a drawer. */}
      {warnings.length ? (
        <div className={`grid gap-1.5 px-4 py-3 text-sm leading-5 ${danger ? "bg-rose-50 text-rose-900" : "bg-amber-50 text-amber-900"}`} role={danger ? "alert" : undefined}>
          {warnings.map((warning) => (
            <p key={`${warning.code}-${warning.lever ?? "all"}`} className="flex items-start gap-2">
              {warning.severity === "danger" ? (
                <OctagonAlert aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
              ) : (
                <TriangleAlert aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
              )}
              <span className="min-w-0">
                <strong className="font-semibold">{warning.title}.</strong> {warning.message}
              </span>
            </p>
          ))}
          {danger ? <p className="text-xs font-semibold">This is not a target to aim for.</p> : null}
        </div>
      ) : null}

      {/* 2. Active changes + pin. */}
      <div className="flex items-start justify-between gap-2 px-4 pt-3">
        <ul className="flex min-w-0 flex-wrap gap-1.5" aria-label="Changes in this scenario">
          {whatIf.best_achievable_only ? (
            <li className="inline-flex min-h-[32px] items-center rounded-full bg-cyan-50 px-3 text-xs font-semibold text-cyan-800">
              Every changeable factor
            </li>
          ) : !levers.length ? (
            <li className="inline-flex min-h-[32px] items-center rounded-full bg-slate-100 px-3 text-xs font-semibold text-slate-600">Your current values</li>
          ) : (
            levers.map((lever) => {
              const change = changeFor(lever);
              const label = change ? `${change.label}: ${change.to_value}` : LEVER_NAMES[lever] ?? lever;
              return (
                <li key={lever} className="inline-flex min-w-0 max-w-full items-center gap-1 rounded-full bg-cyan-50 pl-3 text-xs font-semibold text-cyan-800">
                  <span className="min-w-0 truncate py-1.5">{label}</span>
                  {interactive && (tuning ? tune.ready : levers.length > 1) ? (
                    <button
                      type="button"
                      aria-label={`Remove the ${LEVER_NAMES[lever] ?? lever} change`}
                      disabled={busy && !tuning}
                      onClick={() => (tuning ? tune.setLever(lever, null) : props.onRemoveLever(lever))}
                      className="grid h-[44px] w-9 shrink-0 place-items-center rounded-full text-cyan-700 hover:text-cyan-950 disabled:opacity-40"
                    >
                      <X aria-hidden="true" className="h-3.5 w-3.5" />
                    </button>
                  ) : (
                    <span className="pr-3" />
                  )}
                </li>
              );
            })
          )}
        </ul>
        <button
          type="button"
          aria-pressed={pinned}
          disabled={!pinned && !canPin}
          title={!pinned && !canPin ? "You can pin up to 3 results" : pinned ? "Unpin" : "Pin to compare"}
          onClick={props.onTogglePin}
          className={`inline-flex min-h-[44px] shrink-0 items-center gap-1 rounded-full px-3 text-xs font-semibold transition disabled:opacity-40 ${
            pinned ? "bg-cyan-600 text-white" : "text-slate-600 hover:bg-slate-100"
          }`}
        >
          {pinned ? <PinOff aria-hidden="true" className="h-3.5 w-3.5" /> : <Pin aria-hidden="true" className="h-3.5 w-3.5" />}
          <span className="text-xs font-semibold">{pinned ? "Pinned" : "Pin"}</span>
        </button>
      </div>

      {/* The reply above the card already gives the notes for its own scenario; a fine-tuned one gets a general note. */}
      {notes.length ? (
        <div className="px-4 pt-2">
          <WhatIfExplanations lines={notes} />
        </div>
      ) : null}

      {/* 3. The estimate pair and the slim bar. */}
      <div className="grid gap-3 px-4 pb-3 pt-2">
        <div className="flex flex-wrap items-end gap-x-3 gap-y-2">
          <div className="grid gap-1">
            <span className="text-xs font-medium text-slate-500">{checkIn ? `Now (check-in ${checkInDate(checkIn)})` : "Now"}</span>
            <span className="text-lg font-semibold tabular-nums text-slate-500">{whatIf.baseline_label}</span>
            <RiskPill level={whatIf.baseline_band} compact />
          </div>
          <ArrowRight aria-hidden="true" className="mb-8 h-5 w-5 shrink-0 text-slate-400" />
          {tuneFailed ? (
            <div className="grid gap-1" role="status">
              <span className="text-xs font-medium text-slate-500">{targetLabel}</span>
              <span className="text-sm font-semibold leading-8 text-slate-700">Can't be worked out right now</span>
              <button type="button" onClick={tune.retry} className="inline-flex min-h-[44px] items-center gap-1.5 justify-self-start rounded-full border border-slate-200 px-3 text-slate-700 hover:bg-slate-50">
                <RotateCcw aria-hidden="true" className="h-3.5 w-3.5" />
                <span className="text-xs font-semibold">Try again</span>
              </button>
            </div>
          ) : (
            <>
              <div className="grid gap-1" aria-busy={tunePending}>
                <span className="text-xs font-medium text-slate-500">{targetLabel}</span>
                <span className="inline-flex items-center gap-1.5">
                  <span className={`text-[28px] font-bold leading-8 tabular-nums text-slate-950 motion-safe:transition-opacity ${tunePending ? "opacity-50" : ""}`} data-scenario-label>
                    {whatIf.scenario_label}
                  </span>
                  {/* Always takes its space, so the number never shifts when the spinner appears. */}
                  <Loader2 aria-hidden="true" className={`h-4 w-4 shrink-0 text-cyan-700 motion-safe:animate-spin ${tunePending ? "visible" : "invisible"}`} />
                </span>
                <RiskPill level={whatIf.scenario_band} />
              </div>
              <span
                data-change-text
                className={`mb-0.5 inline-flex items-center rounded-full px-2.5 py-1 text-xs font-semibold tabular-nums ring-1 ${DELTA_TONE[danger ? 0 : whatIf.change_direction]}`}
              >
                {whatIf.change_text}
              </span>
            </>
          )}
        </div>
        {tuneFailed ? null : <EstimateBar whatIf={whatIf} />}
      </div>
      {tuneOn ? (
        <p className="sr-only" aria-live="polite">
          {tune.live && !tunePending
            ? `Updated: ${targetLabel.toLowerCase()} ${whatIf.scenario_label}, ${whatIf.scenario_band} risk. ${whatIf.change_text}.${danger ? " Some numbers are outside a safe range." : ""}`
            : tuneFailed
              ? "The estimate can't be worked out right now."
              : ""}
        </p>
      ) : null}

      {/* 4. Natural frequency, with the optional 100-people grid. */}
      {tuneFailed ? null : (
        <>
          <p className="border-t border-slate-100 bg-slate-50 px-4 py-2.5 text-sm leading-5 text-slate-700" data-natural-frequency>
            {whatIf.natural_frequency} with these values would have a heart attack or stroke in the next 10 years.
          </p>
          <PeopleGrid
            nowPercentage={whatIf.baseline_percentage}
            newPercentage={whatIf.scenario_percentage}
            band={whatIf.scenario_band}
            unsafe={danger}
          />
        </>
      )}

      {unscored.length ? (
        <p className="flex items-start gap-2 border-t border-slate-100 px-4 py-2.5 text-xs leading-5 text-teal-800">
          <Info aria-hidden="true" className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>
            {unscored.map((habit) => HABIT_NAMES[habit] ?? habit).join(", ")} {unscored.length === 1 ? "isn't" : "aren't"} part of this score, so
            {unscored.length === 1 ? " it doesn't" : " they don't"} change the number, but still help your heart.
          </span>
        </p>
      ) : null}
      {turn?.salt_substitute ? (
        <p className="border-t border-slate-100 bg-amber-50 px-4 py-2.5 text-xs font-semibold leading-5 text-amber-900">
          Salt substitutes are not recommended here; cutting down on salt and salty sauces is the safer way.
        </p>
      ) : null}

      {/* Fine-tune: latest card only; numbers from /simulate, no chat message. */}
      {interactive ? (
        <div className="border-t border-slate-100">
          <button
            type="button"
            aria-expanded={tuning}
            onClick={() => setTuning((value) => !value)}
            className="flex min-h-[44px] w-full items-center justify-between gap-2 px-4 text-left text-slate-700 hover:bg-slate-50"
          >
            <span className="inline-flex items-center gap-2">
              <SlidersHorizontal aria-hidden="true" className="h-4 w-4 text-cyan-700" />
              <span className="text-sm font-semibold">Fine-tune</span>
              {tune.dirty ? <span className="rounded-full bg-cyan-50 px-2 py-0.5 text-[11px] font-semibold text-cyan-800">Adjusted</span> : null}
            </span>
            <ChevronDown aria-hidden="true" className={`h-4 w-4 text-slate-400 motion-safe:transition ${tuning ? "rotate-180" : ""}`} />
          </button>
          {tuning ? (
            <FineTunePanel
              tune={tune}
              danger={danger}
              busy={busy}
              canPin={canPin}
              onPin={() => tune.live && props.onPinTuned(tune.live)}
              onAsk={() => props.onAskTuned(tune.levers)}
            />
          ) : null}
        </div>
      ) : null}

      {/* 5. One-tap changes: latest card only, so older results stay as they were. */}
      {interactive && chipsShown && (stackChips.length || questionChips.length) ? (
        <div className="grid gap-2 border-t border-slate-100 px-4 py-3">
          <div className="flex flex-wrap gap-2">
            {stackChips.map((chip) => (
              <ChipButton key={chip.message + chip.label} chip={chip} busy={busy} pending={pendingChip === chip.label} onClick={props.onChip} stack />
            ))}
            <button
              type="button"
              disabled={busy}
              onClick={props.onReset}
              className="inline-flex min-h-[44px] items-center gap-1.5 rounded-full px-3 text-xs font-semibold text-slate-600 hover:bg-slate-100 disabled:opacity-40"
            >
              <RotateCcw aria-hidden="true" className="h-3.5 w-3.5" />
              <span className="text-xs font-semibold">Reset</span>
            </button>
          </div>
          {questionChips.length ? (
            <div className="flex flex-wrap gap-2">
              {questionChips.map((chip) => (
                <ChipButton key={chip.message} chip={chip} busy={busy} pending={pendingChip === chip.label} onClick={props.onChip} />
              ))}
            </div>
          ) : null}
        </div>
      ) : null}
      {cleared && isLatest ? (
        <p className="border-t border-slate-100 px-4 py-2.5 text-xs text-slate-500">Scenario cleared. Your next what-if starts from your current values.</p>
      ) : null}
      {!isCurrent ? (
        <p className="border-t border-slate-100 px-4 py-2.5 text-xs text-slate-500">From an earlier assessment. Ask again to use your latest values.</p>
      ) : null}

      {/* 6. Drawers. */}
      {whatIf.changes.length ? (
        <Drawer title="Where to start">
          <ol className="grid">
            {whatIf.changes.map((change) => (
              <li key={change.lever}>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => props.onAsk(HOW_TO_REACH[change.lever] ?? `How do I improve my ${LEVER_NAMES[change.lever] ?? change.lever}?`)}
                  className="flex min-h-[44px] w-full min-w-0 items-center gap-3 rounded-xl px-2 py-2 text-left text-sm hover:bg-slate-50 disabled:opacity-60"
                >
                  <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-cyan-100 text-xs font-bold tabular-nums text-cyan-800">{change.rank}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-semibold text-slate-800">{change.label}</span>
                    <span className="block text-xs text-slate-500">
                      {change.from_value} → {change.to_value} · <span className="tabular-nums">{change.change_text}</span> on its own
                    </span>
                  </span>
                  <span className="shrink-0 text-xs font-semibold text-cyan-700">How?</span>
                </button>
              </li>
            ))}
          </ol>
        </Drawer>
      ) : null}
      <Drawer title="Details & safety notes">
        <ul className="grid gap-2 px-2 text-xs leading-5 text-slate-600">
          {whatIf.small_crossings.map((crossing) => (
            <li key={crossing.field}>
              A small change ({crossing.from_value} → {crossing.to_value}) crossed the score's cut-off of {crossing.threshold}, so the estimate
              jumps. Real risk changes gradually, so this jump overstates the difference.
            </li>
          ))}
          {doctorNote ? <li className="font-semibold text-slate-700">{doctorNote}</li> : null}
          {whatIf.notes.includes("glucose_with_doctor") ? <li>With diagnosed diabetes, blood sugar is managed with your doctor.</li> : null}
          {!whatIf.best_achievable_only ? (
            <li>
              Best achievable on this score: <span className="font-semibold tabular-nums">{whatIf.best_label}</span>.
            </li>
          ) : null}
          {whatIf.high_band_caveat ? (
            <li>In the high band this score tends to overestimate: on test data it predicted about 34% where about 24% actually had a heart attack or stroke.</li>
          ) : null}
          <li>{whatIf.disclaimer} Talk to a healthcare professional before changing any treatment.</li>
        </ul>
      </Drawer>
    </article>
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

function Drawer({ title, children }: { title: string; children: ReactNode }) {
  return (
    <details className="group border-t border-slate-100">
      <summary className="flex min-h-[44px] cursor-pointer list-none items-center justify-between px-4 text-sm font-semibold text-slate-700 hover:bg-slate-50">
        {title}
        <ChevronDown aria-hidden="true" className="h-4 w-4 text-slate-400 motion-safe:transition group-open:rotate-180" />
      </summary>
      <div className="px-2 pb-3">{children}</div>
    </details>
  );
}

/** Slim Now -> New -> Best bar on the 10% / 20% bands; decorative (the numbers are in the text above). */
function EstimateBar({ whatIf }: { whatIf: ChatbotWhatIf }) {
  const values = [whatIf.baseline_percentage, whatIf.scenario_percentage, whatIf.best_percentage];
  const top = Math.max(40, Math.ceil((Math.max(...values) + 5) / 10) * 10);
  const at = (value: number) => `${(Math.min(Math.max(value, 0), top) / top) * 100}%`;
  const markers = [
    { key: "best", value: whatIf.best_percentage, className: "bg-emerald-600", label: "Best" },
    { key: "now", value: whatIf.baseline_percentage, className: "bg-slate-400", label: "Now" },
    ...(whatIf.best_achievable_only ? [] : [{ key: "new", value: whatIf.scenario_percentage, className: "bg-cyan-700", label: "New" }]),
  ];
  return (
    <div aria-hidden="true" className="grid gap-1.5">
      <div className="relative h-1.5 rounded-full bg-slate-100">
        <div className="absolute inset-y-0 left-0 rounded-l-full bg-emerald-200" style={{ width: at(10) }} />
        <div className="absolute inset-y-0 bg-amber-200" style={{ left: at(10), width: `calc(${at(20)} - ${at(10)})` }} />
        <div className="absolute inset-y-0 right-0 rounded-r-full bg-rose-200" style={{ left: at(20) }} />
        {markers.map((marker) => (
          <span
            key={marker.key}
            className={`absolute top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-white motion-safe:transition-[left] motion-safe:duration-500 ${marker.className}`}
            style={{ left: at(marker.value) }}
          />
        ))}
      </div>
      <div className="flex flex-wrap gap-x-3 text-[11px] text-slate-500">
        {markers.map((marker) => (
          <span key={marker.key} className="inline-flex items-center gap-1">
            <span className={`h-2 w-2 rounded-full ${marker.className}`} />
            {marker.label}
          </span>
        ))}
        <span className="ml-auto tabular-nums">0–{top}%</span>
      </div>
    </div>
  );
}
