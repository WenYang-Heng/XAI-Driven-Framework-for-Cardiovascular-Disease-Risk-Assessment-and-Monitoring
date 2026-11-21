import { useState } from "react";
import { format, parseISO } from "date-fns";
import { BellPlus, BellRing, CalendarClock, Gauge, Loader2, OctagonAlert, Phone, RefreshCw, ShieldCheck } from "lucide-react";
import { createReminder, type ReminderRecord } from "../reminders/reminderApi";
import { Button } from "../../../components/ui/Button";
import { Card } from "../../../components/ui/Card";
import { RED_FLAG, SEE_DOCTOR_BANNER } from "./safetyMessages";
import type { ActionPlanPreferences, GeneratedActionPlan, PlanConstraints, Reassessment } from "./types";

const PREFERENCE_LABELS = {
  time_per_day: { "5-10": "5–10 min a day", "15-20": "15–20 min a day", "30+": "30+ min a day" },
  readiness: { start_small: "Start small", somewhat_ready: "Somewhat ready", very_ready: "Very ready" },
  main_barriers: { busy: "Busy", low_energy: "Low energy", cost: "Cost", forgetful: "Forgetful", motivation: "Motivation" },
  diets: { halal: "Halal", vegetarian: "Vegetarian" },
} as const;

function preferenceChips(preferences: ActionPlanPreferences) {
  return [
    PREFERENCE_LABELS.time_per_day[preferences.time_per_day],
    PREFERENCE_LABELS.readiness[preferences.readiness],
    ...preferences.main_barriers.map((barrier) => PREFERENCE_LABELS.main_barriers[barrier]),
    ...preferences.diets.map((diet) => PREFERENCE_LABELS.diets[diet]),
    preferences.takes_prescribed_medicine ? "Takes prescribed medicine" : null,
  ].filter(Boolean);
}

/** Title, the answers the plan was tailored to, and its exercise limits. */
export function PlanHeader({
  plan,
  busy,
  onEditAnswers,
  userId,
  reminders = [],
  onRemindersChanged,
}: {
  plan: GeneratedActionPlan;
  busy: boolean;
  onEditAnswers: () => void;
  userId?: string;
  reminders?: ReminderRecord[];
  onRemindersChanged?: () => void;
}) {
  const chips = plan.preferences ? preferenceChips(plan.preferences) : [];
  const checked = plan.quality?.checked;
  const screeningFlagged = Boolean(plan.constraints?.exercise.screening_flags?.length);

  return (
    <Card className="p-6 motion-safe:animate-fade-in">
      {screeningFlagged ? (
        <div role="alert" className="mb-5 flex items-start gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm leading-6 text-amber-900">
          <OctagonAlert aria-hidden="true" className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
          <p>
            <strong className="font-semibold">{SEE_DOCTOR_BANNER.title}.</strong> {SEE_DOCTOR_BANNER.body}
          </p>
        </div>
      ) : null}
      <div className="grid gap-6 md:grid-cols-[1fr_auto] md:items-center">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-xs font-semibold uppercase tracking-wider text-cyan-700">Your action plan</p>
            {checked ? (
              <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700" title="Checked for medication, diagnosis and unsupported figures">
                <ShieldCheck aria-hidden="true" className="h-3.5 w-3.5" />
                Safety-checked
              </span>
            ) : null}
          </div>
          <h2 className="mt-1.5 text-2xl font-bold tracking-tight text-slate-950">{plan.title}</h2>

          {chips.length ? (
            <div className="mt-3 flex flex-wrap items-center gap-1.5">
              {chips.map((chip) => (
                <span key={chip} className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-700">
                  {chip}
                </span>
              ))}
              <button
                type="button"
                onClick={onEditAnswers}
                disabled={busy}
                className="rounded-full px-2 py-1 text-xs font-semibold text-cyan-700 hover:bg-cyan-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 disabled:opacity-50"
              >
                Edit
              </button>
            </div>
          ) : null}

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
          <p className="mt-3 flex items-start gap-1.5 text-xs font-medium leading-5 text-red-700">
            <Phone aria-hidden="true" className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            {RED_FLAG}
          </p>
        </div>

        <div className="flex items-center">
          <Button variant="secondary" onClick={onEditAnswers} disabled={busy}>
            {busy ? <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" /> : <RefreshCw aria-hidden="true" className="h-4 w-4" />}
            New plan
          </Button>
        </div>
      </div>
    </Card>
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
    <p className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs font-medium text-slate-700">
      <CalendarClock aria-hidden="true" className="h-3.5 w-3.5 text-cyan-700" />
      Check your risk again by {format(due, "d MMM yyyy")}
      {hasReminder ? (
        <span className="inline-flex items-center gap-1 text-cyan-700">
          <BellRing aria-hidden="true" className="h-3.5 w-3.5" />
          Reminder set
        </span>
      ) : (
        <button
          type="button"
          onClick={() => void remind()}
          disabled={busy}
          className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-semibold text-cyan-700 hover:bg-cyan-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 disabled:opacity-50"
        >
          {busy ? <Loader2 aria-hidden="true" className="h-3.5 w-3.5 animate-spin" /> : <BellPlus aria-hidden="true" className="h-3.5 w-3.5" />}
          Remind me
        </button>
      )}
      {error ? <span className="w-full text-red-700">{error}</span> : null}
    </p>
  );
}

/** One-line exercise limits with a "Why?" toggle showing the plain-language reasons from the rules file. */
function LimitsLine({ constraints }: { constraints: PlanConstraints }) {
  const { exercise } = constraints;
  const summary =
    exercise.allowed === false
      ? "No exercise for now · see a doctor"
      : exercise.restricted
        ? `Light activity only · up to ${exercise.max_minutes_per_session} min`
        : `Exercise: up to ${exercise.max_minutes_per_session} min a session`;
  return (
    <details className="group mt-3 text-xs">
      <summary
        className={`inline-flex cursor-pointer list-none items-center gap-1.5 rounded-full px-2.5 py-1 font-medium ring-1 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 ${
          exercise.restricted ? "bg-amber-50 text-amber-800 ring-amber-200" : "bg-white text-slate-700 ring-slate-200"
        }`}
      >
        <Gauge aria-hidden="true" className="h-3.5 w-3.5" />
        {summary}
        <span className="font-semibold text-cyan-700">Why?</span>
      </summary>
      <ul className="mt-2 grid max-w-xl gap-1 pl-1 leading-5 text-muted motion-safe:animate-fade-in">
        {constraints.why.map((line) => (
          <li key={line}>• {line}</li>
        ))}
      </ul>
    </details>
  );
}
