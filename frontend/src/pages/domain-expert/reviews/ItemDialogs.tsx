import { useEffect, useState } from "react";
import { Loader2, Lock } from "lucide-react";
import { Button } from "../../../components/ui/Button";
import { Dialog } from "../../../components/ui/Dialog";
import { TextField } from "../components/Shared";
import {
  reviewsApi,
  ReviewApiError,
  type ItemFields,
  type Pillar,
  type ReasonCode,
  type ReviewDetail,
  type ReviewGoal,
  type ReviewItem,
  type Weekday,
} from "../reviewsApi";
import { IssueList, ReasonCodesField, TextArea, ToggleChip } from "./fields";
import { PILLARS, WEEKDAYS } from "./reviewLabels";

export type EditorTarget = { kind: "edit"; item: ReviewItem } | { kind: "add"; pillar: Pillar };

type Form = {
  title: string;
  next_step: string;
  target: string;
  sessions: number;
  days: Weekday[];
  reason: string;
  barrier_plan: string;
};

function formFor(target: EditorTarget): Form {
  if (target.kind === "add") {
    return { title: "", next_step: "", target: "", sessions: 1, days: [], reason: "", barrier_plan: "" };
  }
  const { item } = target;
  return {
    title: item.title ?? "",
    next_step: item.next_step ?? "",
    target: item.goal?.target ?? "",
    sessions: item.goal?.sessions_per_week ?? 1,
    days: item.goal?.suggested_days ?? [],
    reason: item.reason ?? "",
    barrier_plan: item.barrier_plan ?? "",
  };
}

/** The goal (target, times a week, days) and "If it gets hard" in the action editor. Hidden for now, as on the patient's plan:
 * an edit keeps the saved goal, and an added action gets the title as its target, once a week. */
const SHOW_GOAL_AND_COACHING = false;

const sameDays = (a: Weekday[], b: Weekday[]) => a.length === b.length && a.every((day) => b.includes(day));

/** Only what the doctor changed, so the feedback row's before/after shows the real edit. */
function changedFields(before: Form, after: Form): ItemFields {
  const fields: ItemFields = {};
  for (const key of ["title", "next_step", "reason", "barrier_plan"] as const) {
    if (after[key].trim() !== before[key].trim()) fields[key] = after[key].trim();
  }
  if (after.target.trim() !== before.target.trim() || after.sessions !== before.sessions || !sameDays(after.days, before.days)) {
    fields.goal = goal(after);
  }
  return fields;
}

const goal = (form: Form): ReviewGoal => ({
  target: form.target.trim() || form.title.trim(),
  sessions_per_week: form.sessions,
  suggested_days: form.days,
});

/** Edit an action or add one to a pillar. Saved actions become the doctor's and are locked for the patient. */
export function ItemEditorDialog({
  planId,
  target,
  onClose,
  onSaved,
}: {
  planId: string;
  target: EditorTarget | null;
  onClose: () => void;
  onSaved: (detail: ReviewDetail, message: string) => void;
}) {
  const [initial, setInitial] = useState<Form | null>(null);
  const [form, setForm] = useState<Form | null>(null);
  const [codes, setCodes] = useState<ReasonCode[]>([]);
  const [comment, setComment] = useState("");
  const [attempted, setAttempted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ReviewApiError | null>(null);

  useEffect(() => {
    if (!target) return;
    const start = formFor(target);
    setInitial(start);
    setForm(start);
    setCodes([]);
    setComment("");
    setAttempted(false);
    setError(null);
  }, [target]);

  if (!target || !form || !initial) return null;
  const isEdit = target.kind === "edit";
  const pillar = isEdit ? target.item.pillar : target.pillar;
  const pillarLabel = PILLARS.find((entry) => entry.key === pillar)?.label ?? pillar;
  const changes = isEdit ? changedFields(initial, form) : null;
  const unchanged = isEdit && changes !== null && !Object.keys(changes).length;
  const missingText = !form.title.trim() || !form.next_step.trim();
  const set = <K extends keyof Form>(key: K, value: Form[K]) => setForm({ ...form, [key]: value });

  async function save() {
    if (!form || !target) return;
    setAttempted(true);
    if (missingText || unchanged || (isEdit && !codes.length)) return;
    setBusy(true);
    setError(null);
    try {
      const feedback = { reason_codes: codes, comment };
      const detail =
        target.kind === "edit"
          ? await reviewsApi.editItem(planId, target.item.action_item_id, changes ?? {}, feedback)
          : await reviewsApi.addItem(
              planId,
              {
                title: form.title.trim(),
                next_step: form.next_step.trim(),
                pillar: target.pillar,
                goal: goal(form),
                ...(form.reason.trim() ? { reason: form.reason.trim() } : {}),
                ...(form.barrier_plan.trim() ? { barrier_plan: form.barrier_plan.trim() } : {}),
              },
              feedback,
            );
      onSaved(detail, isEdit ? "Action updated and locked for the patient." : "Action added and locked for the patient.");
    } catch (caught) {
      setError(caught instanceof ReviewApiError ? caught : new ReviewApiError("Unable to save this action.", 0));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={busy ? () => undefined : onClose}
      size="lg"
      title={isEdit ? "Edit action" : `Add an action · ${pillarLabel}`}
      description="Write it the way the patient should read it."
    >
      <form
        className="grid gap-4"
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <TextField label="Title" value={form.title} onChange={(value) => set("title", value.slice(0, 120))} />
        <TextArea label="First step" value={form.next_step} onChange={(value) => set("next_step", value)} maxLength={300} rows={2} />
        {attempted && missingText ? (
          <p role="alert" className="-mt-2 text-xs font-bold text-red-700">
            The title and first step can't be empty.
          </p>
        ) : null}

        {SHOW_GOAL_AND_COACHING ? (
        <fieldset className="grid gap-3 rounded-2xl bg-slate-50 p-4">
          <legend className="sr-only">Goal</legend>
          <p className="text-xs font-semibold text-cyan-800">Goal</p>
          <TextField
            label="Target"
            value={form.target}
            onChange={(value) => set("target", value.slice(0, 80))}
            placeholder={form.title || "e.g. Check BP at home"}
            helperText="Left empty, the title is used."
          />
          <label className="block">
            <span className="text-sm font-semibold text-slate-700">Times a week</span>
            <select
              className="mt-2 min-h-12 w-full rounded-2xl border border-slate-200 bg-white px-4 text-sm font-medium text-slate-900 outline-none focus:border-cyan-400 focus:ring-4 focus:ring-cyan-100 sm:w-40"
              value={form.sessions}
              onChange={(event) => set("sessions", Number(event.target.value))}
            >
              {[1, 2, 3, 4, 5, 6, 7].map((count) => (
                <option key={count} value={count}>
                  {count}
                </option>
              ))}
            </select>
          </label>
          <div>
            <p className="text-sm font-semibold text-slate-700">Suggested days (optional)</p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {WEEKDAYS.map(({ key, short }) => (
                <ToggleChip
                  key={key}
                  pressed={form.days.includes(key)}
                  onToggle={() => set("days", form.days.includes(key) ? form.days.filter((day) => day !== key) : [...form.days, key])}
                >
                  {short}
                </ToggleChip>
              ))}
            </div>
          </div>
        </fieldset>
        ) : null}

        <TextArea label="Why this matters (optional)" value={form.reason} onChange={(value) => set("reason", value)} maxLength={600} rows={2} />
        {SHOW_GOAL_AND_COACHING ? (
          <TextArea label="If it gets hard (optional)" value={form.barrier_plan} onChange={(value) => set("barrier_plan", value)} maxLength={300} rows={2} />
        ) : null}

        <ReasonCodesField
          codes={codes}
          onCodes={setCodes}
          comment={comment}
          onComment={setComment}
          required={isEdit}
          showMissing={attempted}
        />

        <p className="flex items-start gap-2 rounded-2xl bg-cyan-50 px-4 py-3 text-xs leading-5 text-cyan-900">
          <Lock aria-hidden="true" className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          Once saved, this action is yours: the patient can't swap or remove it, and it carries over when they make a new plan.
          Guideline citations are cleared.
        </p>

        {attempted && unchanged ? <p className="text-xs font-bold text-amber-700">Nothing has changed yet.</p> : null}
        {error ? <IssueList message={error.message} issues={error.issues} /> : null}

        <div className="flex flex-wrap justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button type="submit" disabled={busy}>
            {busy ? <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" /> : null}
            {isEdit ? "Save changes" : "Add action"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

/** Remove an action: at least one reason code; reasons and comment go in the DELETE query string. */
export function RemoveItemDialog({
  planId,
  item,
  onClose,
  onRemoved,
}: {
  planId: string;
  item: ReviewItem | null;
  onClose: () => void;
  onRemoved: (detail: ReviewDetail, message: string) => void;
}) {
  const [codes, setCodes] = useState<ReasonCode[]>([]);
  const [comment, setComment] = useState("");
  const [attempted, setAttempted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ReviewApiError | null>(null);

  useEffect(() => {
    setCodes([]);
    setComment("");
    setAttempted(false);
    setError(null);
  }, [item]);

  if (!item) return null;

  async function remove() {
    if (!item) return;
    setAttempted(true);
    if (!codes.length) return;
    setBusy(true);
    setError(null);
    try {
      onRemoved(await reviewsApi.removeItem(planId, item.action_item_id, { reason_codes: codes, comment }), "Action removed.");
    } catch (caught) {
      setError(caught instanceof ReviewApiError ? caught : new ReviewApiError("Unable to remove this action.", 0));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open onClose={busy ? () => undefined : onClose} title="Remove this action?" description={item.title}>
      <div className="grid gap-4">
        <ReasonCodesField codes={codes} onCodes={setCodes} comment={comment} onComment={setComment} required showMissing={attempted} />
        {error ? <IssueList message={error.message} issues={error.issues} /> : null}
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="ghost" onClick={onClose} disabled={busy}>
            Keep
          </Button>
          <Button onClick={() => void remove()} disabled={busy} className="bg-red-600! hover:bg-red-700!">
            {busy ? <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" /> : null}
            Remove
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
