import { useMemo, useState, type FormEvent } from 'react';
import { Play } from 'lucide-react';
import type { AssessmentRunResponse, FeatureKey } from '../types';
import { featureMeta } from '../constants';
import { ApiError, clinicianApi } from '../api';
import { toMgdl, typedLimits } from '../../../lib/labUnits';
import { hdlProblem } from '../utils';
import { Button } from '../../../components/ui/Button';
import { Card, CardHeader } from '../../../components/ui/Card';
import { ErrorBanner, FormStatus, SelectField, TextField } from './Shared';

type FormKey = FeatureKey | "height_cm" | "weight_kg";

const sections: { title: string; fields: FormKey[] }[] = [
  { title: "About the patient", fields: ["sex", "age"] },
  { title: "Medical history", fields: ["current_smoker", "cigs_per_day", "prevalent_hyp", "bp_meds", "diabetes", "prevalent_chd", "prevalent_stroke"] },
  { title: "Vitals", fields: ["sys_bp", "dia_bp", "heart_rate", "bmi", "height_cm", "weight_kg"] },
  { title: "Lab results", fields: ["tot_chol", "hdl", "glucose"] },
];

const extraFields: Record<"height_cm" | "weight_kg", { label: string; unit: string; min: number; max: number }> = {
  height_cm: { label: "Height", unit: "cm", min: 100, max: 250 },
  weight_kg: { label: "Weight", unit: "kg", min: 25, max: 300 },
};

/** Everything the default model needs, entered by hand, for an assessment that isn't tied to a patient yet. */
export function QuickAssessmentForm({
  clinicianId,
  inputs,
  onCompleted,
  onCancel,
}: {
  clinicianId: string;
  inputs: FeatureKey[];
  onCompleted: (result: AssessmentRunResponse) => void;
  onCancel: () => void;
}) {
  const [typed, setTyped] = useState<Partial<Record<FormKey, string>>>({});
  const [visitLabel, setVisitLabel] = useState("");
  const [error, setError] = useState<ApiError | null>(null);
  const [isRunning, setIsRunning] = useState(false);

  const set = (key: FormKey, value: string) =>
    setTyped((current) => ({
      ...current,
      [key]: value,
      // Non-smokers smoke zero cigarettes; keep the two fields consistent.
      ...(key === "current_smoker" && value === "0" ? { cigs_per_day: "0" } : {}),
    }));

  const bmiFromHeight = useMemo(() => {
    const height = Number(typed.height_cm);
    const weight = Number(typed.weight_kg);
    return height && weight ? Math.round((weight / (height / 100) ** 2) * 10) / 10 : null;
  }, [typed.height_cm, typed.weight_kg]);

  const errors: Partial<Record<FormKey, string>> = {};
  const values: Partial<Record<FeatureKey, number | null>> = {};
  for (const key of inputs) {
    const raw = key === "bmi" && !typed.bmi && bmiFromHeight ? String(bmiFromHeight) : typed[key];
    if (raw === undefined || raw === "") {
      values[key] = null;
      continue;
    }
    const meta = featureMeta[key];
    const number = toMgdl(key, raw);
    if (meta.kind === "number" && (!Number.isFinite(number) || (meta.min !== undefined && number < meta.min) || (meta.max !== undefined && number > meta.max))) {
      const [low, high] = typedLimits(key, [meta.min ?? 0, meta.max ?? 0]);
      errors[key] = `Enter a value between ${low} and ${high}.`;
      values[key] = null;
      continue;
    }
    values[key] = number;
  }
  if (values.current_smoker === 0 && (values.cigs_per_day ?? 0) > 0) {
    errors.cigs_per_day = "Must be 0 for a non-smoker.";
  }
  const hdlTooHigh = hdlProblem(values.tot_chol, values.hdl);
  if (hdlTooHigh) {
    errors.hdl = hdlTooHigh;
  }
  const missing = inputs.filter((key) => values[key] === null || values[key] === undefined);
  const canRun = !missing.length && !Object.keys(errors).length;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!canRun) {
      return;
    }
    setIsRunning(true);
    setError(null);
    try {
      const result = await clinicianApi.runQuickAssessment(clinicianId, values as Partial<Record<FeatureKey, number>>, visitLabel.trim() || undefined);
      onCompleted(result);
    } catch (caught) {
      setError(caught as ApiError);
      setIsRunning(false);
    }
  }

  const isAsked = (key: FormKey) => inputs.includes(key === "height_cm" || key === "weight_kg" ? "bmi" : key);

  const field = (key: FormKey) => {
    if (key === "height_cm" || key === "weight_kg") {
      const meta = extraFields[key];
      return (
        <TextField key={key} label={meta.label} type="number" unit={meta.unit} value={typed[key] ?? ""} onChange={(value) => set(key, value)} placeholder="Optional" />
      );
    }
    const meta = featureMeta[key];
    if (meta.kind === "binary") {
      return (
        <SelectField
          key={key}
          label={meta.label}
          value={typed[key] ?? ""}
          onChange={(value) => set(key, value)}
          options={key === "sex" ? [["1", "Male"], ["0", "Female"]] : [["1", "Yes"], ["0", "No"]]}
          placeholder="Choose"
        />
      );
    }
    return (
      <TextField
        key={key}
        label={meta.label}
        type="number"
        unit={meta.unit}
        value={key === "bmi" && !typed.bmi && bmiFromHeight ? String(bmiFromHeight) : typed[key] ?? ""}
        onChange={(value) => set(key, value)}
        disabled={key === "cigs_per_day" && typed.current_smoker === "0"}
        validationMessage={errors[key]}
        validationTone={errors[key] ? "error" : undefined}
        helperText={
          key === "bmi" && !typed.bmi && bmiFromHeight
            ? <span className="text-xs text-slate-500">From height and weight</span>
            : undefined
        }
      />
    );
  };

  return (
    <div className="max-w-5xl">
      <form onSubmit={submit} className="min-w-0 space-y-6">
        {sections.map((section) => (
          <Card key={section.title} className="p-6">
            <CardHeader title={section.title} subtitle={section.title === "Vitals" && isAsked("bmi") ? "BMI, or height and weight" : undefined} />
            <div className="mt-5 grid gap-4 md:grid-cols-3">{section.fields.filter(isAsked).map(field)}</div>
          </Card>
        ))}

        <Card className="p-6">
          <div className="grid gap-4 md:grid-cols-[1fr_auto] md:items-end">
            <TextField label="Label (optional)" value={visitLabel} onChange={setVisitLabel} />
            <div className="flex gap-3">
              <Button type="button" variant="secondary" onClick={onCancel}>Cancel</Button>
              <Button type="submit" disabled={isRunning || !canRun}>
                <Play className="h-4 w-4" />
                {isRunning ? "Running…" : "Run assessment"}
              </Button>
            </div>
          </div>
          <div className="mt-4 space-y-2">
            <FormStatus
              missing={missing.filter((key) => !errors[key]).map((key) => featureMeta[key].label)}
              toCorrect={(Object.keys(errors) as FeatureKey[]).map((key) => featureMeta[key].label)}
            />
          </div>
          {error ? <div className="mt-4"><ErrorBanner message={error.message} details={error.details} /></div> : null}
        </Card>
      </form>
    </div>
  );
}
