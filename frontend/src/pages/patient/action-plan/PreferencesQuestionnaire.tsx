import { useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Sparkles,
} from "lucide-react";
import { Button } from "../../../components/ui/Button";
import { Dialog } from "../../../components/ui/Dialog";
import { SCREENING_QUESTIONS } from "./safetyMessages";
import type { ActionPlanBarrier, ActionPlanDiet, ActionPlanPreferences, Screening, ScreeningKey } from "./types";

export const DEFAULT_PREFERENCES: ActionPlanPreferences = {
  time_per_day: "15-20",
  main_barriers: ["busy"],
  readiness: "somewhat_ready",
  diets: [],
};

type Option = { value: string; label: string };

/** Food "No preference" is stored as an empty list; this value only exists in the UI. */
const NO_DIET = "none";

const STEPS: {
  id: "time" | "barriers" | "readiness" | "food" | "safety" | "review";
  tab: string;
  title: string;
  hint: string;
  multi?: boolean;
  options?: Option[];
}[] = [
  {
    id: "time",
    tab: "Time",
    title: "Time per day?",
    hint: "Pick one.",
    options: [
      { value: "5-10", label: "5–10 minutes" },
      { value: "15-20", label: "15–20 minutes" },
      { value: "30+", label: "30 minutes or more" },
    ],
  },
  {
    id: "barriers",
    tab: "Barriers",
    title: "What gets in the way?",
    hint: "Pick all that apply.",
    multi: true,
    options: [
      { value: "busy", label: "Busy schedule" },
      { value: "low_energy", label: "Low energy" },
      { value: "cost", label: "Cost" },
      { value: "forgetful", label: "I forget" },
      { value: "motivation", label: "Staying motivated" },
    ],
  },
  {
    id: "readiness",
    tab: "Readiness",
    title: "How ready are you?",
    hint: "Pick one.",
    options: [
      { value: "start_small", label: "Start small" },
      { value: "somewhat_ready", label: "Somewhat ready" },
      { value: "very_ready", label: "Very ready" },
    ],
  },
  {
    id: "food",
    tab: "Food",
    title: "Food preferences?",
    hint: "Pick all that apply.",
    multi: true,
    options: [
      { value: NO_DIET, label: "No preference" },
      { value: "halal", label: "Halal" },
      { value: "vegetarian", label: "Vegetarian" },
    ],
  },
  {
    id: "safety",
    tab: "Safety",
    title: "Before you exercise",
    hint: "Answer each one. Any yes keeps activity light.",
  },
  {
    id: "review",
    tab: "Review",
    title: "All set?",
    hint: "Check your answers.",
  },
];

const storageKey = (userId: string) => `cardioxai.actionplan.preferences:${userId}`;

/** Accepts the current shape and the older single-choice one ({ main_barrier, diet }). */
function normalise(raw: unknown): ActionPlanPreferences {
  const value = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  const barriers = Array.isArray(value.main_barriers)
    ? value.main_barriers
    : typeof value.main_barrier === "string"
      ? [value.main_barrier]
      : DEFAULT_PREFERENCES.main_barriers;
  const diets = Array.isArray(value.diets)
    ? value.diets
    : typeof value.diet === "string" && value.diet !== "no_preference"
      ? [value.diet]
      : [];
  return {
    time_per_day: (value.time_per_day as ActionPlanPreferences["time_per_day"]) ?? DEFAULT_PREFERENCES.time_per_day,
    readiness: (value.readiness as ActionPlanPreferences["readiness"]) ?? DEFAULT_PREFERENCES.readiness,
    main_barriers: (barriers.length ? barriers : DEFAULT_PREFERENCES.main_barriers) as ActionPlanBarrier[],
    diets: diets as ActionPlanDiet[],
    takes_prescribed_medicine: typeof value.takes_prescribed_medicine === "boolean" ? value.takes_prescribed_medicine : null,
  };
}

/** Last answers for this user (this browser), so the questionnaire is quick to repeat. */
export function rememberedPreferences(userId: string, fallback?: ActionPlanPreferences | null): ActionPlanPreferences {
  try {
    const raw = window.localStorage.getItem(storageKey(userId));
    if (raw) return normalise(JSON.parse(raw));
  } catch {
    // Unreadable storage: use the plan's saved answers or the defaults.
  }
  return normalise(fallback ?? DEFAULT_PREFERENCES);
}

function remember(userId: string, preferences: ActionPlanPreferences) {
  try {
    const { screening: _screening, ...rest } = preferences;
    void _screening;
    window.localStorage.setItem(storageKey(userId), JSON.stringify(rest));
  } catch {
    // Not critical: the answers are also saved with the generated plan.
  }
}

export function PreferencesQuestionnaire({
  open,
  userId,
  initial,
  regenerating,
  onClose,
  onSubmit,
}: {
  open: boolean;
  userId: string;
  initial: ActionPlanPreferences;
  regenerating: boolean;
  onClose: () => void;
  onSubmit: (preferences: ActionPlanPreferences) => void;
}) {
  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="lg"
      title="Tailor your plan"
    >
      {open ? <Wizard userId={userId} initial={initial} regenerating={regenerating} onSubmit={onSubmit} /> : null}
    </Dialog>
  );
}

function selectedValues(step: (typeof STEPS)[number], answers: ActionPlanPreferences): string[] {
  switch (step.id) {
    case "time":
      return [answers.time_per_day];
    case "barriers":
      return answers.main_barriers;
    case "readiness":
      return [answers.readiness];
    case "food":
      return answers.diets.length ? answers.diets : [NO_DIET];
    default:
      return [];
  }
}

function Wizard({
  userId,
  initial,
  regenerating,
  onSubmit,
}: {
  userId: string;
  initial: ActionPlanPreferences;
  regenerating: boolean;
  onSubmit: (preferences: ActionPlanPreferences) => void;
}) {
  const [answers, setAnswers] = useState<ActionPlanPreferences>(initial);
  // Asked fresh every time (health can change), so not pre-filled from earlier answers.
  const [screening, setScreening] = useState<Partial<Screening>>({});
  const screeningDone = SCREENING_QUESTIONS.every((question) => screening[question.key] !== undefined);
  const [index, setIndex] = useState(0);
  const [visited, setVisited] = useState<Set<number>>(() => new Set([0]));
  const step = STEPS[index];
  const isReview = step.id === "review";
  const blocked = (step.id === "barriers" && answers.main_barriers.length === 0) || (step.id === "safety" && !screeningDone);
  // The review step can only submit once the safety questions are answered.
  const safetyIndex = STEPS.findIndex((item) => item.id === "safety");

  const goTo = (next: number) => {
    setIndex(next);
    setVisited((current) => new Set(current).add(next));
  };

  const choose = (value: string) => {
    setAnswers((current) => {
      switch (step.id) {
        case "time":
          return { ...current, time_per_day: value as ActionPlanPreferences["time_per_day"] };
        case "readiness":
          return { ...current, readiness: value as ActionPlanPreferences["readiness"] };
        case "barriers": {
          const barrier = value as ActionPlanBarrier;
          const has = current.main_barriers.includes(barrier);
          return { ...current, main_barriers: has ? current.main_barriers.filter((item) => item !== barrier) : [...current.main_barriers, barrier] };
        }
        case "food": {
          if (value === NO_DIET) return { ...current, diets: [] };
          const diet = value as ActionPlanDiet;
          const has = current.diets.includes(diet);
          return { ...current, diets: has ? current.diets.filter((item) => item !== diet) : [...current.diets, diet] };
        }
        default:
          return current;
      }
    });
  };

  const submit = () => {
    if (!screeningDone) {
      goTo(safetyIndex);
      return;
    }
    remember(userId, answers);
    onSubmit({ ...answers, screening: screening as Screening });
  };

  return (
    <div className="grid gap-6">
      <Stepper index={index} visited={visited} onSelect={goTo} />

      <div key={step.id} className="grid gap-5 motion-safe:animate-rise-in">
        <div>
          <h3 className="text-2xl font-bold tracking-tight text-slate-950">{step.title}</h3>
          <p className="mt-1.5 text-sm text-muted">{step.hint}</p>
        </div>

        {isReview ? (
          <ReviewList answers={answers} screening={screening} onEdit={goTo} />
        ) : step.id === "safety" ? (
          <>
            <ScreeningQuestions
              answers={screening}
              onAnswer={(key, value) => setScreening((current) => ({ ...current, [key]: value }))}
            />
            <MedicineQuestion
              value={answers.takes_prescribed_medicine ?? null}
              onChange={(value) => setAnswers((current) => ({ ...current, takes_prescribed_medicine: value }))}
            />
          </>
        ) : (
          <div
            role={step.multi ? "group" : "radiogroup"}
            aria-label={step.title}
            className="grid gap-3 sm:grid-cols-2"
          >
            {step.options?.map((option) => (
              <OptionCard
                key={option.value}
                option={option}
                multi={Boolean(step.multi)}
                selected={selectedValues(step, answers).includes(option.value)}
                onToggle={() => choose(option.value)}
              />
            ))}
          </div>
        )}
        {blocked ? (
          <p className="text-sm font-medium text-amber-700">{step.id === "safety" ? "Answer every question." : "Pick at least one."}</p>
        ) : null}
      </div>

      <div className="flex items-center justify-between gap-3 border-t border-slate-100 pt-5">
        <Button variant="ghost" onClick={() => goTo(index - 1)} disabled={index === 0}>
          <ArrowLeft aria-hidden="true" className="h-4 w-4" />
          Back
        </Button>
        {isReview ? (
          <Button onClick={submit}>
            <Sparkles aria-hidden="true" className="h-4 w-4" />
            {regenerating ? "Create new plan" : "Create plan"}
          </Button>
        ) : (
          <Button onClick={() => goTo(index + 1)} disabled={blocked}>
            Continue
            <ArrowRight aria-hidden="true" className="h-4 w-4" />
          </Button>
        )}
      </div>
    </div>
  );
}

function Stepper({ index, visited, onSelect }: { index: number; visited: Set<number>; onSelect: (index: number) => void }) {
  const progress = ((index + 1) / STEPS.length) * 100;
  return (
    <nav aria-label="Questionnaire steps" className="grid gap-3">
      <ol className="flex w-full items-center gap-1 sm:gap-2">
        {STEPS.map((item, position) => {
          const current = position === index;
          const done = !current && visited.has(position) && position < index;
          return (
            <li key={item.id} className={`flex items-center gap-1 sm:gap-2 ${position > 0 ? "min-w-0 flex-1" : "shrink-0"}`}>
              {position > 0 ? (
                <span aria-hidden="true" className={`h-px min-w-2 flex-1 ${position <= index ? "bg-cyan-300" : "bg-slate-200"}`} />
              ) : null}
              <button
                type="button"
                onClick={() => onSelect(position)}
                aria-current={current ? "step" : undefined}
                className="flex shrink-0 items-center gap-2 rounded-lg px-1.5 py-1 text-sm font-semibold transition hover:bg-slate-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
              >
                <span
                  className={`grid h-6 w-6 shrink-0 place-items-center rounded-md text-xs font-bold transition ${
                    done
                      ? "bg-cyan-600 text-white"
                      : current
                        ? "bg-cyan-100 text-cyan-800 ring-1 ring-cyan-300"
                        : "bg-slate-100 text-muted"
                  }`}
                >
                  {done ? <Check aria-hidden="true" className="h-3.5 w-3.5" strokeWidth={3} /> : position + 1}
                </span>
                <span className={`${current ? "inline text-cyan-800" : "hidden sm:inline"} ${done ? "text-cyan-700" : current ? "" : "text-muted"}`}>
                  {item.tab}
                  {done ? <span className="sr-only"> (done)</span> : null}
                </span>
              </button>
            </li>
          );
        })}
      </ol>
      <div
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(progress)}
        aria-label={`Step ${index + 1} of ${STEPS.length}`}
        className="h-1.5 overflow-hidden rounded-full bg-slate-100"
      >
        <div className="h-full rounded-full bg-cyan-500 motion-safe:transition-[width] motion-safe:duration-300" style={{ width: `${progress}%` }} />
      </div>
    </nav>
  );
}

function OptionCard({ option, multi, selected, onToggle }: { option: Option; multi: boolean; selected: boolean; onToggle: () => void }) {
  return (
    <button
      type="button"
      role={multi ? "checkbox" : "radio"}
      aria-checked={selected}
      onClick={onToggle}
      className={`flex min-h-14 items-center gap-3 rounded-2xl border px-4 py-3.5 text-left transition focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 motion-safe:active:scale-[0.99] ${
        selected
          ? "border-cyan-300 bg-cyan-50/70 shadow-sm shadow-cyan-900/5"
          : "border-slate-200 bg-white hover:border-cyan-200 hover:bg-slate-50"
      }`}
    >
      <span
        aria-hidden="true"
        className={`grid h-5 w-5 shrink-0 place-items-center rounded-md border transition ${
          selected ? "border-cyan-600 bg-cyan-600 text-white" : "border-slate-300 bg-white"
        }`}
      >
        {selected ? <Check className="h-3.5 w-3.5" strokeWidth={3} /> : null}
      </span>
      <span className="font-semibold text-slate-900">{option.label}</span>
    </button>
  );
}

/** Yes / No for each pre-exercise question. */
function ScreeningQuestions({
  answers,
  onAnswer,
}: {
  answers: Partial<Screening>;
  onAnswer: (key: ScreeningKey, value: boolean) => void;
}) {
  return (
    <ul className="grid gap-2">
      {SCREENING_QUESTIONS.map((question) => (
        <li key={question.key} className="flex flex-wrap items-center gap-3 rounded-2xl border border-slate-200 px-4 py-3">
          <span id={`screen-${question.key}`} className="min-w-0 flex-1 text-sm font-semibold text-slate-900">
            {question.label}
          </span>
          <span role="radiogroup" aria-labelledby={`screen-${question.key}`} className="flex gap-1.5">
            {[
              { value: false, label: "No" },
              { value: true, label: "Yes" },
            ].map((option) => {
              const selected = answers[question.key] === option.value;
              return (
                <button
                  key={option.label}
                  type="button"
                  role="radio"
                  aria-checked={selected}
                  onClick={() => onAnswer(question.key, option.value)}
                  className={`min-h-10 min-w-14 rounded-xl border px-3 text-sm font-semibold transition focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 ${
                    selected
                      ? option.value
                        ? "border-amber-500 bg-amber-500 text-white"
                        : "border-cyan-600 bg-cyan-600 text-white"
                      : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                  }`}
                >
                  {option.label}
                </button>
              );
            })}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** Optional; "yes" adds a fixed "take your medicines as prescribed" habit. Tapping the chosen answer clears it. */
function MedicineQuestion({ value, onChange }: { value: boolean | null; onChange: (value: boolean | null) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-dashed border-slate-300 px-4 py-3">
      <span id="medicine-question" className="min-w-0 flex-1 text-sm font-semibold text-slate-900">
        Do you take medicine a doctor prescribed for blood pressure, cholesterol or diabetes?{" "}
        <span className="font-normal text-muted">(optional)</span>
      </span>
      <span role="radiogroup" aria-labelledby="medicine-question" className="flex gap-1.5">
        {[
          { value: false, label: "No" },
          { value: true, label: "Yes" },
        ].map((option) => {
          const selected = value === option.value;
          return (
            <button
              key={option.label}
              type="button"
              role="radio"
              aria-checked={selected}
              onClick={() => onChange(selected ? null : option.value)}
              className={`min-h-10 min-w-14 rounded-xl border px-3 text-sm font-semibold transition focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100 ${
                selected ? "border-cyan-600 bg-cyan-600 text-white" : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              {option.label}
            </button>
          );
        })}
      </span>
    </div>
  );
}

function screeningSummary(screening: Partial<Screening>) {
  if (!SCREENING_QUESTIONS.every((question) => screening[question.key] !== undefined)) return ["Not answered yet"];
  const yes = SCREENING_QUESTIONS.filter((question) => screening[question.key]);
  return yes.length ? [`Yes to ${yes.length}`] : ["No to all"];
}

function ReviewList({
  answers,
  screening,
  onEdit,
}: {
  answers: ActionPlanPreferences;
  screening: Partial<Screening>;
  onEdit: (index: number) => void;
}) {
  return (
    <dl className="divide-y divide-slate-100 rounded-2xl border border-slate-200">
      {STEPS.slice(0, -1).map((step, position) => {
        const chosen =
          step.id === "safety"
            ? screeningSummary(screening).map((label) => ({ value: label, label }))
            : (step.options?.filter((option) => selectedValues(step, answers).includes(option.value)) ?? []);
        return (
          <div key={step.id} className="flex items-center gap-3 px-4 py-3">
            <dt className="w-24 shrink-0 text-sm font-semibold text-muted">{step.tab}</dt>
            <dd className="flex min-w-0 flex-1 flex-wrap gap-1.5">
              {chosen.map((option) => (
                <span key={option.value} className="rounded-full bg-slate-100 px-2.5 py-1 text-sm font-medium text-slate-800">
                  {option.label}
                </span>
              ))}
            </dd>
            <button
              type="button"
              onClick={() => onEdit(position)}
              className="shrink-0 rounded-lg px-2 py-1 text-sm font-semibold text-cyan-700 hover:bg-cyan-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
            >
              Edit<span className="sr-only"> {step.tab.toLowerCase()}</span>
            </button>
          </div>
        );
      })}
    </dl>
  );
}
