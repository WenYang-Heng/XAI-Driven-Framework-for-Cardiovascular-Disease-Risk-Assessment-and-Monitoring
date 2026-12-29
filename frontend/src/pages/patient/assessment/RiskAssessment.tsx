import { useId, useState } from "react";
import { Check, CheckCircle2, ChevronLeft, ChevronRight, Loader2 } from "lucide-react";
import { Button } from "../../../components/ui/Button";
import { Card, CardHeader } from "../../../components/ui/Card";
import { assessmentProblems, firstProblemStep, NUMBER_LIMITS } from "./assessmentModel";
import type { AssessmentForm, AssessmentProblems } from "./assessmentModel";

type AssessmentStep = {
  id: string;
  title: string;
  description: string;
};

type RiskAssessmentProps = {
  form: AssessmentForm;
  step: number;
  setStep: (step: number) => void;
  updateField: <Key extends keyof AssessmentForm>(key: Key, value: AssessmentForm[Key]) => void;
  prediction?: {
    risk_level: string;
    confidence_level: string;
  } | null;
  error?: string | null;
  isLoading?: boolean;
  readOnly?: boolean;
  onComplete: () => void | Promise<void>;
  onExitReadOnly?: () => void;
  Notice: React.ComponentType<{ tone: "soft" | "warning" | "danger"; children: React.ReactNode }>;
  SectionTitle: React.ComponentType<{ label: string; title: string; description: string }>;
};

const assessmentSteps: AssessmentStep[] = [
  {
    id: "basics",
    title: "About you",
    description: "Basic details help the model understand your general risk context.",
  },
  {
    id: "numbers",
    title: "Health numbers",
    description: "Enter values you know, or choose not sure instead of guessing.",
  },
  {
    id: "habits",
    title: "Daily habits",
    description: "Simple lifestyle questions help explain which risk factors may be improved.",
  },
  {
    id: "review",
    title: "Review",
    description: "Check your answers before generating your estimated risk result.",
  },
];

export function RiskAssessment({
  form,
  step,
  setStep,
  updateField,
  prediction,
  error,
  isLoading = false,
  readOnly = false,
  onComplete,
  onExitReadOnly,
  Notice,
  SectionTitle,
}: RiskAssessmentProps) {
  const currentStep = assessmentSteps[step];
  const isLastStep = step === assessmentSteps.length - 1;
  const [showProblems, setShowProblems] = useState(false);
  const problems = readOnly ? {} : assessmentProblems(form);
  const shownProblems = showProblems ? problems : {};
  const problemStep = firstProblemStep(problems);

  /** Moving forward stops at the first step with a value the score can't use. */
  const goTo = (target: number) => {
    const blocked = problemStep !== null && target > problemStep;
    setShowProblems(blocked);
    setStep(blocked ? problemStep : target);
  };

  return (
    <section className="grid gap-6">
      <SectionTitle
        label={readOnly ? "Assessment record" : "CVD risk assessment"}
        title={readOnly ? "View saved assessment" : "Build your risk profile step by step"}
        description={
          readOnly
            ? "This is a read-only copy of the answers saved for this assessment."
            : "Answer a few quick questions to estimate your 10-year heart risk."
        }
      />

      {/* Side stepper only from xl: below that the dashboard sidebar leaves too little room for both. */}
      <div className="mx-auto grid w-full max-w-2xl gap-6 xl:max-w-none xl:grid-cols-[180px_minmax(0,42rem)] xl:items-start xl:justify-center xl:gap-8">
        <aside className="px-1 xl:sticky xl:top-6">
          <div className="grid gap-0">
            {assessmentSteps.map((item, index) => {
              const selected = index === step;
              const completed = index < step;
              const isLast = index === assessmentSteps.length - 1;

              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => goTo(index)}
                  aria-current={selected ? "step" : undefined}
                  className="group grid w-full grid-cols-[32px_1fr] gap-3 text-left"
                >
                  <span className="grid justify-items-center">
                    <span
                      className={`grid h-8 w-8 place-items-center rounded-full text-xs font-bold shadow-sm transition ${
                        completed
                          ? "bg-emerald-500 text-white"
                          : selected
                            ? "bg-cyan-600 text-white"
                            : "bg-slate-200 text-slate-500"
                      }`}
                    >
                      {completed ? <Check className="h-3.5 w-3.5" /> : index + 1}
                    </span>
                    {!isLast ? (
                      <span
                        className={`h-10 w-px ${
                          completed ? "bg-emerald-300" : "border-l border-dashed border-slate-300"
                        }`}
                      />
                    ) : null}
                  </span>
                  <span
                    className={`pt-1.5 text-sm font-semibold transition ${
                      completed
                        ? "text-emerald-700"
                        : selected
                          ? "text-cyan-700"
                          : "text-slate-500 group-hover:text-slate-700"
                    }`}
                  >
                    {item.title}
                  </span>
                </button>
              );
            })}
          </div>
        </aside>

        <Card className="min-w-0 p-6">
          <CardHeader title={currentStep.title} subtitle={currentStep.description} />
          <div className="mt-6">
            {step === 0 ? <BasicsStep form={form} updateField={updateField} readOnly={readOnly} problems={shownProblems} /> : null}
            {step === 1 ? <NumbersStep form={form} updateField={updateField} readOnly={readOnly} problems={shownProblems} /> : null}
            {step === 2 ? <HabitsStep form={form} updateField={updateField} readOnly={readOnly} /> : null}
            {step === 3 ? (
              <div className="grid gap-4">
                <AssessmentReview form={form} onEdit={readOnly ? undefined : setStep} />
                {error ? <Notice tone="danger">{error}</Notice> : null}
              </div>
            ) : null}
          </div>

          <div className="mt-6 flex flex-col-reverse gap-3 border-t border-slate-100 pt-5 sm:flex-row sm:items-center sm:justify-between">
            <Button
              type="button"
              variant="secondary"
              disabled={step === 0}
              onClick={() => goTo(Math.max(0, step - 1))}
            >
              <ChevronLeft className="h-4 w-4" />
              <span className="text-sm font-semibold">Back</span>
            </Button>
            {isLastStep ? (
              readOnly ? (
                <Button type="button" onClick={onExitReadOnly}>
                  <span className="text-sm font-semibold">Back to records</span>
                  <ChevronRight className="h-4 w-4" />
                </Button>
              ) : (
                <Button type="button" disabled={isLoading} onClick={onComplete}>
                  <span className="text-sm font-semibold">{isLoading ? "Assessing..." : "Assess"}</span>
                  {isLoading ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <ChevronRight className="h-4 w-4" />
                  )}
                </Button>
              )
            ) : (
              <Button type="button" onClick={() => goTo(Math.min(assessmentSteps.length - 1, step + 1))}>
                <span className="text-sm font-semibold">Continue</span>
                <ChevronRight className="h-4 w-4" />
              </Button>
            )}
          </div>
        </Card>
      </div>
    </section>
  );
}

function BasicsStep({
  form,
  updateField,
  readOnly = false,
  problems,
}: {
  form: AssessmentForm;
  updateField: RiskAssessmentProps["updateField"];
  readOnly?: boolean;
  problems: AssessmentProblems;
}) {
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <ChoiceGroup
        label="Sex"
        value={form.sex}
        columns="pair"
        options={[
          ["female", "Female"],
          ["male", "Male"],
        ]}
        readOnly={readOnly}
        onChange={(value) => updateField("sex", value as AssessmentForm["sex"])}
      />
      <NumberField label="Age" value={form.age} limits={NUMBER_LIMITS.age} problem={problems.age} unit="years" helper="Use your current age." readOnly={readOnly} onChange={(value) => updateField("age", value)} />
      <NumberField label="Height" value={form.heightCm} limits={NUMBER_LIMITS.heightCm} problem={problems.heightCm} unit="cm" helper="Used with weight to estimate BMI for the model." readOnly={readOnly} onChange={(value) => updateField("heightCm", value)} />
      <NumberField label="Weight" value={form.weightKg} limits={NUMBER_LIMITS.weightKg} problem={problems.weightKg} unit="kg" helper="Use your current weight if you know it." readOnly={readOnly} onChange={(value) => updateField("weightKg", value)} />
    </div>
  );
}

function NumbersStep({ form, updateField, readOnly = false, problems }: { form: AssessmentForm; updateField: RiskAssessmentProps["updateField"]; readOnly?: boolean; problems: AssessmentProblems }) {
  return (
    <div className="grid gap-5">
      <fieldset>
        <legend className="text-sm font-semibold text-slate-700">What is your blood pressure?</legend>
        <div className="mt-3 grid gap-4 sm:grid-cols-2">
          <NumberField label="Systolic blood pressure" value={form.systolicBp} limits={NUMBER_LIMITS.systolicBp} problem={problems.systolicBp} unit="mmHg" helper="This is the upper number, for example 132 in 132/84." readOnly={readOnly} onChange={(value) => {
            updateField("bpInputType", "exact");
            updateField("systolicBp", value);
          }} />
          <NumberField label="Diastolic blood pressure" value={form.diastolicBp} limits={NUMBER_LIMITS.diastolicBp} problem={problems.diastolicBp} unit="mmHg" helper="This is the lower number, for example 84 in 132/84." readOnly={readOnly} onChange={(value) => {
            updateField("bpInputType", "exact");
            updateField("diastolicBp", value);
          }} />
        </div>
      </fieldset>
      <ChoiceGroup
        label="Has a doctor ever told you that you have high blood pressure?"
        value={form.diagnosedHypertension}
        options={[
          ["no", "No"],
          ["yes", "Yes"],
          ["unsure", "Not sure"],
        ]}
        readOnly={readOnly}
        onChange={(value) => updateField("diagnosedHypertension", value as AssessmentForm["diagnosedHypertension"])}
      />
      <ChoiceGroup
        label="What is your cholesterol level?"
        helper="Total cholesterol. Use the category on your health report if you have one."
        value={form.cholesterolInputType === "unknown" ? "unknown" : form.cholesterolCategory}
        columns="two"
        options={[
          ["normal", "Normal", "< 5.2 mmol/L"],
          ["above_normal", "Above normal", "5.2–6.1 mmol/L"],
          ["well_above_normal", "Well above normal", "≥ 6.2 mmol/L"],
          ["unknown", "Not sure", "Left out of the estimate"],
        ]}
        readOnly={readOnly}
        onChange={(value) => {
          if (value === "unknown") return updateField("cholesterolInputType", "unknown");
          updateField("cholesterolInputType", "category");
          updateField("cholesterolCategory", value as AssessmentForm["cholesterolCategory"]);
        }}
      />
      <ChoiceGroup
        label="What is your blood glucose level?"
        helper="Fasting blood glucose. These ranges are general guides."
        value={form.glucoseInputType === "unknown" ? "unknown" : form.glucoseCategory}
        columns="two"
        options={[
          ["normal", "Normal", "< 5.6 mmol/L"],
          ["above_normal", "Above normal", "5.6–6.9 mmol/L"],
          ["well_above_normal", "Well above normal", "≥ 7.0 mmol/L"],
          ["unknown", "Not sure", "Left out of the estimate"],
        ]}
        readOnly={readOnly}
        onChange={(value) => {
          if (value === "unknown") return updateField("glucoseInputType", "unknown");
          updateField("glucoseInputType", "category");
          updateField("glucoseCategory", value as AssessmentForm["glucoseCategory"]);
        }}
      />
    </div>
  );
}

function HabitsStep({ form, updateField, readOnly = false }: { form: AssessmentForm; updateField: RiskAssessmentProps["updateField"]; readOnly?: boolean }) {
  return (
    <div className="grid gap-5">
      <ChoiceGroup label="Do you currently smoke?" value={form.smoking} options={[["no", "No"], ["yes", "Yes"]]} readOnly={readOnly} onChange={(value) => updateField("smoking", value as AssessmentForm["smoking"])} />
      {form.smoking === "yes" ? (
        <ChoiceGroup
          label="About how many cigarettes a day?"
          value={form.cigarettesPerDay}
          columns="two"
          options={[["under_10", "Fewer than 10"], ["10_or_more", "10 or more"]]}
          readOnly={readOnly}
          onChange={(value) => updateField("cigarettesPerDay", value as AssessmentForm["cigarettesPerDay"])}
        />
      ) : null}
      <ChoiceGroup label="Do you do regular physical activity?" value={form.activity} options={[["no", "No"], ["yes", "Yes"]]} helper="Choose yes if you do at least some regular walking, exercise, sport, or active daily movement." readOnly={readOnly} onChange={(value) => updateField("activity", value as AssessmentForm["activity"])} />
      <ChoiceGroup label="Do you consume alcohol?" value={form.alcoholIntake} options={[["no", "No"], ["yes", "Yes"]]} helper="Choose yes if you regularly drink alcohol." readOnly={readOnly} onChange={(value) => updateField("alcoholIntake", value as AssessmentForm["alcoholIntake"])} />
    </div>
  );
}

/** Label above a plain input with the unit inside it on the right. */
function NumberField({ label, value, limits, problem, unit, helper, readOnly = false, onChange }: { label: string; value: number; limits: { min: number; max: number }; problem?: string; unit: string; helper: string; readOnly?: boolean; onChange: (value: number) => void }) {
  const id = useId();
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="text-sm font-semibold text-slate-700">
        {label}
        <span className="sr-only"> ({unit})</span>
      </label>
      {/* Text size sits on the wrapper: the global `input { font: inherit }` rule beats Tailwind classes on the input. */}
      <div className="relative mt-1.5 text-sm font-medium">
        <input
          id={id}
          aria-describedby={`${id}-help`}
          aria-invalid={problem ? true : undefined}
          className="h-11 w-full rounded-xl border border-slate-200 bg-white aria-invalid:border-red-400 pl-3.5 pr-14 tabular-nums text-slate-900 outline-none transition [appearance:textfield] focus:border-cyan-400 focus:ring-4 focus:ring-cyan-100 disabled:cursor-not-allowed disabled:bg-slate-100 disabled:text-slate-500 [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none"
          type="number"
          inputMode="decimal"
          min={limits.min}
          max={limits.max}
          value={Number.isNaN(value) ? "" : value}
          disabled={readOnly}
          onChange={(event) => onChange(event.target.value === "" ? Number.NaN : Number(event.target.value))}
        />
        <span aria-hidden="true" className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-xs text-slate-500">
          {unit}
        </span>
      </div>
      <p id={`${id}-help`} role={problem ? "alert" : undefined} className={`mt-1.5 text-xs leading-5 ${problem ? "font-semibold text-red-700" : "text-slate-500"}`}>
        {problem ?? helper}
      </p>
    </div>
  );
}

/** "pair": two columns at every width; "two": two columns from sm; "three": three columns once the group is 36rem wide. */
const CHOICE_COLUMNS = { pair: "grid-cols-2", two: "sm:grid-cols-2", three: "@xl:grid-cols-3" } as const;

/** Options are [value, label] or [value, label, range hint]. */
function ChoiceGroup({ label, value, options, helper, columns = "three", readOnly = false, onChange }: { label: string; value: string; options: string[][]; helper?: string; columns?: keyof typeof CHOICE_COLUMNS; readOnly?: boolean; onChange: (value: string) => void }) {
  return (
    <fieldset className="@container min-w-0">
      <legend className="text-sm font-semibold text-slate-700">{label}</legend>
      {helper ? <p className="mt-1 text-sm text-slate-500">{helper}</p> : null}
      <div className={`mt-2.5 grid gap-2.5 ${CHOICE_COLUMNS[columns]}`}>
        {options.map(([optionValue, optionLabel, optionHint]) => {
          const selected = value === optionValue;
          return (
            <button
              key={optionValue}
              type="button"
              aria-pressed={selected}
              disabled={readOnly}
              onClick={() => onChange(optionValue)}
              className={`min-h-11 rounded-xl border px-3.5 py-2.5 text-left transition disabled:cursor-not-allowed ${selected ? "border-cyan-300 bg-cyan-50 text-cyan-900 ring-2 ring-cyan-100" : "border-slate-200 bg-white text-slate-600 hover:border-cyan-200 hover:bg-cyan-50 disabled:hover:border-slate-200 disabled:hover:bg-white"}`}
            >
              <span className="flex items-center justify-between gap-2">
                <span className="min-w-0">
                  <span className="block whitespace-nowrap text-sm font-semibold">{optionLabel}</span>
                  {optionHint ? <span className="mt-0.5 block text-[11px] font-medium tabular-nums text-slate-500">{optionHint}</span> : null}
                </span>
                {selected ? <CheckCircle2 aria-hidden="true" className="h-4 w-4 shrink-0 text-cyan-700" /> : null}
              </span>
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}

const NOT_ENTERED = "Not entered";

function entered(value: number, unit: string) {
  return Number.isNaN(value) ? NOT_ENTERED : `${value} ${unit}`;
}

/** Answers grouped like the form steps, each with an Edit link back to its step (hidden when read-only). */
function AssessmentReview({ form, onEdit }: { form: AssessmentForm; onEdit?: (step: number) => void }) {
  const sections: { title: string; step: number; rows: [string, string][] }[] = [
    {
      title: "About you",
      step: 0,
      rows: [
        ["Sex", form.sex === "female" ? "Female" : "Male"],
        ["Age", entered(form.age, "years")],
        ["Height", entered(form.heightCm, "cm")],
        ["Weight", entered(form.weightKg, "kg")],
      ],
    },
    {
      title: "Health numbers",
      step: 1,
      rows: [
        ["Blood pressure", Number.isNaN(form.systolicBp) ? NOT_ENTERED : `${form.systolicBp}/${Number.isNaN(form.diastolicBp) ? "?" : form.diastolicBp} mmHg`],
        ["Diagnosed high blood pressure", { yes: "Yes", no: "No", unsure: "Not sure" }[form.diagnosedHypertension]],
        ["Total cholesterol", form.cholesterolInputType === "unknown" ? "Not sure" : labelize(form.cholesterolCategory)],
        ["Blood glucose", form.glucoseInputType === "unknown" ? "Not sure" : labelize(form.glucoseCategory)],
      ],
    },
    {
      title: "Daily habits",
      step: 2,
      rows: [
        ["Smoking", form.smoking === "yes" ? `Yes, ${form.cigarettesPerDay === "10_or_more" ? "10 or more" : "fewer than 10"} a day` : "No"],
        ["Alcohol intake", labelize(form.alcoholIntake)],
        ["Physical activity", labelize(form.activity)],
      ],
    },
  ];

  return (
    <div className="grid gap-3">
      {sections.map((section) => (
        <section key={section.title} aria-label={section.title} className="overflow-hidden rounded-xl border border-slate-200/80">
          <div className="flex items-center justify-between bg-slate-50/70 px-4 py-2.5">
            <h4 className="text-sm font-semibold text-slate-900">{section.title}</h4>
            {onEdit ? (
              <button
                type="button"
                onClick={() => onEdit(section.step)}
                className="-my-1 rounded-lg px-2 py-1 text-cyan-700 transition hover:bg-cyan-50 hover:text-cyan-800 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
              >
                <span className="text-xs font-medium">
                  Edit<span className="sr-only"> {section.title.toLowerCase()}</span>
                </span>
              </button>
            ) : null}
          </div>
          <dl className="divide-y divide-slate-100 bg-white">
            {section.rows.map(([label, value]) => (
              <div key={label} className="flex items-baseline justify-between gap-4 px-4 py-2.5">
                <dt className="text-xs text-slate-500">{label}</dt>
                <dd className="text-right text-sm font-medium tabular-nums text-slate-900">{value}</dd>
              </div>
            ))}
          </dl>
        </section>
      ))}
    </div>
  );
}

function labelize(value: string) {
  return value
    .split("_")
    .join(" ")
    .split("-")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}
