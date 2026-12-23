import type { ReactNode } from "react";
import { Lock, Minus, Plus } from "lucide-react";
import { BMI_GOAL, CARD_CUT_OFFS, bpTargetFor } from "../../action-plan/targets";
import type { WhatIfLevers } from "../chatbotApi";
import { bpPreset, factorValues, stepFactor, type Factor, type SteppedControl } from "./factorValues";
import { CATEGORY_LABELS, CHOLESTEROL_STEP, DIASTOLIC_STEP, SYSTOLIC_STEP, WEIGHT_GROUP_LABELS, WEIGHT_STEP_KG, savedValues, type Intake } from "./fineTune";

type FactorProps = {
  /** The check-in the scenario starts from. */
  baseline: Intake;
  levers: WhatIfLevers;
  /** Null takes the change back. */
  setLever: (factor: string, spec: Record<string, unknown> | null) => void;
};

/**
 * Controls for the changeable factors of the score, the same in every view; the view decides which ones to show. A tap only
 * changes the scenario's inputs (limits and steps: `factorValues.ts`); every number comes back from /simulate.
 */
export function FactorControls({ factors, ...props }: FactorProps & { factors: readonly Factor[] }) {
  return factors.map((factor) => {
    const Control = CONTROLS[factor];
    return <Control key={factor} {...props} />;
  });
}

function SmokingControl({ baseline, levers, setLever }: FactorProps) {
  const saved = savedValues(baseline);
  if (saved.smoker) {
    return (
      <Row title="Smoking" note={saved.lightSmoker ? "This score only counts 10 or more a day, so quitting may not change the number. It still helps your heart a lot." : undefined}>
        <Segmented
          options={[
            { value: "quit", label: "Quit" },
            { value: "keep", label: "Keep" },
          ]}
          value={levers.smoking ? "quit" : "keep"}
          onChange={(value) => setLever("smoking", value === "quit" ? { action: "quit" } : null)}
          label="Smoking"
        />
      </Row>
    );
  }
  return (
    <Row title="Smoking">
      <p className="text-xs leading-5 text-slate-600">Your check-in says you don't smoke, so there is nothing to change here.</p>
    </Row>
  );
}

function WeightControl({ baseline, levers, setLever }: FactorProps) {
  const saved = savedValues(baseline);
  const { kg, bmi, weightGroup } = factorValues(baseline, levers);
  const step = steps(baseline, levers, setLever);
  if (saved.height && saved.weight !== null && kg !== null) {
    return (
      <Row
        title="Weight"
        was={levers.weight ? `${saved.weight} kg` : null}
        note={`Goal: BMI below ${BMI_GOAL} (Malaysia). Score milestone: below ${CARD_CUT_OFFS.bmi}.`}
      >
        <Stepper
          label="weight"
          value={
            <>
              {kg} kg{bmi !== null ? <span className="text-slate-500"> · BMI {bmi.toFixed(1)}</span> : null}
            </>
          }
          decrease={`Lower weight by ${WEIGHT_STEP_KG} kg`}
          increase={`Raise weight by ${WEIGHT_STEP_KG} kg`}
          stepLabel={`${WEIGHT_STEP_KG} kg`}
          {...step("weight")}
        />
      </Row>
    );
  }
  if (saved.height) {
    return (
      <Row title="Weight" note="Your weight wasn't entered, so only a healthy weight can be tried.">
        <Segmented
          options={[
            { value: "keep", label: "Not entered" },
            { value: "healthy", label: "Healthy weight" },
          ]}
          value={levers.weight ? "healthy" : "keep"}
          onChange={(value) => setLever("weight", value === "healthy" ? { category: "healthy" } : null)}
          label="Weight"
        />
      </Row>
    );
  }
  return (
    <Row title="Weight group" was={levers.weight ? WEIGHT_GROUP_LABELS[saved.weightCategory ?? ""] ?? null : null} note="Add your height in a check-in to try exact weights.">
      <Pills
        options={Object.entries(WEIGHT_GROUP_LABELS).map(([value, label]) => ({ value, label }))}
        value={weightGroup}
        onChange={(value) => setLever("weight", { category: value })}
        label="Weight group"
      />
    </Row>
  );
}

function BloodPressureControl({ baseline, levers, setLever }: FactorProps) {
  const saved = savedValues(baseline);
  // A missing bottom number stays missing.
  const { systolic, diastolic } = factorValues(baseline, levers);
  const target = bpTargetFor(saved.diabetic ? "yes" : "no");
  const stage2 = saved.diastolic !== null && saved.diastolic >= CARD_CUT_OFFS.diastolic;
  const readingWas = saved.systolic === null ? null : `${saved.systolic}${saved.diastolic !== null ? `/${saved.diastolic}` : ""} mmHg`;
  const step = steps(baseline, levers, setLever);
  return (
    <Row title="Blood pressure" was={levers.blood_pressure ? readingWas : null} note={target.source}>
      <div className="grid gap-2">
        {systolic !== null ? (
          <Stepper
            label="top number"
            value={<>Top {systolic}</>}
            decrease={`Lower the top number by ${SYSTOLIC_STEP}`}
            increase={`Raise the top number by ${SYSTOLIC_STEP}`}
            stepLabel={`${SYSTOLIC_STEP}`}
            {...step("systolic")}
          />
        ) : null}
        {systolic !== null && diastolic !== null ? (
          <Stepper
            label="bottom number"
            value={<>Bottom {diastolic} mmHg</>}
            decrease={`Lower the bottom number by ${DIASTOLIC_STEP}`}
            increase={`Raise the bottom number by ${DIASTOLIC_STEP}`}
            stepLabel={`${DIASTOLIC_STEP}`}
            {...step("diastolic")}
          />
        ) : (
          <p className="text-xs text-slate-500">{systolic === null ? "Exact reading not entered." : "Bottom number not entered."}</p>
        )}
        <div className="flex flex-wrap gap-2">
          <PresetButton onClick={() => setLever("blood_pressure", bpPreset(baseline, levers, "target"))}>
            Target {target.label}
            {stage2 ? " (with your doctor)" : ""}
          </PresetButton>
          {stage2 && systolic !== null && diastolic !== null ? (
            <PresetButton onClick={() => setLever("blood_pressure", bpPreset(baseline, levers, "below_100"))}>
              Bottom below {CARD_CUT_OFFS.diastolic} (with your doctor)
            </PresetButton>
          ) : null}
        </div>
      </div>
    </Row>
  );
}

function CholesterolControl({ baseline, levers, setLever }: FactorProps) {
  const saved = savedValues(baseline);
  // A stepper when a number is in play, otherwise the categories the patient used.
  const { mgdl, cholesterolCategory } = factorValues(baseline, levers);
  const cholesterolWas = saved.cholesterol !== null ? `${saved.cholesterol} mg/dL` : CATEGORY_LABELS[saved.cholesterolCategory ?? ""] ?? null;
  const step = steps(baseline, levers, setLever);
  if (mgdl !== null) {
    return (
      <Row title="Cholesterol" was={levers.cholesterol ? cholesterolWas : null} note={`Score milestone: below ${CARD_CUT_OFFS.cholesterol} mg/dL.`}>
        <Stepper
          label="cholesterol"
          value={<>{mgdl} mg/dL</>}
          decrease={`Lower cholesterol by ${CHOLESTEROL_STEP} mg/dL`}
          increase={`Raise cholesterol by ${CHOLESTEROL_STEP} mg/dL`}
          stepLabel={`${CHOLESTEROL_STEP}`}
          {...step("cholesterol")}
        />
      </Row>
    );
  }
  return (
    <Row title="Cholesterol" was={levers.cholesterol ? cholesterolWas : null}>
      <Pills
        options={Object.entries(CATEGORY_LABELS).map(([value, label]) => ({ value, label }))}
        value={cholesterolCategory}
        onChange={(value) => setLever("cholesterol", { category: value })}
        label="Cholesterol"
      />
    </Row>
  );
}

function GlucoseControl({ baseline, levers, setLever }: FactorProps) {
  const saved = savedValues(baseline);
  const { glucose } = factorValues(baseline, levers);
  if (saved.diabetic) {
    return (
      <Row title="Blood sugar">
        <p className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-600">
          <Lock aria-hidden="true" className="h-3.5 w-3.5" />
          Managed with your doctor
        </p>
      </Row>
    );
  }
  return (
    <Row title="Blood sugar" was={levers.glucose ? CATEGORY_LABELS[saved.glucoseCategory ?? ""] ?? null : null}>
      <Pills
        options={Object.entries(CATEGORY_LABELS).map(([value, label]) => ({ value, label }))}
        value={glucose}
        onChange={(value) => setLever("glucose", { category: value })}
        label="Blood sugar"
      />
    </Row>
  );
}

const CONTROLS: Record<Factor, (props: FactorProps) => ReactNode> = {
  smoking: SmokingControl,
  weight: WeightControl,
  blood_pressure: BloodPressureControl,
  cholesterol: CholesterolControl,
  glucose: GlucoseControl,
};

/** What a stepper needs: whether each direction is possible, and the change a tap makes. */
function steps(baseline: Intake, levers: WhatIfLevers, setLever: FactorProps["setLever"]) {
  return (control: SteppedControl) => ({
    canDecrease: stepFactor(baseline, levers, control, -1) !== null,
    canIncrease: stepFactor(baseline, levers, control, 1) !== null,
    onStep: (sign: 1 | -1) => {
      const next = stepFactor(baseline, levers, control, sign);
      if (next) setLever(next.factor, next.spec);
    },
  });
}

function Row({ title, was, note, children }: { title: string; was?: string | null; note?: string; children: ReactNode }) {
  return (
    <div className="grid min-w-0 gap-2 px-4 py-3">
      <p className="text-xs font-semibold text-slate-700">
        {title}
        {was ? <span className="font-normal text-slate-500"> · your check-in: {was}</span> : null}
      </p>
      {children}
      {note ? <p className="text-[11px] leading-4 text-slate-500">{note}</p> : null}
    </div>
  );
}

function Stepper({
  label,
  value,
  decrease,
  increase,
  stepLabel,
  canDecrease,
  canIncrease,
  onStep,
}: {
  label: string;
  value: ReactNode;
  decrease: string;
  increase: string;
  stepLabel: string;
  canDecrease: boolean;
  canIncrease: boolean;
  onStep: (sign: 1 | -1) => void;
}) {
  const button = "inline-flex min-h-[44px] min-w-[64px] items-center justify-center gap-1 rounded-full border border-slate-200 text-slate-700 hover:bg-slate-50 disabled:opacity-40";
  return (
    <div className="flex min-w-0 items-center justify-between gap-2" data-stepper={label}>
      <button type="button" aria-label={decrease} disabled={!canDecrease} onClick={() => onStep(-1)} className={button}>
        <Minus aria-hidden="true" className="h-3.5 w-3.5" />
        <span className="text-xs font-semibold tabular-nums">{stepLabel}</span>
      </button>
      <span className="min-w-0 text-center text-sm font-semibold tabular-nums text-slate-900" aria-live="off">
        {value}
      </span>
      <button type="button" aria-label={increase} disabled={!canIncrease} onClick={() => onStep(1)} className={button}>
        <Plus aria-hidden="true" className="h-3.5 w-3.5" />
        <span className="text-xs font-semibold tabular-nums">{stepLabel}</span>
      </button>
    </div>
  );
}

function Segmented({
  options,
  value,
  onChange,
  label,
}: {
  options: { value: string; label: string }[];
  value: string;
  onChange: (value: string) => void;
  label: string;
}) {
  return (
    <div role="group" aria-label={label} className="grid grid-cols-2 gap-1 rounded-full bg-slate-100 p-1">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={value === option.value}
          onClick={() => value !== option.value && onChange(option.value)}
          className={`min-h-[44px] rounded-full px-3 transition-colors ${value === option.value ? "bg-white text-slate-900 shadow-sm" : "text-slate-600 hover:text-slate-900"}`}
        >
          <span className="text-xs font-semibold">{option.label}</span>
        </button>
      ))}
    </div>
  );
}

function Pills({
  options,
  value,
  onChange,
  label,
}: {
  options: { value: string; label: string }[];
  value: string | null;
  onChange: (value: string) => void;
  label: string;
}) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-2">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={value === option.value}
          onClick={() => value !== option.value && onChange(option.value)}
          className={`min-h-[44px] rounded-full border px-3 transition-colors ${
            value === option.value ? "border-cyan-600 bg-cyan-50 text-cyan-900" : "border-slate-200 text-slate-600 hover:bg-slate-50"
          }`}
        >
          <span className="text-xs font-semibold">{option.label}</span>
        </button>
      ))}
    </div>
  );
}

function PresetButton({ onClick, children }: { onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" onClick={onClick} className="min-h-[44px] rounded-full border border-cyan-200 px-3 text-left text-cyan-800 hover:bg-cyan-50">
      <span className="text-xs font-semibold">{children}</span>
    </button>
  );
}
