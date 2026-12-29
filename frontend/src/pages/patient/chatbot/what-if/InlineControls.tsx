import type { ReactNode } from "react";
import { Minus, Plus } from "lucide-react";
import { cholesterolText, LAB_UNIT } from "../../../../lib/labUnits";
import type { FactorProps } from "./FactorControls";
import { factorValues, glucoseText, steps, type Factor, type SteppedControl } from "./factorValues";
import { CHOLESTEROL_LABELS, CHOLESTEROL_STEP, DIASTOLIC_STEP, GLUCOSE_LABELS, GLUCOSE_STEP, SYSTOLIC_STEP, WEIGHT_GROUP_LABELS, WEIGHT_STEP_KG, savedValues } from "./fineTune";

/**
 * One line per factor on a result card, only for the factors of that result. Same steps and limits as the full controls
 * (`factorValues.ts`); goals, milestones and notes stay in the full editor.
 */
export function InlineControls({ factors, baseline, levers, setLever }: FactorProps & { factors: readonly Factor[] }) {
  const saved = savedValues(baseline);
  const values = factorValues(baseline, levers);
  const step = steps(baseline, levers, setLever);

  const stepper = (control: SteppedControl, name: string, by: string, value: string) => {
    const { canDecrease, canIncrease, onStep } = step(control);
    const button = "grid h-11 w-11 shrink-0 place-items-center rounded-full border border-slate-200 bg-white text-slate-700 hover:bg-slate-50 disabled:opacity-40";
    return (
      <div className="flex items-center justify-between gap-1" data-stepper={name}>
        <button type="button" aria-label={`Lower ${name} by ${by}`} disabled={!canDecrease} onClick={() => onStep(-1)} className={button}>
          <Minus aria-hidden="true" className="h-3.5 w-3.5" />
        </button>
        <span className="min-w-0 text-center text-sm font-semibold tabular-nums text-slate-900">{value}</span>
        <button type="button" aria-label={`Raise ${name} by ${by}`} disabled={!canIncrease} onClick={() => onStep(1)} className={button}>
          <Plus aria-hidden="true" className="h-3.5 w-3.5" />
        </button>
      </div>
    );
  };
  /** `chosen` is null for an answer that was not given; choosing "Not entered" takes the change back. */
  const choice = (name: string, labels: Record<string, string>, chosen: string | null, known: boolean, set: (value: string | null) => void) => (
    <select
      aria-label={name}
      value={chosen !== null && chosen in labels ? chosen : ""}
      onChange={(event) => set(event.target.value || null)}
      className="h-11 w-full rounded-full border border-slate-200 bg-white px-3 text-sm font-semibold text-slate-900 focus:outline-none focus-visible:ring-4 focus-visible:ring-cyan-100"
    >
      {known ? null : <option value="">Not entered</option>}
      {Object.entries(labels).map(([value, label]) => (
        <option key={value} value={value}>{label}</option>
      ))}
    </select>
  );
  const isKnown = (category: string | null, labels: Record<string, string>) => category !== null && category in labels;

  const controls: Record<Factor, () => ReactNode> = {
    smoking: () =>
      saved.smoker ? (
        <Line name="Smoking">
          <div role="group" aria-label="Smoking" className="grid grid-cols-2 rounded-full bg-slate-100">
            {(["keep", "quit"] as const).map((option) => {
              const chosen = (option === "quit") === Boolean(levers.smoking);
              return (
                <button
                  key={option}
                  type="button"
                  aria-pressed={chosen}
                  onClick={() => !chosen && setLever("smoking", option === "quit" ? { action: "quit" } : null)}
                  className={`min-h-11 rounded-full px-2 transition-colors ${chosen ? "bg-white text-slate-900 shadow-sm ring-1 ring-slate-200" : "text-slate-600 hover:text-slate-900"}`}
                >
                  <span className="text-xs font-semibold">{option === "quit" ? "Quit" : "Keep"}</span>
                </button>
              );
            })}
          </div>
        </Line>
      ) : null,
    weight: () => (
      <Line name="Weight">
        {saved.height && values.kg !== null
          ? stepper("weight", "weight", `${WEIGHT_STEP_KG} kg`, `${values.kg} kg`)
          : saved.height
            ? choice("Weight", { healthy: "Healthy weight" }, levers.weight ? "healthy" : null, false, (value) => setLever("weight", value ? { category: value } : null))
            : choice("Weight group", WEIGHT_GROUP_LABELS, values.weightGroup, isKnown(saved.weightCategory, WEIGHT_GROUP_LABELS), (value) => setLever("weight", value ? { category: value } : null))}
      </Line>
    ),
    blood_pressure: () => (
      <>
        <Line name="Blood pressure, top">
          {values.systolic !== null ? stepper("systolic", "the top number", `${SYSTOLIC_STEP}`, `${values.systolic}`) : <Missing>Exact reading not entered</Missing>}
        </Line>
        {values.systolic !== null ? (
          <Line name="Blood pressure, bottom">
            {values.diastolic !== null ? stepper("diastolic", "the bottom number", `${DIASTOLIC_STEP}`, `${values.diastolic}`) : <Missing>Bottom number not entered</Missing>}
          </Line>
        ) : null}
      </>
    ),
    cholesterol: () => (
      <Line name="Cholesterol">
        {values.mgdl !== null
          ? stepper("cholesterol", "cholesterol", `${CHOLESTEROL_STEP} ${LAB_UNIT}`, cholesterolText(values.mgdl))
          : choice("Cholesterol", CHOLESTEROL_LABELS, values.cholesterolCategory, saved.cholesterol !== null || isKnown(saved.cholesterolCategory, CHOLESTEROL_LABELS), (value) => setLever("cholesterol", value ? { category: value } : null))}
      </Line>
    ),
    glucose: () =>
      saved.diabetic ? null : (
        <Line name="Blood sugar">
          {values.glucoseMgdl !== null
            ? stepper("glucose", "blood sugar", `${GLUCOSE_STEP} ${LAB_UNIT}`, glucoseText(values.glucoseMgdl))
            : choice("Blood sugar", GLUCOSE_LABELS, values.glucose, isKnown(saved.glucoseCategory, GLUCOSE_LABELS), (value) => setLever("glucose", value ? { category: value } : null))}
        </Line>
      ),
  };

  return factors.map((factor) => <Factored key={factor}>{controls[factor]()}</Factored>);
}

const Factored = ({ children }: { children: ReactNode }) => children;

function Line({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="grid min-h-11 grid-cols-[minmax(0,1fr)_11.5rem] items-center gap-2">
      <span className="text-xs font-semibold text-slate-700">{name}</span>
      {children}
    </div>
  );
}

const Missing = ({ children }: { children: ReactNode }) => <span className="text-right text-xs text-slate-500">{children}</span>;
