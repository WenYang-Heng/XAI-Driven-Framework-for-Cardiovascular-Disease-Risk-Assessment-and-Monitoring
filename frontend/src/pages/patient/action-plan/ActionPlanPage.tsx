import { useEffect, useState } from "react";
import { addDays } from "date-fns";
import { AlertCircle, ArrowRight, BookOpen, ClipboardList, Clock, ListChecks, Loader2, Target } from "lucide-react";
import { Button } from "../../../components/ui/Button";
import { createReminder, deleteReminder } from "../reminders/reminderApi";
import { fetchActionPlan, generateActionPlan, removeActionItem, requestReview, swapActionItem } from "./actionPlanApi";
import { GuidanceCards, relevantGuidance } from "./GuidanceCards";
import { defaultReminderFor, ItemReminder, remindersFor } from "./ItemReminder";
import { ActionPlanSkeleton, ActionPlanTable } from "./PlanCard";
import { PlanHeader } from "./PlanHeader";
import { isOneOff, readProgress, todayKey, writeProgress, type ProgressLog } from "./progress";
import { PreferencesQuestionnaire, rememberedPreferences } from "./PreferencesQuestionnaire";
import type { ActionPlanPageProps, ActionPlanPreferences, GeneratedActionPlan, Goal, PlanItem, PlanReview } from "./types";

type Message = { tone: "success" | "error"; text: string };

export function ActionPlanPage({ userId, assessmentId, reminders = [], onRemindersChanged, onBookAppointment, guidanceAssessment }: ActionPlanPageProps) {
  const [plan, setPlan] = useState<GeneratedActionPlan | null>(null);
  const [isGenerating, setIsGenerating] = useState(false);
  const [isLoadingPlan, setIsLoadingPlan] = useState(false);
  const [generationError, setGenerationError] = useState<string | null>(null);
  const [questionnaireOpen, setQuestionnaireOpen] = useState(false);
  const [busyItemId, setBusyItemId] = useState<string | null>(null);
  const [message, setMessage] = useState<Message | null>(null);
  const [progress, setProgress] = useState<ProgressLog>({});
  const [requestingReview, setRequestingReview] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);

  // Logged progress is per user and plan, kept in this browser (see progress.ts).
  useEffect(() => {
    setProgress(userId && plan ? readProgress(userId, plan.action_plan_id) : {});
  }, [userId, plan?.action_plan_id]);

  /** One-off actions toggle completed; repeating ones toggle "done today". */
  function toggleProgress(item: PlanItem) {
    if (!userId || !plan) return;
    const days = progress[item.id] ?? [];
    const today = todayKey();
    const oneOff = item.goal ? isOneOff(item.goal) : true;
    const next = oneOff
      ? days.length ? [] : [today]
      : days.includes(today) ? days.filter((day) => day !== today) : [...days, today];
    const updated = { ...progress, [item.id]: next };
    setProgress(updated);
    writeProgress(userId, plan.action_plan_id, updated);
  }

  useEffect(() => {
    if (!userId || !assessmentId) {
      setPlan(null);
      return;
    }

    let active = true;
    setIsLoadingPlan(true);
    setGenerationError(null);

    fetchActionPlan({ assessmentId, userId })
      .then((data) => {
        if (active) setPlan(data?.action_plan ? mapGeneratedActionPlan(data.action_plan) : null);
      })
      .catch((error) => {
        if (active) setGenerationError(error instanceof Error ? error.message : "Unable to load action plan.");
      })
      .finally(() => {
        if (active) setIsLoadingPlan(false);
      });

    return () => {
      active = false;
    };
  }, [assessmentId, userId]);

  function openQuestionnaire() {
    if (!userId || !assessmentId) {
      setGenerationError("Complete and save an assessment before generating an action plan.");
      return;
    }
    setQuestionnaireOpen(true);
  }

  async function handleGenerate(preferences: ActionPlanPreferences) {
    if (!userId || !assessmentId) return;
    setQuestionnaireOpen(false);
    setIsGenerating(true);
    setGenerationError(null);
    setMessage(null);
    try {
      const data = await generateActionPlan({ assessmentId, userId, regenerate: plan !== null, preferences });
      const generated = mapGeneratedActionPlan(data.action_plan);
      setPlan(generated);
      if (generated.remindersByDefault) await setDefaultReminders(generated.items, userId);
    } catch (error) {
      setGenerationError(error instanceof Error ? error.message : "Unable to generate action plan.");
    } finally {
      setIsGenerating(false);
    }
  }

  /** "I forget" turns reminders on by default: one per action with a goal, removable from its card. */
  async function setDefaultReminders(planItems: PlanItem[], user: string) {
    const results = await Promise.allSettled(
      planItems.filter((item) => item.goal).map((item) => createReminder(defaultReminderFor(item, user))),
    );
    const created = results.filter((result) => result.status === "fulfilled").length;
    if (created) {
      onRemindersChanged?.();
      setMessage({ tone: "success", text: `Reminders set for ${created} ${created === 1 ? "action" : "actions"}, because you chose "I forget". Remove any you don't need.` });
    }
  }

  /** Reminders for an action describe its old content, so they go when the action is swapped or removed. */
  async function dropItemReminders(item: PlanItem) {
    if (!userId) return 0;
    const linked = remindersFor(reminders, item.id);
    await Promise.all(linked.map((reminder) => deleteReminder(reminder.reminder_id, userId)));
    if (linked.length) onRemindersChanged?.();
    return linked.length;
  }

  async function runItemAction(item: PlanItem, action: "swap" | "remove") {
    if (!userId || !plan) return;
    setBusyItemId(item.id);
    setMessage(null);
    try {
      const data =
        action === "swap"
          ? await swapActionItem(plan.action_plan_id, item.id, userId)
          : await removeActionItem(plan.action_plan_id, item.id, userId);
      setPlan(mapGeneratedActionPlan(data.action_plan));
      const removedReminders = await dropItemReminders(item).catch(() => 0);
      const reminderNote = removedReminders ? " Reminder removed." : "";
      setMessage({ tone: "success", text: `${action === "swap" ? "Swapped" : "Removed"}.${reminderNote}` });
    } catch (error) {
      setMessage({ tone: "error", text: error instanceof Error ? error.message : "Something went wrong. Please try again." });
    } finally {
      setBusyItemId(null);
    }
  }

  /** "Ask my doctor to review" (and "Ask for another review"): the response is the plan with its new review state. */
  async function askForReview() {
    if (!plan || requestingReview) return;
    setRequestingReview(true);
    setReviewError(null);
    try {
      const data = await requestReview(plan.action_plan_id);
      setPlan(mapGeneratedActionPlan(data.action_plan));
    } catch (error) {
      setReviewError(error instanceof Error ? error.message : "Unable to ask for a review. Please try again.");
    } finally {
      setRequestingReview(false);
    }
  }

  const items = plan?.items ?? [];

  return (
    <section className="grid gap-6">
      {generationError ? (
        <div role="alert" className="rounded-2xl border border-red-100 bg-red-50 p-4 text-sm leading-6 text-red-700">
          {generationError}
        </div>
      ) : null}

      {isGenerating || isLoadingPlan ? (
        <>
          <div aria-hidden="true" className="h-48 animate-pulse rounded-[20px] bg-slate-100" />
          <ActionPlanSkeleton label={isGenerating ? "Generating your action plan" : "Loading your latest action plan"} count={isGenerating ? 3 : 2} />
        </>
      ) : plan && items.length ? (
        <>
          <PlanHeader
            plan={plan}
            busy={busyItemId !== null}
            onEditAnswers={openQuestionnaire}
            userId={userId}
            reminders={reminders}
            onRemindersChanged={onRemindersChanged}
            requestingReview={requestingReview}
            reviewError={reviewError}
            onRequestReview={() => void askForReview()}
            onBookVisit={
              onBookAppointment
                ? () => onBookAppointment({ reason: "Visit requested by your doctor after reviewing your action plan", suggestBefore: addDays(new Date(), 14) })
                : undefined
            }
          />

          {message ? (
            <div
              role={message.tone === "error" ? "alert" : "status"}
              className={`rounded-2xl border p-3 text-sm leading-6 motion-safe:animate-fade-in ${
                message.tone === "error" ? "border-red-100 bg-red-50 text-red-700" : "border-emerald-100 bg-emerald-50 text-emerald-800"
              }`}
            >
              {message.text}
            </div>
          ) : null}

          <div>
            <div className="mb-3 flex items-center gap-2">
              <ListChecks aria-hidden="true" className="h-5 w-5 text-cyan-700" />
              <h3 className="font-bold tracking-tight text-slate-950">Actions</h3>
            </div>
            <ActionPlanTable
              plans={items}
              exerciseOff={plan.constraints?.exercise.allowed === false}
              exerciseOffReason={plan.constraints?.exercise.restricted_reason ?? null}
              actions={{
                busyItemId,
                canRemove: items.length > 1,
                onSwap: (item) => void runItemAction(item, "swap"),
                onRemove: (item) => void runItemAction(item, "remove"),
                renderReminder: (item) =>
                  userId ? <ItemReminder item={item} userId={userId} reminders={reminders} onChanged={onRemindersChanged} /> : null,
                progress,
                onToggleProgress: toggleProgress,
                onBookAppointment: onBookAppointment
                  ? (item) => onBookAppointment({ reason: item.title.slice(0, 120), suggestBefore: addDays(new Date(), 7) })
                  : undefined,
              }}
            />
          </div>
        </>
      ) : (
        <EmptyPlan assessmentId={assessmentId} isGenerating={isGenerating} onCreate={openQuestionnaire} />
      )}

      <p className="flex items-start gap-2 text-xs leading-5 text-slate-600">
        <AlertCircle aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0" />
        Self-management support, not medical advice.
      </p>

      {/* Habits the score does not measure: guidance only, never a number (moved from the retired simulator). */}
      <GuidanceCards relevant={relevantGuidance(guidanceAssessment)} />

      {userId ? (
        <PreferencesQuestionnaire
          open={questionnaireOpen}
          userId={userId}
          initial={rememberedPreferences(userId, plan?.preferences)}
          regenerating={plan !== null}
          onClose={() => setQuestionnaireOpen(false)}
          onSubmit={(preferences) => void handleGenerate(preferences)}
        />
      ) : null}
    </section>
  );
}

function mapGeneratedActionPlan(rawPlan: any): GeneratedActionPlan {
  return {
    action_plan_id: rawPlan.action_plan_id,
    title: rawPlan.title,
    summary: rawPlan.summary,
    generated_by: rawPlan.generated_by,
    ai_model: rawPlan.ai_model,
    preferences: rawPlan.preferences ?? null,
    createdAt: rawPlan.created_at ?? new Date().toISOString(),
    remindersByDefault: rawPlan.reminders_by_default === true,
    reassessment: rawPlan.reassessment
      ? {
          riskCategory: rawPlan.reassessment.risk_category,
          intervalMonths: Number(rawPlan.reassessment.interval_months),
          dueDate: rawPlan.reassessment.due_date,
        }
      : null,
    quality: rawPlan.quality ?? null,
    constraints: rawPlan.constraints ?? null,
    review: rawPlan.review ? mapReview(rawPlan.review) : null,
    items: (rawPlan.items ?? []).map(
      (item: any): PlanItem => ({
        id: String(item.action_item_id),
        factorKey: item.factor_key ?? "general",
        pillar: item.pillar ?? "habits",
        driver: item.driver ?? null,
        goal: item.goal ? mapGoal(item.goal) : null,
        title: item.title,
        priority: priorityLabel(item.priority),
        factor: item.factor,
        timeframe: item.timeframe,
        reason: item.reason,
        nextStep: item.next_step,
        barrier: item.barrier_plan,
        measure: item.measure,
        specificExamples: item.specific_examples ?? [],
        status: item.status,
        guidelineSources: item.guideline_sources ?? [],
        templateId: item.template_id ?? null,
        helpsWith: item.helps_with ?? [],
        alsoCovers: item.also_covers ?? [],
        source: item.source === "doctor" || item.source === "template" ? item.source : "ai",
        locked: item.locked === true,
      }),
    ),
  };
}

function mapReview(review: any): PlanReview {
  return {
    status: review.status ?? "not_reviewed",
    modifiedSinceReview: review.modified_since_review === true,
    requestedAt: review.requested_at ?? null,
    flags: review.flags ?? [],
    reviewedAt: review.reviewed_at ?? null,
    reviewedBy: review.reviewed_by ?? null,
    noteToPatient: review.note_to_patient ?? null,
    doctorNote: review.doctor_note ?? null,
    clearanceSuspended: review.clearance_suspended === true,
  };
}

function mapGoal(goal: any): Goal {
  return {
    target: goal.target ?? "",
    sessionsPerWeek: Number(goal.sessions_per_week ?? 1),
    suggestedDays: goal.suggested_days ?? [],
  };
}

function priorityLabel(value: string): PlanItem["priority"] {
  if (value === "high") return "High Priority";
  if (value === "medium") return "Medium Priority";
  return "Supportive";
}

const PREVIEW_CHIPS = [
  { icon: Clock, label: "~1 min" },
  { icon: Target, label: "Based on your score" },
  { icon: BookOpen, label: "CPG 2018 guidance" },
];

/** First visit: what the plan is, what it takes, and the button that opens the questionnaire. */
function EmptyPlan({ assessmentId, isGenerating, onCreate }: { assessmentId?: string | null; isGenerating: boolean; onCreate: () => void }) {
  return (
    <section aria-labelledby="empty-plan-title" className="rounded-2xl border border-slate-200/80 bg-white shadow-sm">
      <div className="mx-auto max-w-md px-6 py-12 text-center">
        <span aria-hidden="true" className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-cyan-50 text-cyan-700">
          <ClipboardList className="h-6 w-6" />
        </span>
        <h3 id="empty-plan-title" className="mt-4 text-lg font-semibold text-slate-900">
          Build your personal action plan
        </h3>
        <p className="mt-1.5 text-sm leading-relaxed text-slate-500">
          Answer a few quick questions (~1 min) to get practical steps tailored to your risk profile and daily routine.
        </p>
        <ul className="mt-5 flex flex-wrap items-center justify-center gap-2">
          {PREVIEW_CHIPS.map(({ icon: Icon, label }) => (
            <li
              key={label}
              className="inline-flex items-center gap-1.5 rounded-full border border-slate-200/70 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-600"
            >
              <Icon aria-hidden="true" className="h-3.5 w-3.5 text-cyan-600" />
              {label}
            </li>
          ))}
        </ul>
        <Button onClick={onCreate} disabled={!assessmentId} className="mt-6 px-5">
          {isGenerating ? <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" /> : null}
          <span className="text-sm font-semibold">Create my plan</span>
          <ArrowRight aria-hidden="true" className="h-4 w-4" />
        </Button>
        {assessmentId ? null : <p className="mt-3 text-sm text-slate-500">Complete a risk assessment first.</p>}
      </div>
    </section>
  );
}
