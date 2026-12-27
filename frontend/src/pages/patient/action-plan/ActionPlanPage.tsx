import { useEffect, useState } from "react";
import { addDays } from "date-fns";
import { AlertCircle, ArrowRight, ClipboardList, ListChecks, Loader2, Pill } from "lucide-react";
import { Button } from "../../../components/ui/Button";
import { Dialog } from "../../../components/ui/Dialog";
import type { MyDoctor } from "../../../lib/appointments/appointmentsService";
import { ChooseClinician } from "../appointments/components/ChooseClinician";
import { createReminder, deleteReminder } from "../reminders/reminderApi";
import { ChooseClinicianError, fetchActionPlan, generateActionPlan, removeActionItem, requestReview, swapActionItem } from "./actionPlanApi";
import { GuidanceCards, relevantGuidance } from "./GuidanceCards";
import { defaultReminderFor, ItemReminder, remindersFor } from "./ItemReminder";
import { ActionPlanSkeleton, ActionPlanTable } from "./PlanCard";
import { PlanHeader } from "./PlanHeader";
import { isOneOff, readProgress, todayKey, writeProgress, type ProgressLog } from "./progress";
import { PreferencesQuestionnaire, rememberedPreferences } from "./PreferencesQuestionnaire";
import type { ActionPlanPageProps, ActionPlanPreferences, GeneratedActionPlan, Goal, PlanItem, PlanReview } from "./types";

type Message = { tone: "success" | "error"; text: string };

/** "How to reach your targets" is hidden for now; set to true to show it again. */
const SHOW_TARGET_GUIDANCE = false;

export function ActionPlanPage({ userId, assessmentId, reminders = [], onRemindersChanged, onBookAppointment, onDoctorChosen, guidanceAssessment }: ActionPlanPageProps) {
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
  const [choosingClinician, setChoosingClinician] = useState(false);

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

  /** "Ask my doctor to review" (and "Ask for another review"): the response is the plan with its new review state.
   *  A patient without a doctor is asked to choose one first. */
  async function askForReview(chosen?: MyDoctor) {
    if (!plan || requestingReview) return;
    setRequestingReview(true);
    setReviewError(null);
    try {
      const data = await requestReview(plan.action_plan_id, chosen?.doctor.doctor_id);
      setPlan(mapGeneratedActionPlan(data.action_plan));
      setChoosingClinician(false);
      if (chosen) onDoctorChosen?.(chosen.doctor.full_name);
    } catch (error) {
      if (error instanceof ChooseClinicianError) setChoosingClinician(true);
      else setReviewError(error instanceof Error ? error.message : "Unable to ask for a review. Please try again.");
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
            reviewError={choosingClinician ? null : reviewError}
            onRequestReview={() => void askForReview()}
            onBookVisit={
              onBookAppointment
                ? () => onBookAppointment({ reason: "Visit requested by your doctor after reviewing your action plan", suggestBefore: addDays(new Date(), 14) })
                : undefined
            }
          />

          {plan.preferences?.takes_prescribed_medicine ? <MedicineReminder /> : null}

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
      {SHOW_TARGET_GUIDANCE ? <GuidanceCards relevant={relevantGuidance(guidanceAssessment)} /> : null}

      {userId ? (
        <Dialog
          open={choosingClinician}
          onClose={() => {
            setChoosingClinician(false);
            setReviewError(null);
          }}
          title="Choose your clinician"
          description="The clinician you choose reviews this plan and becomes your doctor in this app. You can't change them online afterwards."
          size="lg"
        >
          <ChooseClinician
            userId={userId}
            actionLabel="Ask for a review"
            onChoose={(chosen) => void askForReview(chosen)}
            busy={requestingReview}
            error={reviewError}
          />
        </Dialog>
      ) : null}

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

/**
 * Shown when the patient said they take prescribed medicine. Fixed, read-only text: plans never include a medicine
 * action, so this makes clear that the plan is an addition to the treatment, not a replacement.
 */
function MedicineReminder() {
  return (
    <aside aria-labelledby="medicine-reminder-title" className="flex items-start gap-3 rounded-2xl border border-blue-100 bg-blue-50 p-4">
      <Pill aria-hidden="true" className="mt-0.5 h-5 w-5 shrink-0 text-blue-700" />
      <div className="text-sm leading-6 text-blue-950">
        <h3 id="medicine-reminder-title" className="font-semibold">Continue your prescribed medication</h3>
        <p>This plan does not replace it. Talk to your doctor or pharmacist before stopping or changing any medicine.</p>
      </div>
    </aside>
  );
}

/** First visit: a short prompt and the button that opens the questionnaire. */
function EmptyPlan({ assessmentId, isGenerating, onCreate }: { assessmentId?: string | null; isGenerating: boolean; onCreate: () => void }) {
  return (
    <section aria-labelledby="empty-plan-title" className="rounded-2xl border border-slate-200/80 bg-white shadow-sm">
      <div className="mx-auto max-w-md px-6 py-10 text-center">
        <span aria-hidden="true" className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-cyan-50 text-cyan-700">
          <ClipboardList className="h-6 w-6" />
        </span>
        <h3 id="empty-plan-title" className="mt-4 text-lg font-semibold text-slate-900">
          No action plan yet
        </h3>
        <Button onClick={onCreate} disabled={!assessmentId} className="mt-5 px-5">
          {isGenerating ? <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" /> : null}
          <span className="text-sm font-semibold">Create plan</span>
          <ArrowRight aria-hidden="true" className="h-4 w-4" />
        </Button>
        {assessmentId ? null : <p className="mt-3 text-sm text-slate-500">Complete a risk assessment first.</p>}
      </div>
    </section>
  );
}
