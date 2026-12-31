import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import {
  BookOpen,
  CalendarPlus,
  Check,
  CheckCircle2,
  ChevronDown,
  Flag,
  LayoutGrid,
  LifeBuoy,
  Loader2,
  Lock,
  MoreHorizontal,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Target,
  Trash2,
  type LucideIcon,
} from "lucide-react";
import { Button } from "../../../components/ui/Button";
import { SURFACE } from "../../../components/ui/surface";
import { alsoHelpsWithText, categoryStyle, PILLAR_ORDER, PILLAR_STYLES } from "./categoryStyle";
import { countThisWeek, goalLabel, isOneOff, isSafetyRequired, sentenceCase, todayKey, type ProgressLog } from "./progress";
import { noExerciseNote } from "./safetyMessages";
import type { ActionPlanBarrier, Pillar, PlanItem, RiskDriver } from "./types";

/** The "Your goal" box under each card. Hidden for now: its target often repeats the card title. */
const SHOW_GOAL_BOX = false;

/** "How to start", "How to track" and "If it gets hard" under "More". Hidden for now, here and in the clinician's review (PlanReviewPage). */
const SHOW_COACHING_STEPS = false;

/** The "More" button on the patient's cards, which also opens the guideline sources. Hidden for now. */
const SHOW_MORE_BUTTON = false;

const BARRIER_LABELS: Record<ActionPlanBarrier, string> = {
  busy: "Busy",
  low_energy: "Low energy",
  cost: "Cost",
  forgetful: "Forgetting",
  motivation: "Motivation",
};

/** Per-item controls and context passed down from the page. */
export type ItemActions = {
  busyItemId: string | null;
  canRemove: boolean;
  onSwap: (item: PlanItem) => void;
  onRemove: (item: PlanItem) => void;
  renderReminder: (item: PlanItem) => ReactNode;
  /** Days each action was logged as done (kept in this browser; see progress.ts). */
  progress: ProgressLog;
  /** "Log today" / "Mark completed" toggle. */
  onToggleProgress: (item: PlanItem) => void;
  /** Opens appointment booking for actions that need a doctor (safety-required ones). */
  onBookAppointment?: (item: PlanItem) => void;
};

type View = "all" | Pillar;

/** Pillar tabs (All · Exercise · Diet · Habits); "All" groups cards under pillar headers. */
export function ActionPlanTable({
  plans,
  actions,
  exerciseOff = false,
  exerciseOffReason = null,
}: {
  plans: PlanItem[];
  actions: ItemActions;
  /** No exercise actions (very high blood pressure, or the doctor said so): the Exercise area says why. */
  exerciseOff?: boolean;
  /** `constraints.exercise.restricted_reason`, which picks the note's wording. */
  exerciseOffReason?: string | null;
}) {
  const [view, setView] = useState<View>("all");
  // Sections follow the plan's priority: the pillar holding the most important action comes first.
  const pillars = PILLAR_ORDER.filter((pillar) => plans.some((plan) => plan.pillar === pillar)).sort(
    (a, b) => plans.findIndex((plan) => plan.pillar === a) - plans.findIndex((plan) => plan.pillar === b),
  );
  const cards = (items: PlanItem[]) => (
    <div className="grid gap-4">
      {items.map((plan, index) => (
        <ActionCard key={plan.id} plan={plan} actions={actions} delay={index * 50} />
      ))}
    </div>
  );

  return (
    <div className="grid gap-5">
      <PillarTabs view={view} onChange={setView} plans={plans} />
      {view === "all" ? (
        <>
          {pillars.map((pillar) => (
            <section key={pillar} aria-label={PILLAR_STYLES[pillar].label} className="grid gap-3">
              <PillarHeading pillar={pillar} />
              {cards(plans.filter((plan) => plan.pillar === pillar))}
            </section>
          ))}
          {exerciseOff ? (
            <section aria-label={PILLAR_STYLES.exercise.label} className="grid gap-3">
              <PillarHeading pillar="exercise" />
              <NoExerciseNote reason={exerciseOffReason} />
            </section>
          ) : null}
        </>
      ) : (
        <div role="tabpanel" aria-label={PILLAR_STYLES[view].label}>
          {view === "exercise" && exerciseOff ? <NoExerciseNote reason={exerciseOffReason} /> : cards(plans.filter((plan) => plan.pillar === view))}
        </div>
      )}
    </div>
  );
}

function NoExerciseNote({ reason }: { reason?: string | null }) {
  return (
    <p className="rounded-[20px] border border-dashed border-amber-300 bg-amber-50/60 p-5 text-sm leading-6 text-amber-900">
      {noExerciseNote(reason)}
    </p>
  );
}

function PillarTabs({ view, onChange, plans }: { view: View; onChange: (view: View) => void; plans: PlanItem[] }) {
  const views: View[] = ["all", ...PILLAR_ORDER];
  const move = (direction: 1 | -1) => {
    const next = views[(views.indexOf(view) + direction + views.length) % views.length];
    onChange(next);
    document.getElementById(`pillar-tab-${next}`)?.focus();
  };

  return (
    <div
      role="tablist"
      aria-label="Filter actions by pillar"
      onKeyDown={(event) => {
        if (event.key === "ArrowRight") move(1);
        if (event.key === "ArrowLeft") move(-1);
      }}
      className="flex w-full gap-1 overflow-hidden rounded-2xl border border-slate-200 bg-slate-50 p-1 sm:w-fit"
    >
      {views.map((option) => {
        const active = option === view;
        const style = option === "all" ? null : PILLAR_STYLES[option];
        const Icon = style?.icon ?? LayoutGrid;
        const count = option === "all" ? plans.length : plans.filter((plan) => plan.pillar === option).length;
        return (
          <button
            key={option}
            id={`pillar-tab-${option}`}
            type="button"
            role="tab"
            aria-selected={active}
            tabIndex={active ? 0 : -1}
            onClick={() => onChange(option)}
            className={`flex min-h-10 flex-1 items-center justify-center gap-1.5 rounded-xl px-2.5 text-sm font-semibold transition focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 sm:flex-none sm:px-3.5 ${
              active ? "bg-white text-slate-950 shadow-sm" : "text-muted hover:text-slate-950"
            }`}
          >
            <Icon aria-hidden="true" className={`h-4 w-4 ${active && style ? style.text : ""}`} />
            <span className={option === "all" ? "" : "hidden sm:inline"}>{style?.label ?? "All"}</span>
            <span className="text-xs font-medium text-muted">{count}</span>
          </button>
        );
      })}
    </div>
  );
}

/** Pillar section title with its icon; `action` sits on the right (the clinician's "Add"). */
export function PillarHeading({ pillar, action }: { pillar: Pillar; action?: ReactNode }) {
  const style = PILLAR_STYLES[pillar];
  const Icon = style.icon;
  return (
    <div className="flex items-center gap-3">
      <span aria-hidden="true" className={`grid h-8 w-8 place-items-center rounded-xl ring-1 ${style.tile}`}>
        <Icon className="h-4 w-4" />
      </span>
      <h4 className="font-bold tracking-tight text-slate-950">{style.label}</h4>
      {action ? <div className="ml-auto">{action}</div> : null}
    </div>
  );
}

function ActionCard({ plan, actions, delay }: { plan: PlanItem; actions: ItemActions; delay: number }) {
  const [moreOpen, setMoreOpen] = useState(false);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const busy = actions.busyItemId === plan.id;
  const goal = plan.goal;
  const category = categoryStyle(plan.factorKey);
  const CategoryIcon = category.icon;
  const safety = isSafetyRequired(plan);
  const oneOff = goal ? isOneOff(goal) : true;
  const logged = actions.progress[plan.id] ?? [];
  const doneToday = logged.includes(todayKey());
  const completed = oneOff && logged.length > 0;
  const canBook = safety && Boolean(actions.onBookAppointment);
  // Set by the doctor: no swap or remove (server-api refuses them too).
  const fromDoctor = plan.locked || plan.source === "doctor";
  const showMenu = !safety && !fromDoctor;
  const hasMore = SHOW_MORE_BUTTON && (SHOW_COACHING_STEPS || Boolean(plan.guidelineSources?.length));

  return (
    <article
      style={{ animationDelay: `${delay}ms` }}
      className={`${SURFACE} p-5 motion-safe:animate-rise-in sm:p-6 ${busy ? "opacity-60" : ""}`}
    >
      <header className="flex items-start gap-3">
        <span aria-hidden="true" className={`grid h-12 w-12 shrink-0 place-items-center rounded-2xl ring-1 ${category.tile}`}>
          <CategoryIcon className="h-6 w-6" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-slate-600">{category.label}</span>
            {fromDoctor ? <DoctorChip /> : null}
            {safety ? <SafetyChip /> : null}
          </div>
          <h3 className="mt-0.5 text-lg font-bold tracking-tight text-slate-950">{plan.title}</h3>
        </div>
        {busy ? <Loader2 aria-label="Updating this action" className="h-5 w-5 shrink-0 animate-spin text-cyan-700" /> : null}
      </header>

      {plan.reason ? (
        <p id={`why-${plan.id}`} className="mt-3 text-sm leading-6 text-slate-700">
          <span className="font-semibold text-slate-900">Why this matters for you: </span>
          {plan.driver ? (
            <span className="font-medium text-cyan-800">
              {plan.driver.label} was {ordinalRank(plan.driver.rank)} of the risk factors you can work on.{" "}
            </span>
          ) : null}
          {plan.reason}
        </p>
      ) : null}
      {alsoHelpsWithText(plan.alsoCovers) ? <p className="mt-1 text-sm text-slate-500">{alsoHelpsWithText(plan.alsoCovers)}</p> : null}

      {SHOW_GOAL_BOX ? <GoalBox plan={plan} logged={logged} completed={completed} /> : null}

      <footer className="mt-4 flex flex-wrap items-center gap-2">
        {canBook ? (
          <Button onClick={() => actions.onBookAppointment?.(plan)} disabled={busy}>
            <CalendarPlus aria-hidden="true" className="h-4 w-4" />
            Book appointment
          </Button>
        ) : null}
        <Button
          variant={canBook || doneToday || completed ? "secondary" : "primary"}
          onClick={() => actions.onToggleProgress(plan)}
          disabled={busy}
          aria-pressed={oneOff ? completed : doneToday}
          className={doneToday || completed ? "border-emerald-200! bg-emerald-50! text-emerald-800!" : ""}
        >
          {doneToday || completed ? <CheckCircle2 aria-hidden="true" className="h-4 w-4" /> : <Check aria-hidden="true" className="h-4 w-4" />}
          {oneOff ? (completed ? "Completed" : "Mark completed") : doneToday ? "Logged today" : "Log today"}
        </Button>
        {actions.renderReminder(plan)}

        <div className="ml-auto flex items-center gap-1">
          {hasMore ? (
            <button
              type="button"
              aria-expanded={moreOpen}
              onClick={() => setMoreOpen((open) => !open)}
              className="flex min-h-11 items-center gap-1.5 rounded-2xl px-3 text-sm font-semibold text-cyan-700 transition hover:bg-cyan-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
            >
              {moreOpen ? "Less" : "More"}
              <ChevronDown aria-hidden="true" className={`h-4 w-4 motion-safe:transition-transform ${moreOpen ? "rotate-180" : ""}`} />
            </button>
          ) : null}
          {showMenu ? (
            <CardMenu
              title={plan.title}
              busy={busy}
              canSwap={!plan.templateId}
              canRemove={actions.canRemove}
              onSwap={() => actions.onSwap(plan)}
              onRemove={() => setConfirmRemove(true)}
            />
          ) : (
            // Same width as the ⋯ button, so "More" lines up on every card.
            <span aria-hidden="true" className="h-11 w-11" />
          )}
        </div>
      </footer>

      {confirmRemove ? (
        <div role="alertdialog" aria-label="Remove this action?" className="mt-3 flex flex-wrap items-center gap-2 rounded-2xl border border-red-100 bg-red-50/70 px-4 py-3">
          <span className="flex-1 text-sm font-semibold text-red-900">Remove this action from your plan?</span>
          <Button variant="ghost" onClick={() => setConfirmRemove(false)} disabled={busy} autoFocus>
            Keep
          </Button>
          <Button
            onClick={() => {
              setConfirmRemove(false);
              actions.onRemove(plan);
            }}
            disabled={busy}
            className="bg-red-600! hover:bg-red-700!"
          >
            Remove
          </Button>
        </div>
      ) : null}

      {fromDoctor ? (
        <p className="mt-2 flex items-center gap-1.5 text-xs leading-5 text-slate-600">
          <Lock aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
          Your doctor set this action. Ask them if you'd like to change it.
        </p>
      ) : null}

      {moreOpen && hasMore ? <MoreDetails plan={plan} showSteps={SHOW_COACHING_STEPS} /> : null}
    </article>
  );
}

/** "Your goal": what to do, then one muted line with the days, this week's count and the barriers it helps with. */
function GoalBox({ plan, logged, completed }: { plan: PlanItem; logged: string[]; completed: boolean }) {
  const goal = plan.goal;
  const oneOff = goal ? isOneOff(goal) : true;
  const details = [
    goal ? (oneOff ? (completed ? "One-time goal · Completed" : "One-time goal") : `${goalLabel(goal)} · ${countThisWeek(logged)} of ${goal.sessionsPerWeek} done this week`) : null,
    plan.helpsWith.length ? `Helps with: ${plan.helpsWith.map((barrier) => BARRIER_LABELS[barrier]).join(", ")}` : null,
  ].filter(Boolean);

  return (
    <section className="mt-4 rounded-2xl bg-slate-50 p-4" aria-label="Your goal">
      <p className="text-[11px] font-bold uppercase tracking-wider text-cyan-800">Your goal</p>
      <p className="mt-1 font-semibold leading-6 text-slate-900">{sentenceCase(goal?.target || plan.nextStep)}</p>
      {details.length ? <p className="mt-0.5 text-sm text-slate-600">{details.join(" · ")}</p> : null}
    </section>
  );
}

/** "⋯" menu holding Swap and Remove, so they aren't tapped by accident. Closes on Escape or a click outside. */
function CardMenu({
  title,
  busy,
  canSwap,
  canRemove,
  onSwap,
  onRemove,
}: {
  title: string;
  busy: boolean;
  canSwap: boolean;
  canRemove: boolean;
  onSwap: () => void;
  onRemove: () => void;
}) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuId = useId();

  useEffect(() => {
    if (!open) return;
    rootRef.current?.querySelector<HTMLElement>('[role="menuitem"]:not([disabled])')?.focus();
    const onPointer = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const choose = (action: () => void) => {
    setOpen(false);
    action();
  };
  const item =
    "flex min-h-11 w-full items-center gap-2 rounded-xl px-3 text-left text-sm font-semibold transition focus:outline-none disabled:cursor-not-allowed disabled:opacity-50";

  return (
    <div ref={rootRef} className="relative">
      <button
        ref={triggerRef}
        type="button"
        aria-label={`More options for “${title}”`}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        disabled={busy}
        onClick={() => setOpen((value) => !value)}
        className="grid h-11 w-11 place-items-center rounded-2xl text-slate-500 transition hover:bg-slate-100 hover:text-slate-900 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 disabled:opacity-50"
      >
        <MoreHorizontal aria-hidden="true" className="h-5 w-5" />
      </button>
      {open ? (
        <div
          id={menuId}
          role="menu"
          className="absolute bottom-full right-0 z-20 mb-1 w-52 rounded-2xl border border-slate-200 bg-white p-1.5 shadow-lg motion-safe:animate-fade-in"
        >
          {canSwap ? (
            <button type="button" role="menuitem" className={`${item} text-slate-700 hover:bg-slate-100 focus:bg-slate-100`} onClick={() => choose(onSwap)}>
              <RefreshCw aria-hidden="true" className="h-4 w-4" />
              Swap for another idea
            </button>
          ) : null}
          <button
            type="button"
            role="menuitem"
            disabled={!canRemove}
            title={canRemove ? undefined : "A plan needs at least one action"}
            className={`${item} text-slate-700 hover:bg-red-50 hover:text-red-700 focus:bg-red-50 focus:text-red-700`}
            onClick={() => choose(onRemove)}
          >
            <Trash2 aria-hidden="true" className="h-4 w-4" />
            Remove from plan
          </button>
        </div>
      ) : null}
    </div>
  );
}

/** Coaching steps in the order you'd use them: start, then track, then what to do when it gets hard. */
export function MoreDetails({ plan, showSteps = true }: { plan: PlanItem; showSteps?: boolean }) {
  const steps = [
    plan.goal && plan.nextStep ? { label: "How to start", icon: Flag, tone: "indigo" as const, text: plan.nextStep } : null,
    plan.measure ? { label: "How to track", icon: Target, tone: "emerald" as const, text: plan.measure } : null,
    plan.barrier ? { label: "If it gets hard", icon: LifeBuoy, tone: "amber" as const, text: plan.barrier } : null,
  ].filter((step): step is NonNullable<typeof step> => step !== null);
  const sources = plan.guidelineSources ?? [];

  return (
    <div className="mt-4 grid gap-3 border-t border-slate-100 pt-4 motion-safe:animate-rise-in">
      {showSteps && steps.length ? (
        <ol className="grid gap-2 sm:grid-cols-3">
          {steps.map((step, index) => (
            <Detail key={step.label} number={index + 1} label={step.label} icon={step.icon} tone={step.tone}>
              {sentenceCase(step.text)}
            </Detail>
          ))}
        </ol>
      ) : null}

      {sources.length ? (
        <details className="group px-1 text-xs text-slate-600">
          <summary className="inline-flex cursor-pointer list-none items-center gap-1.5 rounded-full px-2 py-1 font-semibold text-slate-700 hover:bg-slate-100 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100">
            <BookOpen aria-hidden="true" className="h-3.5 w-3.5" />
            Sources ({sources.length})
            <ChevronDown aria-hidden="true" className="h-3.5 w-3.5 motion-safe:transition-transform group-open:rotate-180" />
          </summary>
          <ul className="mt-1.5 grid gap-1 pl-3 leading-5">
            {sources.map((source, index) => (
              <li key={`${source.source_name}-${index}`} className="list-disc marker:text-slate-400">
                {source.source_name}
                {source.page ? `, p. ${source.page}` : ""}
                {source.section ? <span className="text-slate-500"> ({source.section})</span> : null}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </div>
  );
}

const DETAIL_TONES = {
  indigo: { box: "bg-indigo-50/70", icon: "bg-indigo-100 text-indigo-700" },
  emerald: { box: "bg-emerald-50/70", icon: "bg-emerald-100 text-emerald-700" },
  amber: { box: "bg-amber-50/70", icon: "bg-amber-100 text-amber-800" },
} as const;

/** One numbered coaching step: soft tinted background (no border), small coloured icon, short heading. */
function Detail({
  number,
  label,
  icon: Icon,
  tone,
  children,
}: {
  number: number;
  label: string;
  icon: LucideIcon;
  tone: keyof typeof DETAIL_TONES;
  children: ReactNode;
}) {
  const style = DETAIL_TONES[tone];
  return (
    <li className={`rounded-xl p-3 ${style.box}`}>
      <h4 className="flex items-center gap-2 text-xs font-semibold text-slate-900">
        <span aria-hidden="true" className={`grid h-6 w-6 shrink-0 place-items-center rounded-md ${style.icon}`}>
          <Icon className="h-3.5 w-3.5" />
        </span>
        {number}. {label}
      </h4>
      <p className="mt-1.5 text-sm leading-5 text-slate-700">{children}</p>
    </li>
  );
}

/** "From your doctor" (patient) or "Doctor" (clinician): a locked action the doctor wrote. */
export function DoctorChip({ label = "From your doctor" }: { label?: string }) {
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-cyan-50 px-2.5 py-0.5 text-xs font-semibold text-cyan-800 ring-1 ring-cyan-200">
      <Lock aria-hidden="true" className="h-3.5 w-3.5" />
      {label}
    </span>
  );
}

/** A safety action the plan rules require. */
export function SafetyChip({ label = "Required for your safety" }: { label?: string }) {
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-rose-800 ring-1 ring-rose-200">
      <ShieldCheck aria-hidden="true" className="h-3.5 w-3.5" />
      {label}
    </span>
  );
}

function ordinalRank(rank: number) {
  return `#${rank}`;
}

export function DriverChip({ driver, describedBy }: { driver: RiskDriver; describedBy?: string }) {
  return (
    <span
      aria-describedby={describedBy}
      title="From the risk model's explanation (SHAP)"
      className="inline-flex items-center gap-1 rounded-full bg-cyan-600 px-2.5 py-1 text-xs font-semibold text-white"
    >
      <Sparkles aria-hidden="true" className="h-3 w-3" />#{driver.rank} driver
    </span>
  );
}

export function ActionPlanSkeleton({ label, count = 4 }: { label: string; count?: number }) {
  return (
    <div role="status" aria-live="polite" className="grid gap-4">
      <span className="sr-only">{label}</span>
      {Array.from({ length: count }, (_, index) => (
        <div key={index} aria-hidden="true" className={`animate-pulse ${SURFACE} p-6`}>
          <div className="flex items-center gap-3">
            <div className="h-12 w-12 shrink-0 rounded-2xl bg-slate-100" />
            <div className="grid flex-1 gap-2">
              <div className="h-3.5 w-24 rounded-full bg-slate-100" />
              <div className={`h-6 rounded-lg bg-slate-200 ${index % 2 === 0 ? "w-2/5" : "w-1/3"}`} />
            </div>
          </div>
          <div className="mt-4 rounded-2xl bg-slate-50 p-4">
            <div className="h-3 w-32 rounded bg-slate-200/70" />
            <div className="mt-2.5 h-4 w-3/4 rounded bg-slate-200/70" />
          </div>
          <div className="mt-4 flex gap-2">
            <div className="h-11 w-28 rounded-2xl bg-slate-100" />
            <div className="h-11 w-20 rounded-2xl bg-slate-100" />
          </div>
        </div>
      ))}
    </div>
  );
}
