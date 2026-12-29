import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { AlertTriangle, Play } from 'lucide-react';
import type { AssessmentRunResponse, FeatureKey, HistoryKey, MeasurementInput, Prefill } from '../types';
import { featureMeta, historyKeys } from '../constants';
import { ApiError, clinicianApi } from '../api';
import { formatFeatureValue, hdlProblem } from '../utils';
import { Button } from '../../../components/ui/Button';
import { Card, CardHeader } from '../../../components/ui/Card';
import { ErrorBanner, FormStatus, LoadingCard, SelectField, SourceTag, TextField } from './Shared';
import { LAB_UNIT, toMgdl, toMmol, typedLimits } from '../../../lib/labUnits';

type ReadingKey = "sys_bp" | "dia_bp" | "heart_rate" | "height_cm" | "weight_kg" | "tot_chol" | "hdl" | "glucose";

/** Height and weight are typed for the BMI, so they have no value of their own to reuse. */
type ReadingField = { key: ReadingKey; label: string; unit: string; feature?: FeatureKey };

const vitalFields: ReadingField[] = [
  { key: "sys_bp", label: "Systolic BP", unit: "mmHg", feature: "sys_bp" },
  { key: "dia_bp", label: "Diastolic BP", unit: "mmHg", feature: "dia_bp" },
  { key: "heart_rate", label: "Resting heart rate", unit: "bpm", feature: "heart_rate" },
  { key: "height_cm", label: "Height", unit: "cm" },
  { key: "weight_kg", label: "Weight", unit: "kg" },
];
const labFields: ReadingField[] = [
  { key: "tot_chol", label: "Total cholesterol", unit: LAB_UNIT, feature: "tot_chol" },
  { key: "hdl", label: "HDL cholesterol", unit: LAB_UNIT, feature: "hdl" },
  { key: "glucose", label: "Glucose", unit: LAB_UNIT, feature: "glucose" },
];
// In the units the model uses: cholesterol and glucose are typed in mmol/L and converted.
const readingRanges: Record<ReadingKey, [number, number]> = {
  sys_bp: [70, 300],
  dia_bp: [40, 160],
  heart_rate: [30, 200],
  height_cm: [100, 250],
  weight_kg: [25, 300],
  tot_chol: [80, 700],
  hdl: [10, 200],
  glucose: [40, 500],
};

type FormProps = {
  clinicianId: string;
  patientCaseId: string;
  onCompleted: (result: AssessmentRunResponse) => void;
  onCancel: () => void;
};

export function AssessmentForm(props: FormProps) {
  const { clinicianId, patientCaseId } = props;
  const [prefill, setPrefill] = useState<Prefill | null>(null);
  const [loadError, setLoadError] = useState<ApiError | null>(null);

  useEffect(() => {
    let current = true;
    clinicianApi
      .prefill(clinicianId, patientCaseId)
      .then((body) => current && setPrefill(body))
      .catch((caught: ApiError) => current && setLoadError(caught));
    return () => {
      current = false;
    };
  }, [clinicianId, patientCaseId]);

  if (loadError) {
    return <ErrorBanner message={loadError.message} details={loadError.details} />;
  }
  return prefill ? <AssessmentFields {...props} prefill={prefill} /> : <LoadingCard label="Loading the patient's latest values…" />;
}

/** Asks for what the default model needs (the keys of `prefill.fields`), starting from the patient's record. */
export function AssessmentFields({ clinicianId, patientCaseId, onCompleted, onCancel, prefill }: FormProps & { prefill: Prefill }) {
  const askedHistory = historyKeys.filter((key) => prefill.fields[key]);
  // Height and weight are there to work out the BMI.
  const isAsked = ({ feature = "bmi" }: ReadingField) => Boolean(prefill.fields[feature]);
  const lastSubmission = useRef<{ inputs: string; id: string } | null>(null);
  const [readings, setReadings] = useState<Partial<Record<ReadingKey, string>>>({});
  const [history, setHistory] = useState<Partial<Record<HistoryKey, string>>>(() =>
    Object.fromEntries(askedHistory.map((key) => [key, String(prefill.fields[key]?.value ?? "")])),
  );
  // Asked for only when the record has none: a patient who joined through the app starts without one.
  const [dateOfBirth, setDateOfBirth] = useState("");
  const [historyConfirmed, setHistoryConfirmed] = useState(false);
  const [visitLabel, setVisitLabel] = useState("");
  const [submitError, setSubmitError] = useState<ApiError | null>(null);
  const [isRunning, setIsRunning] = useState(false);

  const bmiPreview = useMemo(() => {
    const height = Number(readings.height_cm);
    const weight = Number(readings.weight_kg);
    return height && weight ? Math.round((weight / (height / 100) ** 2) * 10) / 10 : null;
  }, [readings.height_cm, readings.weight_kg]);

  const readingErrors = Object.fromEntries(
    (Object.entries(readings) as [ReadingKey, string][])
      .filter(([, value]) => value !== "")
      .map(([key, value]) => {
        const [low, high] = readingRanges[key];
        const number = toMgdl(key, value);
        const [lowest, highest] = typedLimits(key, [low, high]);
        return [key, Number.isFinite(number) && number >= low && number <= high ? null : `Enter a value between ${lowest} and ${highest}.`];
      })
      .filter(([, message]) => message),
  ) as Partial<Record<ReadingKey, string>>;
  // Today's value, or the last one it is run with.
  const labValue = (key: "tot_chol" | "hdl") => (readings[key] ? toMgdl(key, readings[key]) : prefill.fields[key]?.value);
  const hdlTooHigh = hdlProblem(labValue("tot_chol"), labValue("hdl"));
  if (hdlTooHigh && !readingErrors.tot_chol) {
    readingErrors.hdl ??= hdlTooHigh;
  }

  const providedToday = new Set<FeatureKey>([
    ...(Object.entries(readings) as [ReadingKey, string][])
      .filter(([key, value]) => value !== "" && !readingErrors[key])
      .flatMap(([key]) => (key === "height_cm" || key === "weight_kg" ? [] : [key as FeatureKey])),
    ...(bmiPreview ? (["bmi"] as FeatureKey[]) : []),
    ...askedHistory.filter((key) => history[key] !== ""),
    ...(dateOfBirth ? (["age"] as FeatureKey[]) : []),
  ]);
  const stillMissing = prefill.missing.filter((key) => !providedToday.has(key));
  const staleNotUpdated = prefill.stale.filter((key) => !providedToday.has(key));
  const historyChanged = askedHistory.some(
    (key) => history[key] !== "" && String(prefill.fields[key]?.value ?? "") !== history[key],
  );

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (stillMissing.length || Object.keys(readingErrors).length) {
      return;
    }
    setIsRunning(true);
    setSubmitError(null);

    const measurement: MeasurementInput = Object.fromEntries(
      (Object.entries(readings) as [ReadingKey, string][])
        .filter(([, value]) => value !== "")
        .map(([key, value]) => [key, toMgdl(key, value)]),
    );
    const sendHistory = historyConfirmed || historyChanged;
    try {
      const payload = {
        measurement: Object.keys(measurement).length ? { ...measurement, source: "clinician" as const } : undefined,
        history: sendHistory
          ? (Object.fromEntries(
              askedHistory.filter((key) => history[key] !== "").map((key) => [key, Number(history[key])]),
            ) as Partial<Record<HistoryKey, number>>)
          : undefined,
        visit_label: visitLabel.trim() || undefined,
      };
      const inputs = JSON.stringify([patientCaseId, payload]);
      if (lastSubmission.current?.inputs !== inputs) {
        lastSubmission.current = { inputs, id: crypto.randomUUID() };
      }
      if (dateOfBirth) {
        await clinicianApi.setDateOfBirth(clinicianId, patientCaseId, dateOfBirth);
      }
      const result = await clinicianApi.runAssessment(clinicianId, patientCaseId, {
        ...payload, submission_id: lastSubmission.current.id,
      });
      onCompleted(result);
    } catch (caught) {
      setSubmitError(caught as ApiError);
      setIsRunning(false);
    }
  }

  const bmi = prefill.fields.bmi;
  const readingField = (field: ReadingField) => {
    const previous = field.feature ? prefill.fields[field.feature] : null;
    const lastShown = previous?.value !== null && previous?.value !== undefined ? toMmol(field.key, previous.value) : null;
    return (
      <TextField
        key={field.key}
        label={field.label}
        type="number"
        unit={field.unit}
        value={readings[field.key] ?? ""}
        onChange={(value) => setReadings((current) => ({ ...current, [field.key]: value }))}
        placeholder={lastShown !== null ? `Last: ${lastShown}` : "Required"}
        validationMessage={readingErrors[field.key] ?? undefined}
        validationTone={readingErrors[field.key] ? "error" : previous?.stale && !readings[field.key] ? "warning" : undefined}
        helperText={
          readings[field.key]
            ? <span className="text-xs font-semibold text-emerald-700">New reading today</span>
            : previous ? <SourceTag source={previous.source} daysOld={previous.days_old} stale={previous.stale} /> : undefined
        }
      />
    );
  };

  return (
    <div className="max-w-5xl">
    <form onSubmit={submit} className="min-w-0 space-y-6">
      <Card className="p-6">
        <CardHeader
          title="Today's readings"
          subtitle="Blank fields reuse the last value"
        />
        <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{vitalFields.filter(isAsked).map(readingField)}</div>
        {bmi ? (
          <p className="mt-3 text-xs text-slate-500">
            BMI:{" "}
            {bmiPreview
              ? <strong className="text-slate-800">{bmiPreview} kg/m² (from today's height and weight)</strong>
              : bmi.value === null
                ? <span className="font-semibold text-red-600">not recorded. Enter height and weight.</span>
                : <>{formatFeatureValue("bmi", bmi.value)} <SourceTag source={bmi.source} daysOld={bmi.days_old} stale={bmi.stale} /></>}
          </p>
        ) : null}
        <h3 className="mt-6 text-sm font-bold text-slate-900">Lab results</h3>
        <div className="mt-3 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{labFields.filter(isAsked).map(readingField)}</div>
      </Card>

      <Card className="p-6">
        <CardHeader
          title="Confirm medical history"
          subtitle="Confirm with the patient"
        />
        <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {prefill.missing.includes("age") ? (
            <TextField label="Date of birth" type="date" value={dateOfBirth} onChange={setDateOfBirth} />
          ) : null}
          {askedHistory.map((key) =>
            key === "cigs_per_day" ? (
              <TextField
                key={key}
                label={featureMeta[key].label}
                type="number"
                value={history[key] ?? ""}
                onChange={(value) => setHistory((current) => ({ ...current, [key]: value }))}
                disabled={history.current_smoker === "0"}
                helperText={<SourceTag source={prefill.fields[key]?.source} daysOld={prefill.fields[key]?.days_old} />}
              />
            ) : (
              <SelectField
                key={key}
                label={featureMeta[key].label}
                value={history[key] ?? ""}
                onChange={(value) =>
                  setHistory((current) => ({
                    ...current,
                    [key]: value,
                    ...(key === "current_smoker" && value === "0" ? { cigs_per_day: "0" } : {}),
                  }))
                }
                options={key === "sex" ? [["1", "Male"], ["0", "Female"]] : [["1", "Yes"], ["0", "No"]]}
                helperText={<SourceTag source={prefill.fields[key]?.source} daysOld={prefill.fields[key]?.days_old} />}
              />
            ),
          )}
        </div>
        <label className="mt-5 flex items-center gap-3 text-sm font-semibold text-slate-700">
          <input
            type="checkbox"
            className="h-4 w-4 accent-cyan-600"
            checked={historyConfirmed}
            onChange={(event) => setHistoryConfirmed(event.target.checked)}
          />
          I confirmed this history with the patient today
        </label>
      </Card>

      <Card className="p-6">
        <div className="grid gap-4 md:grid-cols-[1fr_auto] md:items-end">
          <TextField label="Visit label (optional)" value={visitLabel} onChange={setVisitLabel} />
          <div className="flex gap-3">
            <Button type="button" variant="secondary" onClick={onCancel}>Cancel</Button>
            <Button type="submit" disabled={isRunning || stillMissing.length > 0 || Object.keys(readingErrors).length > 0}>
              <Play className="h-4 w-4" />
              {isRunning ? "Running…" : "Run assessment"}
            </Button>
          </div>
        </div>
        <div className="mt-4 space-y-2 text-sm">
          <FormStatus
            missing={stillMissing.filter((key) => !(key in readingErrors)).map((key) => featureMeta[key].label)}
            toCorrect={[...vitalFields, ...labFields].filter(({ key }) => readingErrors[key]).map(({ label }) => label)}
          />
          {staleNotUpdated.length ? (
            <p className="flex items-center gap-2 text-amber-700">
              <AlertTriangle className="h-4 w-4" />
              Out of date: {staleNotUpdated.map((key) => featureMeta[key].label).join(", ")}
            </p>
          ) : null}
        </div>
        {submitError ? <div className="mt-4"><ErrorBanner message={submitError.message} details={submitError.details} /></div> : null}
      </Card>
    </form>
    </div>
  );
}
