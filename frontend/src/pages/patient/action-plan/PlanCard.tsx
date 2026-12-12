import { useState, type ReactNode } from "react";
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
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Target,
  Trash2,
  type LucideIcon,
} from "lucide-react";
import { Button } from "../../../components/ui/Button";
import { SURFACE } from "../../../components/ui/surface";
import { categoryStyle, PILLAR_ORDER, PILLAR_STYLES } from "./categoryStyle";
import { countThisWeek, goalLabel, isOneOff, isSafetyRequired, sentenceCase, todayKey, type ProgressLog } from "./progress";
import { noExerciseNote } from "./safetyMessages";
import type { ActionPlanBarrier, Pillar, PlanItem, RiskDriver } from "./types";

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

function PillarHeading({ pillar }: { pillar: Pillar }) {
  const style = PILLAR_STYLES[pillar];
  const Icon = style.icon;
  return (
    <div className="flex items-center gap-3">
      <span aria-hidden="true" className={`grid h-8 w-8 place-items-center rounded-xl ring-1 ${style.tile}`}>
        <Icon className="h-4 w-4" />
      </span>
      <h4 className="font-bold tracking-tight text-slate-950">{style.label}</h4>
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
  const weekCount = countThisWeek(logged);
  const canBook = safety && Boolean(actions.onBookAppointment);
  // Set by the doctor: no swap or remove (server-api refuses them too).
  const fromDoctor = plan.locked || plan.source === "doctor";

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
            {fromDoctor ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-cyan-50 px-2.5 py-0.5 text-xs font-semibold text-cyan-800 ring-1 ring-cyan-200">
                <Lock aria-hidden="true" className="h-3.5 w-3.5" />
                From your doctor
              </span>
            ) : null}
            {plan.driver ? <DriverChip driver={plan.driver} describedBy={`why-${plan.id}`} /> : null}
            {safety ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-rose-800 ring-1 ring-rose-200">
                <ShieldCheck aria-hidden="true" className="h-3.5 w-3.5" />
                Required for your safety
              </span>
            ) : null}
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
              {plan.driver.label} was your {ordinalRank(plan.driver.rank)} risk driver.{" "}
            </span>
          ) : null}
          {plan.reason}
        </p>
      ) : null}

      <section className="mt-4 rounded-2xl bg-slate-50 p-4" aria-label="Your goal">
        <p className="text-[11px] font-bold uppercase tracking-wider text-cyan-800">Your goal</p>
        <p className="mt-1 font-semibold leading-6 text-slate-900">{sentenceCase(goal?.target || plan.nextStep)}</p>
        {goal ? (
          <p className="mt-0.5 text-sm text-slate-600">
            {goalLabel(goal)}
            {!oneOff ? (
              <span className="font-medium text-slate-700">
                {" · "}
                {weekCount} of {goal.sessionsPerWeek} done this week
              </span>
            ) : completed ? (
              <span className="font-medium text-emerald-700"> · Completed</span>
            ) : null}
          </p>
        ) : null}
        {plan.helpsWith.length ? (
          <div className="mt-2 flex flex-wrap gap-1.5">
            {plan.helpsWith.map((barrier) => (
              <span key={barrier} className="rounded-full bg-white px-2.5 py-0.5 text-xs font-medium text-slate-700 ring-1 ring-slate-200">
                Helps with: {BARRIER_LABELS[barrier]}
              </span>
            ))}
          </div>
        ) : null}
      </section>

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
        {confirmRemove ? (
          <span className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-semibold text-slate-700">Remove this action?</span>
            <Button variant="ghost" onClick={() => setConfirmRemove(false)} disabled={busy}>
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
          </span>
        ) : safety || fromDoctor ? null : (
          <>
            {plan.templateId ? null : (
              <Button variant="ghost" onClick={() => actions.onSwap(plan)} disabled={busy}>
                <RefreshCw aria-hidden="true" className={`h-4 w-4 ${busy ? "motion-safe:animate-spin" : ""}`} />
                {busy ? "Swapping…" : "Swap"}
              </Button>
            )}
            <Button
              variant="danger"
              onClick={() => setConfirmRemove(true)}
              disabled={busy || !actions.canRemove}
              title={actions.canRemove ? undefined : "A plan needs at least one action"}
            >
              <Trash2 aria-hidden="true" className="h-4 w-4" />
              Remove
            </Button>
          </>
        )}
        <button
          type="button"
          aria-expanded={moreOpen}
          onClick={() => setMoreOpen((open) => !open)}
          className="ml-auto flex min-h-11 items-center gap-1.5 rounded-2xl px-3 text-sm font-semibold text-cyan-700 transition hover:bg-cyan-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
        >
          {moreOpen ? "Less" : "More"}
          <ChevronDown aria-hidden="true" className={`h-4 w-4 motion-safe:transition-transform ${moreOpen ? "rotate-180" : ""}`} />
        </button>
      </footer>

      {fromDoctor ? (
        <p className="mt-2 text-xs leading-5 text-slate-600">Your doctor set this action. Ask them if you'd like to change it.</p>
      ) : null}

      {moreOpen ? <MoreDetails plan={plan} /> : null}
    </article>
  );
}

/** Coaching steps in the order you'd use them: start, then track, then what to do when it gets hard. */
function MoreDetails({ plan }: { plan: PlanItem }) {
  const steps = [
    plan.goal && plan.nextStep ? { label: "How to start", icon: Flag, tone: "indigo" as const, text: plan.nextStep } : null,
    plan.measure ? { label: "How to track", icon: Target, tone: "emerald" as const, text: plan.measure } : null,
    plan.barrier ? { label: "If it gets hard", icon: LifeBuoy, tone: "amber" as const, text: plan.barrier } : null,
  ].filter((step): step is NonNullable<typeof step> => step !== null);

  return (
    <div className="mt-4 grid gap-3 border-t border-slate-100 pt-4 motion-safe:animate-rise-in">
      <ol className="grid gap-3 sm:grid-cols-3">
        {steps.map((step, index) => (
          <Detail key={step.label} number={index + 1} label={step.label} icon={step.icon} tone={step.tone}>
            {sentenceCase(step.text)}
          </Detail>
        ))}
      </ol>

      {plan.guidelineSources?.length ? (
        <p className="flex items-start gap-2 px-1 text-xs leading-5 text-slate-600">
          <BookOpen aria-hidden="true" className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>
            {plan.guidelineSources
              .map((source) => `${source.source_name}${source.page ? `, p. ${source.page}` : ""}${source.section ? ` (${source.section})` : ""}`)
              .join("; ")}
          </span>
        </p>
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
    <li className={`rounded-2xl p-4 ${style.box}`}>
      <h4 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
        <span aria-hidden="true" className={`grid h-7 w-7 shrink-0 place-items-center rounded-lg ${style.icon}`}>
          <Icon className="h-4 w-4" />
        </span>
        {number}. {label}
      </h4>
      <p className="mt-2 text-sm leading-6 text-slate-700">{children}</p>
    </li>
  );
}

function ordinalRank(rank: number) {
  return `#${rank}`;
}

function DriverChip({ driver, describedBy }: { driver: RiskDriver; describedBy: string }) {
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
