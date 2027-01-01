import { useState } from "react";
import { parseISO } from "date-fns";
import { formatDate } from "../../../components/scheduling/format";
import { BellPlus, BellRing, CalendarClock, Check, Gauge, Loader2, OctagonAlert, RefreshCw, ShieldCheck, SlidersHorizontal } from "lucide-react";
import { createReminder, type ReminderRecord } from "../reminders/reminderApi";
import { Button } from "../../../components/ui/Button";
import { SURFACE } from "../../../components/ui/surface";
import { categoryStyle } from "./categoryStyle";
import { DoctorNotesFooter, ReviewActionButton, ReviewStatusText } from "./ReviewStatus";
import { SEE_DOCTOR_BANNER, WARNING_SIGN_BANNER } from "./safetyMessages";
import type { ActionPlanPreferences, GeneratedActionPlan, PlanConstraints, Reassessment } from "./types";

const PREFERENCE_LABELS = {
  time_per_day: { "5-10": "5–10 min exercise", "15-20": "15–20 min exercise", "30+": "30+ min exercise" },
  readiness: { start_small: "Start small", somewhat_ready: "Somewhat ready", very_ready: "Very ready" },
  main_barriers: { busy: "Busy", low_energy: "Low energy", cost: "Cost", forgetful: "Forgetful", motivation: "Motivation" },
  diets: { halal: "Halal", vegetarian: "Vegetarian" },
} as const;

function preferenceChips(preferences: ActionPlanPreferences, exerciseAllowed: boolean) {
  return [
    exerciseAllowed ? PREFERENCE_LABELS.time_per_day[preferences.time_per_day] : null,
    PREFERENCE_LABELS.readiness[preferences.readiness],
    ...preferences.main_barriers.map((barrier) => PREFERENCE_LABELS.main_barriers[barrier]),
    ...preferences.diets.map((diet) => PREFERENCE_LABELS.diets[diet]),
    preferences.takes_prescribed_medicine ? "Takes prescribed medicine" : null,
  ].filter(Boolean);
}

/**
 * Topics a plan title can name, and the action categories that cover them. Used to catch an AI title that
 * names a topic with no matching action (e.g. "…and Quit Smoking" after the smoking action was removed).
 */
const TITLE_TOPICS: { pattern: RegExp; factors: string[] }[] = [
  { pattern: /smok|cigarette|tobacco|vap/i, factors: ["smoking"] },
  { pattern: /alcohol/i, factors: ["alcohol"] },
  { pattern: /weight/i, factors: ["weight"] },
  { pattern: /cholesterol|saturated fat/i, factors: ["cholesterol"] },
  { pattern: /sugar|glucose|diabet/i, factors: ["glucose"] },
  { pattern: /blood pressure|hypertension|\bbp\b|salt/i, factors: ["blood_pressure", "bp_urgent"] },
  { pattern: /sleep/i, factors: ["sleep"] },
  { pattern: /stress/i, factors: ["stress"] },
];

/** The plan title, unless it names a topic the plan has no action for; then one built from the actions. */
export function planDisplayTitle(plan: GeneratedActionPlan) {
  const factors = new Set(plan.items.map((item) => item.factorKey));
  const mismatched = TITLE_TOPICS.some(
    (topic) => topic.pattern.test(plan.title) && !topic.factors.some((factor) => factors.has(factor)),
  );
  if (!mismatched && plan.title.trim()) return plan.title;
  const labels = [...new Set(plan.items.map((item) => categoryStyle(item.factorKey).label))].slice(0, 3);
  return labels.length ? `Your plan: ${labels.join(", ").replace(/, ([^,]*)$/, " and $1")}` : "Your action plan";
}

/** Title, the answers the plan was tailored to, its exercise limits, the fixed safety line and the doctor's notes. */
export function PlanHeader({
  plan,
  busy,
  onEditAnswers,
  userId,
  reminders = [],
  onRemindersChanged,
  requestingReview = false,
  reviewError = null,
  onRequestReview,
  onBookVisit,
}: {
  plan: GeneratedActionPlan;
  busy: boolean;
  onEditAnswers: () => void;
  userId?: string;
  reminders?: ReminderRecord[];
  onRemindersChanged?: () => void;
  requestingReview?: boolean;
  reviewError?: string | null;
  onRequestReview?: () => void;
  /** The doctor asked for a visit: opens appointment booking. */
  onBookVisit?: () => void;
}) {
  const chips = plan.preferences ? preferenceChips(plan.preferences, plan.constraints?.exercise.allowed !== false) : [];
  const checked = plan.quality?.checked;
  const screeningFlagged = Boolean(plan.constraints?.exercise.screening_flags?.length);
  const banner = plan.constraints?.exercise.restricted_reason === "warning_sign" ? WARNING_SIGN_BANNER : SEE_DOCTOR_BANNER;

  return (
    <section className={`${SURFACE} overflow-hidden motion-safe:animate-fade-in`} aria-labelledby="action-plan-title">
      <div className="p-5 sm:p-6">
        {screeningFlagged ? (
          <div role="alert" className="mb-5 flex items-start gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm leading-6 text-amber-900">
            <OctagonAlert aria-hidden="true" className="mt-0.5 h-5 w-5 shrink-0 text-amber-700" />
            <p>
              <strong className="font-semibold">{banner.title}.</strong> {banner.body}
            </p>
          </div>
        ) : null}

        {plan.review?.clearanceSuspended ? (
          <div role="status" className="mb-5 flex items-start gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm leading-6 text-amber-900">
            <OctagonAlert aria-hidden="true" className="mt-0.5 h-5 w-5 shrink-0 text-amber-700" />
            <p>{suspendedText(plan)}</p>
          </div>
        ) : null}

        {/* Quiet top row: review status and safety check on the left, plan tools on the right. */}
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            {plan.review ? (
              <ReviewStatusText review={plan.review} />
            ) : (
              <p className="text-xs font-semibold uppercase tracking-wider text-cyan-800">Your action plan</p>
            )}
            {checked ? (
              <span className="inline-flex items-center gap-1 text-xs font-medium text-slate-500" title="Checked for medication, diagnosis and unsupported figures">
                <ShieldCheck aria-hidden="true" className="h-3.5 w-3.5" />
                Safety-checked
              </span>
            ) : null}
          </div>
          <div className="-mr-2 flex flex-wrap items-center">
            {chips.length ? (
              <Button variant="ghost" onClick={onEditAnswers} disabled={busy} className="min-h-9! px-3! py-1!">
                <SlidersHorizontal aria-hidden="true" className="h-4 w-4" />
                Edit preferences
              </Button>
            ) : null}
            <Button variant="ghost" onClick={onEditAnswers} disabled={busy} className="min-h-9! px-3! py-1!">
              {busy ? <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" /> : <RefreshCw aria-hidden="true" className="h-4 w-4" />}
              New plan
            </Button>
          </div>
        </div>

        {/* Title, with the review's next step as the one primary button. */}
        <div className="mt-2 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <h2 id="action-plan-title" className="min-w-0 text-2xl font-bold tracking-tight text-slate-950">
            {planDisplayTitle(plan)}
          </h2>
          {plan.review && onRequestReview ? (
            <div className="shrink-0">
              <ReviewActionButton review={plan.review} busy={requestingReview} onRequestReview={onRequestReview} onBookVisit={onBookVisit} />
            </div>
          ) : null}
        </div>
        {reviewError ? (
          <p role="alert" className="mt-2 text-sm font-medium text-red-700">
            {reviewError}
          </p>
        ) : null}

        {chips.length ? (
          <p className="mt-3 text-sm text-slate-600">
            <span className="font-medium text-slate-700">Tailored to</span> {chips.join(" · ")}
          </p>
        ) : null}

        <div className="mt-3 flex flex-wrap items-start gap-x-4 gap-y-2">
          {plan.constraints ? <LimitsLine constraints={plan.constraints} /> : null}
          {plan.reassessment && userId ? (
            <ReassessmentLine
              planId={plan.action_plan_id}
              reassessment={plan.reassessment}
              userId={userId}
              reminders={reminders}
              onChanged={onRemindersChanged}
            />
          ) : null}
        </div>
      </div>
      <DoctorNotesFooter review={plan.review} />
    </section>
  );
}

const reassessmentLink = (planId: string) => `reassessment:${planId}`;

/** "Check your risk again by <date>" (interval by risk tier) with a one-tap reminder on that date. */
function ReassessmentLine({
  planId,
  reassessment,
  userId,
  reminders,
  onChanged,
}: {
  planId: string;
  reassessment: Reassessment;
  userId: string;
  reminders: ReminderRecord[];
  onChanged?: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const due = parseISO(reassessment.dueDate);
  const hasReminder = reminders.some((reminder) => reminder.linked_item === reassessmentLink(planId) && reminder.status === "scheduled");

  const remind = async () => {
    setBusy(true);
    setError(null);
    try {
      await createReminder({
        user_id: userId,
        title: "Check your heart risk again",
        description: "Run a new risk assessment to see how your changes are going.",
        reminder_time: new Date(`${reassessment.dueDate}T09:00`).toISOString(),
        linked_item: reassessmentLink(planId),
        repeat_interval: "once",
        email_enabled: false,
      });
      onChanged?.();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to set the reminder.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <p className="flex min-h-7 flex-wrap items-center gap-x-2 gap-y-1 text-xs font-medium text-slate-700">
      <CalendarClock aria-hidden="true" className="h-3.5 w-3.5 text-cyan-700" />
      Check your risk again by {formatDate(due)}
      {hasReminder ? (
        <span className="inline-flex items-center gap-1 rounded-full bg-cyan-50 px-2 py-0.5 font-semibold text-cyan-800 ring-1 ring-cyan-200">
          <BellRing aria-hidden="true" className="h-3.5 w-3.5" />
          Reminder set
          <Check aria-hidden="true" className="h-3 w-3" />
        </span>
      ) : (
        <button
          type="button"
          onClick={() => void remind()}
          disabled={busy}
          className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-semibold text-cyan-700 hover:bg-cyan-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 disabled:opacity-50"
        >
          {busy ? <Loader2 aria-hidden="true" className="h-3.5 w-3.5 animate-spin" /> : <BellPlus aria-hidden="true" className="h-3.5 w-3.5" />}
          Remind me to recheck
        </button>
      )}
      {error ? <span className="w-full text-red-700">{error}</span> : null}
    </p>
  );
}

/** Fallback wording for a suspended clearance (the server puts its own line first in the doctor's `why`). */
const SUSPENDED_FALLBACK =
  "Your doctor's exercise clearance is on hold because of a new reading or answer. Activity stays limited until your doctor reviews your plan.";

function suspendedText(plan: GeneratedActionPlan) {
  const line = plan.constraints?.doctor?.why?.find((entry) => entry.includes("clearance is on hold"));
  return line ?? SUSPENDED_FALLBACK;
}

function limitsSummary(exercise: PlanConstraints["exercise"]) {
  if (exercise.allowed === false) {
    return exercise.restricted_reason === "doctor_instruction" ? "No exercise for now · your doctor's advice" : "No exercise for now · see a doctor";
  }
  if (exercise.restricted) {
    const who = exercise.restricted_reason === "doctor_instruction" ? " (your doctor)" : "";
    return `Light activity only${who} · up to ${exercise.max_minutes_per_session} min`;
  }
  return `Exercise: up to ${exercise.max_minutes_per_session} min a session`;
}

/**
 * One-line exercise limits with a "Why?" toggle: the doctor's standing instructions first (clearance, caps, diet
 * limits, foods to avoid, follow-up), then the reasons from the rules file.
 */
function LimitsLine({ constraints }: { constraints: PlanConstraints }) {
  const { exercise } = constraints;
  const doctorLines = constraints.doctor?.why ?? [];
  const otherLines = constraints.why.filter((line) => !doctorLines.includes(line));
  const limited = exercise.restricted || exercise.allowed === false;
  return (
    <details className="group text-xs">
      <summary
        className={`inline-flex cursor-pointer list-none items-center gap-1.5 rounded-full px-2.5 py-1 font-medium ring-1 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 ${
          limited ? "bg-amber-50 text-amber-800 ring-amber-200" : "bg-white text-slate-700 ring-slate-200"
        }`}
      >
        <Gauge aria-hidden="true" className="h-3.5 w-3.5" />
        {limitsSummary(exercise)}
        <span className="font-semibold text-cyan-700">Why?</span>
      </summary>
      <div className="mt-2 grid max-w-xl gap-2 pl-1 leading-5 text-slate-600 motion-safe:animate-fade-in">
        {doctorLines.length ? (
          <div>
            <p className="font-semibold text-slate-800">From your doctor</p>
            <ul className="mt-0.5 grid gap-1">
              {doctorLines.map((line) => (
                <li key={line}>• {line}</li>
              ))}
            </ul>
          </div>
        ) : null}
        {otherLines.length ? (
          <div>
            {doctorLines.length ? <p className="font-semibold text-slate-800">From your answers and the guidelines</p> : null}
            <ul className="mt-0.5 grid gap-1">
              {otherLines.map((line) => (
                <li key={line}>• {line}</li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </details>
  );
}
