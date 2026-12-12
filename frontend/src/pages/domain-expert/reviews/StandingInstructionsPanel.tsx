import { useEffect, useState } from "react";
import { Loader2, Plus, X } from "lucide-react";
import { Button } from "../../../components/ui/Button";
import { Dialog } from "../../../components/ui/Dialog";
import { SCREENING_QUESTIONS } from "../../patient/action-plan/safetyMessages";
import { formatDate } from "../utils";
import { reviewsApi, ReviewApiError, type CareDirective, type SavedCareDirective } from "../reviewsApi";
import { IssueList, TextArea, ToggleChip } from "./fields";
import { CLEARANCE_OPTIONS, DIET_TAGS, FOLLOW_UP_TIMINGS, TOPICS } from "./reviewLabels";

const EMPTY: CareDirective = {
  exercise_clearance: null,
  acknowledged_safety_flags: [],
  max_minutes: null,
  max_sessions: null,
  clinical_diet_tags: [],
  foods_to_avoid: [],
  diet_focus: [],
  topics_include: [],
  topics_exclude: [],
  follow_up_timing: null,
  doctor_note: null,
};

const MINUTE_OPTIONS = [5, 10, 15, 20, 25, 30, 40, 45, 60];
const MAX_FOODS = 20;

function toForm(saved: SavedCareDirective | null): CareDirective {
  if (!saved) return EMPTY;
  return {
    exercise_clearance: saved.exercise_clearance ?? null,
    acknowledged_safety_flags: saved.acknowledged_safety_flags ?? [],
    max_minutes: saved.max_minutes ?? null,
    max_sessions: saved.max_sessions ?? null,
    clinical_diet_tags: saved.clinical_diet_tags ?? [],
    foods_to_avoid: saved.foods_to_avoid ?? [],
    diet_focus: saved.diet_focus ?? [],
    topics_include: saved.topics_include ?? [],
    topics_exclude: saved.topics_exclude ?? [],
    follow_up_timing: saved.follow_up_timing ?? null,
    doctor_note: saved.doctor_note ?? null,
  };
}

const questionLabel = (key: string) => SCREENING_QUESTIONS.find((question) => question.key === key)?.label ?? key;
const toggled = (list: string[], value: string) => (list.includes(value) ? list.filter((entry) => entry !== value) : [...list, value]);

/** The patient's standing instructions (patient_care_directives): every plan generated afterwards follows them. */
export function StandingInstructionsPanel({
  open,
  patientId,
  patientName,
  saved,
  yesAnswers,
  onClose,
  onSaved,
}: {
  open: boolean;
  patientId: string;
  patientName: string;
  saved: SavedCareDirective | null;
  /** Safety questions the patient answered "yes" on this plan's questionnaire. */
  yesAnswers: string[];
  onClose: () => void;
  onSaved: (saved: SavedCareDirective) => void;
}) {
  const [form, setForm] = useState<CareDirective>(() => toForm(saved));
  const [food, setFood] = useState("");
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ReviewApiError | null>(null);

  useEffect(() => {
    if (!open) return;
    setForm(toForm(saved));
    setFood("");
    setConfirmDiscard(false);
    setError(null);
  }, [open, saved]);

  const dirty = JSON.stringify(form) !== JSON.stringify(toForm(saved)) || food.trim() !== "";
  const set = <K extends keyof CareDirective>(key: K, value: CareDirective[K]) => setForm((current) => ({ ...current, [key]: value }));
  // Current "yes" answers first, then any acknowledged earlier that the patient no longer reports.
  const safetyKeys = [...new Set([...yesAnswers, ...form.acknowledged_safety_flags])];

  function requestClose() {
    if (busy) return;
    if (dirty && !confirmDiscard) {
      setConfirmDiscard(true);
      return;
    }
    onClose();
  }

  function addFood() {
    const value = food.trim();
    if (!value || form.foods_to_avoid.length >= MAX_FOODS) return;
    if (!form.foods_to_avoid.some((entry) => entry.toLowerCase() === value.toLowerCase())) set("foods_to_avoid", [...form.foods_to_avoid, value]);
    setFood("");
  }

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const foods = food.trim() && !form.foods_to_avoid.includes(food.trim()) ? [...form.foods_to_avoid, food.trim()] : form.foods_to_avoid;
      const note = form.doctor_note?.trim() || null;
      onSaved(await reviewsApi.saveDirective(patientId, { ...form, foods_to_avoid: foods.slice(0, MAX_FOODS), doctor_note: note }));
    } catch (caught) {
      setError(caught instanceof ReviewApiError ? caught : new ReviewApiError("Unable to save the instructions.", 0));
    } finally {
      setBusy(false);
    }
  }

  const select = "mt-2 min-h-11 w-full rounded-2xl border border-slate-200 bg-white px-4 text-sm font-medium text-slate-900 outline-none focus:border-cyan-400 focus:ring-4 focus:ring-cyan-100";
  const minuteOptions = form.max_minutes && !MINUTE_OPTIONS.includes(form.max_minutes) ? [...MINUTE_OPTIONS, form.max_minutes].sort((a, b) => a - b) : MINUTE_OPTIONS;

  return (
    <Dialog
      open={open}
      onClose={requestClose}
      placement="right"
      title="Standing instructions"
      description={`For ${patientName}. Every plan generated from now on follows these.`}
    >
      <form
        className="grid gap-6 pb-2"
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <fieldset className="grid gap-2">
          <legend className="mb-1 text-sm font-semibold text-slate-900">Exercise clearance</legend>
          {saved?.exercise_clearance && saved.updated_at ? (
            <p className="rounded-xl bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-900">
              Cleared on {formatDate(saved.updated_at)}. Confirm there are no new or worsening symptoms.
            </p>
          ) : null}
          {CLEARANCE_OPTIONS.map((option) => (
            <label key={option.label} className="flex cursor-pointer items-start gap-3 rounded-xl px-2 py-1.5 hover:bg-slate-50">
              <input
                type="radio"
                name="exercise-clearance"
                className="mt-1 h-4 w-4 accent-cyan-600"
                checked={form.exercise_clearance === option.value}
                onChange={() => set("exercise_clearance", option.value)}
              />
              <span>
                <span className="block text-sm font-semibold text-slate-800">{option.label}</span>
                <span className="block text-xs leading-5 text-slate-500">{option.hint}</span>
              </span>
            </label>
          ))}
        </fieldset>

        <fieldset className="grid gap-2">
          <legend className="mb-1 text-sm font-semibold text-slate-900">Safety answers you've seen</legend>
          {safetyKeys.length ? (
            <>
              <p className="text-xs leading-5 text-slate-500">
                Tick the “yes” answers you know about. Any “yes” answer you don't tick keeps activity light and puts the plan back in your queue.
              </p>
              {safetyKeys.map((key) => (
                <label key={key} className="flex cursor-pointer items-start gap-3 rounded-xl px-2 py-1.5 hover:bg-slate-50">
                  <input
                    type="checkbox"
                    className="mt-1 h-4 w-4 accent-cyan-600"
                    checked={form.acknowledged_safety_flags.includes(key)}
                    onChange={() => set("acknowledged_safety_flags", toggled(form.acknowledged_safety_flags, key))}
                  />
                  <span className="text-sm text-slate-800">
                    {questionLabel(key)}
                    {!yesAnswers.includes(key) ? <span className="ml-1 text-xs text-slate-500">(not a current answer)</span> : null}
                  </span>
                </label>
              ))}
            </>
          ) : (
            <p className="text-xs leading-5 text-slate-500">The patient answered “no” to every safety question.</p>
          )}
        </fieldset>

        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block text-sm font-semibold text-slate-900">
            Max minutes a session
            <select className={select} value={form.max_minutes ?? ""} onChange={(event) => set("max_minutes", event.target.value ? Number(event.target.value) : null)}>
              <option value="">No limit</option>
              {minuteOptions.map((minutes) => (
                <option key={minutes} value={minutes}>
                  {minutes} min
                </option>
              ))}
            </select>
          </label>
          <label className="block text-sm font-semibold text-slate-900">
            Max days a week
            <select className={select} value={form.max_sessions ?? ""} onChange={(event) => set("max_sessions", event.target.value ? Number(event.target.value) : null)}>
              <option value="">No limit</option>
              {[1, 2, 3, 4, 5, 6, 7].map((days) => (
                <option key={days} value={days}>
                  {days}
                </option>
              ))}
            </select>
          </label>
          <p className="text-xs leading-5 text-slate-500 sm:col-span-2">Ceilings: the plan never asks for more than the patient said they can do.</p>
        </div>

        <fieldset className="grid gap-2">
          <legend className="mb-1 text-sm font-semibold text-slate-900">Clinical diet limits</legend>
          {DIET_TAGS.map((tag) => (
            <label key={tag.key} className="flex cursor-pointer items-center gap-3 rounded-xl px-2 py-1.5 hover:bg-slate-50">
              <input
                type="checkbox"
                className="h-4 w-4 accent-cyan-600"
                checked={form.clinical_diet_tags.includes(tag.key)}
                onChange={() => set("clinical_diet_tags", toggled(form.clinical_diet_tags, tag.key))}
              />
              <span className="text-sm text-slate-800">{tag.label}</span>
            </label>
          ))}
        </fieldset>

        <div className="grid gap-2">
          <label htmlFor="food-to-avoid" className="text-sm font-semibold text-slate-900">
            Foods to avoid
          </label>
          <div className="flex gap-2">
            <input
              id="food-to-avoid"
              className="min-h-11 flex-1 rounded-2xl border border-slate-200 px-4 text-sm outline-none focus:border-cyan-400 focus:ring-4 focus:ring-cyan-100"
              value={food}
              maxLength={60}
              placeholder="e.g. salted fish"
              onChange={(event) => setFood(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  event.preventDefault();
                  addFood();
                }
              }}
            />
            <Button type="button" variant="secondary" onClick={addFood} disabled={!food.trim() || form.foods_to_avoid.length >= MAX_FOODS}>
              <Plus aria-hidden="true" className="h-4 w-4" />
              Add
            </Button>
          </div>
          {form.foods_to_avoid.length ? (
            <ul className="flex flex-wrap gap-1.5">
              {form.foods_to_avoid.map((entry) => (
                <li key={entry} className="inline-flex items-center gap-1 rounded-full bg-slate-100 py-1 pl-3 pr-1 text-sm text-slate-800 ring-1 ring-slate-200">
                  {entry}
                  <button
                    type="button"
                    aria-label={`Remove ${entry}`}
                    onClick={() => set("foods_to_avoid", form.foods_to_avoid.filter((value) => value !== entry))}
                    className="grid h-6 w-6 place-items-center rounded-full text-slate-500 hover:bg-slate-200 hover:text-slate-900"
                  >
                    <X aria-hidden="true" className="h-3.5 w-3.5" />
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
        </div>

        <TopicGroup
          label="Always include (when it applies)"
          hint="Only adds a topic that already fits the patient and the safety rules."
          selected={form.topics_include}
          onToggle={(key) => setForm((current) => ({ ...current, topics_include: toggled(current.topics_include, key), topics_exclude: current.topics_exclude.filter((entry) => entry !== key) }))}
        />
        <TopicGroup
          label="Leave out"
          hint="Safety actions can't be left out."
          selected={form.topics_exclude}
          onToggle={(key) => setForm((current) => ({ ...current, topics_exclude: toggled(current.topics_exclude, key), topics_include: current.topics_include.filter((entry) => entry !== key) }))}
        />

        <label className="block text-sm font-semibold text-slate-900">
          Follow-up timing
          <select className={select} value={form.follow_up_timing ?? ""} onChange={(event) => set("follow_up_timing", event.target.value || null)}>
            <option value="">Use the guideline timing</option>
            {FOLLOW_UP_TIMINGS.map((timing) => (
              <option key={timing} value={timing}>
                {timing.charAt(0).toUpperCase() + timing.slice(1)}
              </option>
            ))}
          </select>
          <span className="mt-1 block text-xs font-normal leading-5 text-slate-500">At 180/110 mmHg or higher, “within one week” always stays.</span>
        </label>

        <TextArea
          label="Standing note to the patient (optional)"
          value={form.doctor_note ?? ""}
          onChange={(value) => set("doctor_note", value)}
          maxLength={1000}
          rows={3}
          hint="Shown on every plan they generate from now on."
        />

        {error ? <IssueList message={error.message} issues={error.issues} /> : null}

        <div className="sticky bottom-0 -mx-6 grid gap-3 border-t border-slate-200 bg-white px-6 pt-4">
          {confirmDiscard ? (
            <div role="alert" className="flex flex-wrap items-center gap-2 rounded-2xl bg-amber-50 px-4 py-3 text-sm text-amber-900">
              <span className="flex-1 font-semibold">Discard unsaved changes?</span>
              <Button type="button" variant="ghost" onClick={() => setConfirmDiscard(false)}>
                Keep editing
              </Button>
              <Button type="button" variant="secondary" onClick={onClose}>
                Discard
              </Button>
            </div>
          ) : null}
          <p className="text-xs leading-5 text-slate-500">
            Applies to plans generated from now on. Safety rules (BP ≥ 180/110, new safety answers) still override.
          </p>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={requestClose} disabled={busy}>
              Cancel
            </Button>
            <Button type="submit" disabled={busy || !dirty}>
              {busy ? <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" /> : null}
              Save instructions
            </Button>
          </div>
        </div>
      </form>
    </Dialog>
  );
}

function TopicGroup({ label, hint, selected, onToggle }: { label: string; hint: string; selected: string[]; onToggle: (key: string) => void }) {
  return (
    <fieldset className="grid gap-2">
      <legend className="text-sm font-semibold text-slate-900">{label}</legend>
      <p className="text-xs leading-5 text-slate-500">{hint}</p>
      <div className="flex flex-wrap gap-1.5">
        {TOPICS.map((topic) => (
          <ToggleChip key={topic.key} pressed={selected.includes(topic.key)} onToggle={() => onToggle(topic.key)}>
            {topic.label}
          </ToggleChip>
        ))}
      </div>
    </fieldset>
  );
}
