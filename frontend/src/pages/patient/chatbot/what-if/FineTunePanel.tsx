import type { ReactNode } from "react";
import { Lock, MessageCircleQuestion, MessageSquarePlus, Minus, Pin, Plus, RotateCcw } from "lucide-react";
import { BMI_GOAL, CARD_CUT_OFFS, bmiFor, bpTargetFor } from "../../action-plan/targets";
import {
  CATEGORY_LABELS,
  CHOLESTEROL_STEP,
  DIASTOLIC_STEP,
  RANGES,
  SYSTOLIC_STEP,
  WEIGHT_GROUP_LABELS,
  WEIGHT_STEP_KG,
  savedValues,
} from "./fineTune";
import type { FineTune } from "./useFineTune";

type FineTunePanelProps = {
  tune: FineTune;
  /** A danger warning is active: the scenario is never offered as a goal. */
  danger: boolean;
  busy: boolean;
  canPin: boolean;
  onPin: () => void;
  onAsk: () => void;
  /** The editor only: put the result in the conversation. */
  onShow?: () => void;
};

const clamp = (value: number, [low, high]: readonly [number, number]) => Math.min(Math.max(value, low), high);
const round1 = (value: number) => Math.round(value * 10) / 10;

/**
 * Controls for the five changeable score rules that apply to this patient, in a hairline-divided panel inside
 * the card. Each tap only changes the scenario's inputs; the numbers come back from /simulate.
 */
export function FineTunePanel({ tune, danger, busy, canPin, onPin, onAsk, onShow }: FineTunePanelProps) {
  if (tune.loadError) {
    return <p className="border-t border-slate-100 px-4 py-3 text-xs leading-5 text-slate-600">{tune.loadError} You can still ask in the chat.</p>;
  }
  if (!tune.ready || !tune.baseline) {
    return <p className="border-t border-slate-100 px-4 py-3 text-xs text-slate-500">Loading your saved values…</p>;
  }

  const saved = savedValues(tune.baseline);
  const { levers, setLever } = tune;
  const hasChanges = Object.keys(levers).length > 0;
  const settled = !tune.pending && !tune.failed;

  // Weight: kg stepper with height and weight, "healthy weight" with height only, weight groups without height.
  const kg = typeof levers.weight?.kg === "number" ? (levers.weight.kg as number) : saved.weight;
  const weightGroup = typeof levers.weight?.category === "string" ? (levers.weight.category as string) : saved.weightCategory;
  const bmi = kg !== null ? bmiFor(kg, saved.height) : null;

  // Blood pressure: steppers on the saved reading (or a chosen preset); a missing bottom number stays missing.
  const bp = levers.blood_pressure;
  const systolic = typeof bp?.systolic === "number" ? (bp.systolic as number) : saved.systolic;
  const diastolic = bp ? (typeof bp.diastolic === "number" ? (bp.diastolic as number) : null) : saved.diastolic;
  const target = bpTargetFor(saved.diabetic ? "yes" : "no");
  const stage2 = saved.diastolic !== null && saved.diastolic >= CARD_CUT_OFFS.diastolic;
  const setBp = (nextSystolic: number, nextDiastolic: number | null) =>
    setLever("blood_pressure", nextDiastolic !== null ? { systolic: nextSystolic, diastolic: nextDiastolic } : { systolic: nextSystolic });

  // Cholesterol: stepper when a number is in play, otherwise the categories the patient used.
  const mgdl = typeof levers.cholesterol?.mgdl === "number" ? (levers.cholesterol.mgdl as number) : levers.cholesterol ? null : saved.cholesterol;
  const cholesterolCategory = typeof levers.cholesterol?.category === "string" ? (levers.cholesterol.category as string) : saved.cholesterolCategory;
  // What the check-in says, shown once a control has moved away from it.
  const readingWas = saved.systolic === null ? null : `${saved.systolic}${saved.diastolic !== null ? `/${saved.diastolic}` : ""} mmHg`;
  const cholesterolWas = saved.cholesterol !== null ? `${saved.cholesterol} mg/dL` : CATEGORY_LABELS[saved.cholesterolCategory ?? ""] ?? null;

  const glucose = typeof levers.glucose?.category === "string" ? (levers.glucose.category as string) : saved.glucoseCategory;

  return (
    <div className="border-t border-slate-100" aria-label="Fine-tune this scenario" role="group">
      <div className="divide-y divide-slate-100">
        {saved.smoker ? (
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
        ) : (
          <Row title="Smoking">
            <p className="text-xs leading-5 text-slate-600">Your check-in says you don't smoke, so there is nothing to change here.</p>
          </Row>
        )}

        {saved.height && saved.weight !== null && kg !== null ? (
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
              canDecrease={kg - WEIGHT_STEP_KG >= RANGES.weight[0]}
              canIncrease={kg + WEIGHT_STEP_KG <= RANGES.weight[1]}
              onStep={(sign) => setLever("weight", { kg: round1(clamp(kg + sign * WEIGHT_STEP_KG, RANGES.weight)) })}
            />
          </Row>
        ) : saved.height ? (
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
        ) : (
          <Row title="Weight group" was={levers.weight ? WEIGHT_GROUP_LABELS[saved.weightCategory ?? ""] ?? null : null} note="Add your height in a check-in to try exact weights.">
            <Pills
              options={Object.entries(WEIGHT_GROUP_LABELS).map(([value, label]) => ({ value, label }))}
              value={weightGroup}
              onChange={(value) => setLever("weight", { category: value })}
              label="Weight group"
            />
          </Row>
        )}

        <Row title="Blood pressure" was={bp ? readingWas : null} note={target.source}>
          <div className="grid gap-2">
            {systolic !== null ? (
              <Stepper
                label="top number"
                value={<>Top {systolic}</>}
                decrease={`Lower the top number by ${SYSTOLIC_STEP}`}
                increase={`Raise the top number by ${SYSTOLIC_STEP}`}
                stepLabel={`${SYSTOLIC_STEP}`}
                canDecrease={systolic - SYSTOLIC_STEP >= RANGES.systolic[0] && (diastolic === null || systolic - SYSTOLIC_STEP > diastolic)}
                canIncrease={systolic + SYSTOLIC_STEP <= RANGES.systolic[1]}
                onStep={(sign) => setBp(clamp(systolic + sign * SYSTOLIC_STEP, RANGES.systolic), diastolic)}
              />
            ) : null}
            {systolic !== null && diastolic !== null ? (
              <Stepper
                label="bottom number"
                value={<>Bottom {diastolic} mmHg</>}
                decrease={`Lower the bottom number by ${DIASTOLIC_STEP}`}
                increase={`Raise the bottom number by ${DIASTOLIC_STEP}`}
                stepLabel={`${DIASTOLIC_STEP}`}
                canDecrease={diastolic - DIASTOLIC_STEP >= RANGES.diastolic[0]}
                canIncrease={diastolic + DIASTOLIC_STEP <= RANGES.diastolic[1] && diastolic + DIASTOLIC_STEP < systolic}
                onStep={(sign) => setBp(systolic, clamp(diastolic + sign * DIASTOLIC_STEP, RANGES.diastolic))}
              />
            ) : (
              <p className="text-xs text-slate-500">{systolic === null ? "Exact reading not entered." : "Bottom number not entered."}</p>
            )}
            <div className="flex flex-wrap gap-2">
              <PresetButton
                onClick={() =>
                  setBp(
                    systolic !== null ? Math.min(systolic, target.systolic - 1) : target.systolic - 1,
                    diastolic !== null ? Math.min(diastolic, target.diastolic - 1) : target.diastolic - 1,
                  )
                }
              >
                Target {target.label}
                {stage2 ? " (with your doctor)" : ""}
              </PresetButton>
              {stage2 && systolic !== null && diastolic !== null ? (
                <PresetButton onClick={() => setBp(systolic, Math.min(diastolic, CARD_CUT_OFFS.diastolic - 1))}>
                  Bottom below {CARD_CUT_OFFS.diastolic} (with your doctor)
                </PresetButton>
              ) : null}
            </div>
          </div>
        </Row>

        {mgdl !== null ? (
          <Row title="Cholesterol" was={levers.cholesterol ? cholesterolWas : null} note={`Score milestone: below ${CARD_CUT_OFFS.cholesterol} mg/dL.`}>
            <Stepper
              label="cholesterol"
              value={<>{mgdl} mg/dL</>}
              decrease={`Lower cholesterol by ${CHOLESTEROL_STEP} mg/dL`}
              increase={`Raise cholesterol by ${CHOLESTEROL_STEP} mg/dL`}
              stepLabel={`${CHOLESTEROL_STEP}`}
              canDecrease={mgdl - CHOLESTEROL_STEP >= RANGES.cholesterol[0]}
              canIncrease={mgdl + CHOLESTEROL_STEP <= RANGES.cholesterol[1]}
              onStep={(sign) => setLever("cholesterol", { mgdl: clamp(mgdl + sign * CHOLESTEROL_STEP, RANGES.cholesterol) })}
            />
          </Row>
        ) : (
          <Row title="Cholesterol" was={levers.cholesterol ? cholesterolWas : null}>
            <Pills
              options={Object.entries(CATEGORY_LABELS).map(([value, label]) => ({ value, label }))}
              value={cholesterolCategory}
              onChange={(value) => setLever("cholesterol", { category: value })}
              label="Cholesterol"
            />
          </Row>
        )}

        {saved.diabetic ? (
          <Row title="Blood sugar">
            <p className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-600">
              <Lock aria-hidden="true" className="h-3.5 w-3.5" />
              Managed with your doctor
            </p>
          </Row>
        ) : (
          <Row title="Blood sugar" was={levers.glucose ? CATEGORY_LABELS[saved.glucoseCategory ?? ""] ?? null : null}>
            <Pills
              options={Object.entries(CATEGORY_LABELS).map(([value, label]) => ({ value, label }))}
              value={glucose}
              onChange={(value) => setLever("glucose", { category: value })}
              label="Blood sugar"
            />
          </Row>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 px-4 py-3">
        {onShow ? (
          <button
            type="button"
            disabled={!hasChanges || !settled || busy}
            onClick={onShow}
            className="inline-flex min-h-[44px] items-center gap-1.5 rounded-full border border-cyan-200 px-3 text-cyan-800 hover:bg-cyan-50 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <MessageSquarePlus aria-hidden="true" className="h-3.5 w-3.5" />
            <span className="text-xs font-semibold">Show in chat</span>
          </button>
        ) : null}
        <button
          type="button"
          disabled={!hasChanges || !settled || !canPin}
          title={!canPin ? "You can pin up to 3 results" : undefined}
          onClick={onPin}
          className="inline-flex min-h-[44px] items-center gap-1.5 rounded-full border border-slate-200 px-3 text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <Pin aria-hidden="true" className="h-3.5 w-3.5" />
          <span className="text-xs font-semibold">Pin scenario</span>
        </button>
        <button
          type="button"
          disabled={!hasChanges || !settled || danger || busy}
          title={danger ? "This scenario is outside a safe range, so it isn't a goal to work towards." : undefined}
          onClick={onAsk}
          className="inline-flex min-h-[44px] items-center gap-1.5 rounded-full bg-cyan-600 px-3 text-white hover:bg-cyan-700 disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-500"
        >
          <MessageCircleQuestion aria-hidden="true" className="h-3.5 w-3.5" />
          <span className="text-xs font-semibold">Ask AI how to reach this</span>
        </button>
        <button
          type="button"
          disabled={!tune.dirty}
          onClick={tune.reset}
          className="inline-flex min-h-[44px] items-center gap-1.5 rounded-full px-3 text-slate-600 hover:bg-slate-100 disabled:opacity-40"
        >
          <RotateCcw aria-hidden="true" className="h-3.5 w-3.5" />
          <span className="text-xs font-semibold">Reset</span>
        </button>
      </div>
    </div>
  );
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
