import { useEffect, useState } from "react";
import { AlertCircle, ListChecks, Loader2, Sparkles } from "lucide-react";
import { EmptyState } from "../../../components/scheduling/EmptyState";
import { Button } from "../../../components/ui/Button";
import { Card } from "../../../components/ui/Card";
import { createReminder, deleteReminder } from "../reminders/reminderApi";
import { fetchActionPlan, generateActionPlan, removeActionItem, swapActionItem } from "./actionPlanApi";
import { defaultReminderFor, ItemReminder, remindersFor } from "./ItemReminder";
import { ActionPlanSkeleton, ActionPlanTable } from "./PlanCard";
import { PlanHeader } from "./PlanHeader";
import { PreferencesQuestionnaire, rememberedPreferences } from "./PreferencesQuestionnaire";
import type { ActionPlanPageProps, ActionPlanPreferences, GeneratedActionPlan, Goal, PlanItem } from "./types";

type Message = { tone: "success" | "error"; text: string };

export function ActionPlanPage({ userId, assessmentId, reminders = [], onRemindersChanged }: ActionPlanPageProps) {
  const [plan, setPlan] = useState<GeneratedActionPlan | null>(null);
  const [isGenerating, setIsGenerating] = useState(false);
  const [isLoadingPlan, setIsLoadingPlan] = useState(false);
  const [generationError, setGenerationError] = useState<string | null>(null);
  const [questionnaireOpen, setQuestionnaireOpen] = useState(false);
  const [busyItemId, setBusyItemId] = useState<string | null>(null);
  const [message, setMessage] = useState<Message | null>(null);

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
          <div aria-hidden="true" className="h-48 animate-pulse rounded-[22px] bg-slate-100" />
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
              actions={{
                busyItemId,
                canRemove: items.length > 1,
                onSwap: (item) => void runItemAction(item, "swap"),
                onRemove: (item) => void runItemAction(item, "remove"),
                renderReminder: (item) =>
                  userId ? <ItemReminder item={item} userId={userId} reminders={reminders} onChanged={onRemindersChanged} /> : null,
              }}
            />
          </div>
        </>
      ) : (
        <Card className="p-6">
          <EmptyState
            icon={Sparkles}
            title="No plan yet"
            action={
              <Button onClick={openQuestionnaire} disabled={!assessmentId}>
                {isGenerating ? <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" /> : <Sparkles aria-hidden="true" className="h-4 w-4" />}
                Create plan
              </Button>
            }
          >
            {assessmentId ? "4 quick questions, then a few simple actions." : "Complete a risk assessment first."}
          </EmptyState>
        </Card>
      )}

      <p className="flex items-start gap-2 text-xs leading-5 text-muted">
        <AlertCircle aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0" />
        Self-management support, not medical advice.
      </p>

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
      }),
    ),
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
