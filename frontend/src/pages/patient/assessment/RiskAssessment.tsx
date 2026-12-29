import { useId, useState } from "react";
import { Check, CheckCircle2, ChevronLeft, ChevronRight, Loader2 } from "lucide-react";
import { Button } from "../../../components/ui/Button";
import { LAB_UNIT } from "../../../lib/labUnits";
import { Card, CardHeader } from "../../../components/ui/Card";
import { assessmentProblems, firstProblemStep, NUMBER_LIMITS } from "./assessmentModel";
import type { AssessmentForm, AssessmentProblems } from "./assessmentModel";
import { CHECK_IN_LIMITS, checkInProblems, firstCheckInStep, type CheckInProblems, type Questions } from "./checkIn";

type AssessmentStep = {
  id: string;
  title: string;
  description: string;
};

type RiskAssessmentProps = {
  /** Which model's questions to show. */
  questions?: Questions;
  /** The answers were restored from the last check-in. */
  filledIn?: boolean;
  form: AssessmentForm;
  step: number;
  setStep: (step: number) => void;
  updateField: <Key extends keyof AssessmentForm>(key: Key, value: AssessmentForm[Key]) => void;
  prediction?: {
    risk_level: string | null;
    confidence_level: string | null;
  } | null;
  error?: string | null;
  isLoading?: boolean;
  readOnly?: boolean;
  onComplete: () => void | Promise<void>;
  onExitReadOnly?: () => void;
  Notice: React.ComponentType<{ tone: "soft" | "warning" | "danger"; children: React.ReactNode }>;
  SectionTitle: React.ComponentType<{ label: string; title: string; description: string }>;
};

const scoreCardSteps: AssessmentStep[] = [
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

const checkInSteps: AssessmentStep[] = [
  { id: "basics", title: "About you", description: "Your age and sex are part of the estimate." },
  { id: "numbers", title: "Health numbers", description: "Enter exact values from your latest readings and blood test." },
  { id: "habits", title: "History and habits", description: "Conditions, medicine and habits that matter for your heart." },
  { id: "review", title: "Review", description: "Check your answers before generating your estimated risk result." },
];

export function RiskAssessment({
  questions = "fasterrisk_score_card",
  filledIn = false,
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
  const tehran = questions === "tehran_network";
  const assessmentSteps = tehran ? checkInSteps : scoreCardSteps;
  const currentStep = assessmentSteps[step];
  const isLastStep = step === assessmentSteps.length - 1;
  const [showProblems, setShowProblems] = useState(false);
  const problems = readOnly || tehran ? {} : assessmentProblems(form);
  const checkIn = readOnly || !tehran ? {} : checkInProblems(form);
  const shownProblems = showProblems ? problems : {};
  const shownCheckIn = showProblems ? checkIn : {};
  const problemStep = tehran ? firstCheckInStep(checkIn) : firstProblemStep(problems);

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
          {filledIn && !readOnly ? (
            <p className="mt-4 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm leading-6 text-amber-950">
              We've filled in your previous answers. Please check that they are still correct and update any readings that have changed.
            </p>
          ) : null}
          <div className="mt-6">
            {tehran && step === 0 ? <CheckInBasics form={form} updateField={updateField} readOnly={readOnly} problems={shownCheckIn} /> : null}
            {tehran && step === 1 ? <CheckInNumbers form={form} updateField={updateField} readOnly={readOnly} problems={shownCheckIn} /> : null}
            {tehran && step === 2 ? <CheckInHistoryAndHabits form={form} updateField={updateField} readOnly={readOnly} problems={shownCheckIn} /> : null}
            {!tehran && step === 0 ? <BasicsStep form={form} updateField={updateField} readOnly={readOnly} problems={shownProblems} /> : null}
            {!tehran && step === 1 ? <NumbersStep form={form} updateField={updateField} readOnly={readOnly} problems={shownProblems} /> : null}
            {!tehran && step === 2 ? <HabitsStep form={form} updateField={updateField} readOnly={readOnly} /> : null}
            {step === 3 ? (
              <div className="grid gap-4">
                <AssessmentReview form={form} tehran={tehran} onEdit={readOnly ? undefined : setStep} />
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

type CheckInStepProps = { form: AssessmentForm; updateField: RiskAssessmentProps["updateField"]; readOnly?: boolean; problems: CheckInProblems };

/** The questions for the Tehran model: the same answers a clinician gives, in everyday words (checkIn.ts). */
function CheckInBasics({ form, updateField, readOnly = false, problems }: CheckInStepProps) {
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <ChoiceGroup label="Sex" value={form.sex} columns="pair" problem={problems.sex} options={[["female", "Female"], ["male", "Male"]]} readOnly={readOnly} onChange={(value) => updateField("sex", value as AssessmentForm["sex"])} />
      <NumberField label="Age" value={form.age} limits={CHECK_IN_LIMITS.age} problem={problems.age} unit={CHECK_IN_LIMITS.age.unit} helper="Use your current age." readOnly={readOnly} onChange={(value) => updateField("age", value)} />
      <NumberField label="Height" value={form.heightCm} limits={CHECK_IN_LIMITS.heightCm} problem={problems.heightCm} unit={CHECK_IN_LIMITS.heightCm.unit} helper="Used with your weight in your action plan." readOnly={readOnly} onChange={(value) => updateField("heightCm", value)} />
      <NumberField label="Weight" value={form.weightKg} limits={CHECK_IN_LIMITS.weightKg} problem={problems.weightKg} unit={CHECK_IN_LIMITS.weightKg.unit} helper="Not part of the percentage, but your action plan uses it." readOnly={readOnly} onChange={(value) => updateField("weightKg", value)} />
    </div>
  );
}

function CheckInNumbers({ form, updateField, readOnly = false, problems }: CheckInStepProps) {
  return (
    <div className="grid gap-5">
      <fieldset>
        <legend className="text-sm font-semibold text-slate-700">Your latest blood pressure</legend>
        <div className="mt-3 grid gap-4 sm:grid-cols-2">
          <NumberField label="Systolic blood pressure" value={form.systolicBp} limits={CHECK_IN_LIMITS.systolicBp} problem={problems.systolicBp} unit={CHECK_IN_LIMITS.systolicBp.unit} helper="This is the upper number, for example 132 in 132/84." readOnly={readOnly} onChange={(value) => updateField("systolicBp", value)} />
          <NumberField label="Diastolic blood pressure" value={form.diastolicBp} limits={CHECK_IN_LIMITS.diastolicBp} problem={problems.diastolicBp} unit={CHECK_IN_LIMITS.diastolicBp.unit} helper="This is the lower number, for example 84 in 132/84." readOnly={readOnly} onChange={(value) => updateField("diastolicBp", value)} />
        </div>
      </fieldset>
      <fieldset>
        <legend className="text-sm font-semibold text-slate-700">From your blood test report</legend>
        <p className="mt-1 text-sm leading-6 text-slate-500">
          Copy the exact values, in mmol/L. Without a recent report, ask your clinic for a fasting lipid profile and blood glucose test and come back later. Please don't guess.
        </p>
        <div className="mt-3 grid gap-4 sm:grid-cols-2">
          <NumberField label="Total cholesterol" value={form.totalCholesterolMmol} limits={CHECK_IN_LIMITS.totalCholesterolMmol} problem={problems.totalCholesterolMmol} unit={CHECK_IN_LIMITS.totalCholesterolMmol.unit} helper="May be called TC or CHOL. Not LDL." readOnly={readOnly} onChange={(value) => updateField("totalCholesterolMmol", value)} />
          <NumberField label="HDL cholesterol" value={form.hdlMmol} limits={CHECK_IN_LIMITS.hdlMmol} problem={problems.hdlMmol} unit={CHECK_IN_LIMITS.hdlMmol.unit} helper="The &quot;good&quot; cholesterol, usually the smaller number." readOnly={readOnly} onChange={(value) => updateField("hdlMmol", value)} />
          <NumberField label="Fasting blood glucose" value={form.glucoseMmol} limits={CHECK_IN_LIMITS.glucoseMmol} problem={problems.glucoseMmol} unit={CHECK_IN_LIMITS.glucoseMmol.unit} helper="Taken before eating. Not HbA1c or a random test." readOnly={readOnly} onChange={(value) => updateField("glucoseMmol", value)} />
        </div>
      </fieldset>
    </div>
  );
}

function CheckInHistoryAndHabits({ form, updateField, readOnly = false, problems }: CheckInStepProps) {
  return (
    <div className="grid gap-5">
      <ChoiceGroup label="Do you take blood pressure medicine?" columns="pair" value={form.bpMedication} problem={problems.bpMedication} options={[["no", "No"], ["yes", "Yes"]]} readOnly={readOnly} onChange={(value) => updateField("bpMedication", value as AssessmentForm["bpMedication"])} />
      <ChoiceGroup label="Has a doctor ever told you that you have diabetes?" columns="pair" value={form.diabetes} problem={problems.diabetes} options={[["no", "No"], ["yes", "Yes"]]} readOnly={readOnly} onChange={(value) => updateField("diabetes", value as AssessmentForm["diabetes"])} />
      <ChoiceGroup label="Have you ever had heart disease?" helper="For example a heart attack, angina, a stent or bypass surgery." columns="pair" value={form.heartDisease} problem={problems.heartDisease} options={[["no", "No"], ["yes", "Yes"]]} readOnly={readOnly} onChange={(value) => updateField("heartDisease", value as AssessmentForm["heartDisease"])} />
      <ChoiceGroup label="Have you ever had a stroke?" columns="pair" value={form.stroke} problem={problems.stroke} options={[["no", "No"], ["yes", "Yes"]]} readOnly={readOnly} onChange={(value) => updateField("stroke", value as AssessmentForm["stroke"])} />
      <ChoiceGroup label="Do you currently smoke?" columns="pair" value={form.smoking} problem={problems.smoking} options={[["no", "No"], ["yes", "Yes"]]} readOnly={readOnly} onChange={(value) => updateField("smoking", value as AssessmentForm["smoking"])} />
      <ChoiceGroup label="Do you do regular physical activity?" helper="Choose yes if you do at least some regular walking, exercise, sport, or active daily movement." columns="pair" value={form.activity} problem={problems.activity} options={[["no", "No"], ["yes", "Yes"]]} readOnly={readOnly} onChange={(value) => updateField("activity", value as AssessmentForm["activity"])} />
      <ChoiceGroup label="Do you consume alcohol?" helper="Choose yes if you regularly drink alcohol." columns="pair" value={form.alcoholIntake} problem={problems.alcoholIntake} options={[["no", "No"], ["yes", "Yes"]]} readOnly={readOnly} onChange={(value) => updateField("alcoholIntake", value as AssessmentForm["alcoholIntake"])} />
    </div>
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
function ChoiceGroup({ label, value, options, helper, columns = "three", readOnly = false, problem, onChange }: { label: string; value: string; options: string[][]; helper?: string; columns?: keyof typeof CHOICE_COLUMNS; readOnly?: boolean; problem?: string; onChange: (value: string) => void }) {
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
      {problem ? <p role="alert" className="mt-1.5 text-xs font-semibold leading-5 text-red-700">{problem}</p> : null}
    </fieldset>
  );
}

const NOT_ENTERED = "Not entered";

function entered(value: number, unit: string) {
  return Number.isNaN(value) ? NOT_ENTERED : `${value} ${unit}`;
}

/** Answers grouped like the form steps, each with an Edit link back to its step (hidden when read-only). */
function AssessmentReview({ form, tehran, onEdit }: { form: AssessmentForm; tehran: boolean; onEdit?: (step: number) => void }) {
  const reading = (value: number) => (Number.isNaN(value) ? NOT_ENTERED : `${value.toFixed(1)} ${LAB_UNIT}`);
  const answer = (value: string) => (value ? labelize(value) : NOT_ENTERED);
  const bloodPressure = Number.isNaN(form.systolicBp) ? NOT_ENTERED : `${form.systolicBp}/${Number.isNaN(form.diastolicBp) ? "?" : form.diastolicBp} mmHg`;
  const checkInSections: { title: string; step: number; rows: [string, string][] }[] = [
    { title: "About you", step: 0, rows: [["Sex", answer(form.sex)], ["Age", entered(form.age, "years")], ["Height", entered(form.heightCm, "cm")], ["Weight", entered(form.weightKg, "kg")]] },
    {
      title: "Health numbers",
      step: 1,
      rows: [["Blood pressure", bloodPressure], ["Total cholesterol", reading(form.totalCholesterolMmol)], ["HDL cholesterol", reading(form.hdlMmol)], ["Fasting blood glucose", reading(form.glucoseMmol)]],
    },
    {
      title: "History and habits",
      step: 2,
      rows: [
        ["Blood pressure medicine", answer(form.bpMedication)], ["Diabetes", answer(form.diabetes)], ["Earlier heart disease", answer(form.heartDisease)], ["Earlier stroke", answer(form.stroke)],
        ["Smoking", answer(form.smoking)], ["Physical activity", answer(form.activity)], ["Alcohol intake", answer(form.alcoholIntake)],
      ],
    },
  ];
  const sections: { title: string; step: number; rows: [string, string][] }[] = tehran ? checkInSections : [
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
