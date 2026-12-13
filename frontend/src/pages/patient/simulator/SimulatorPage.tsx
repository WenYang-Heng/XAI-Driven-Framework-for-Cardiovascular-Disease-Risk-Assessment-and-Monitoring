import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { Bookmark, Check, ChevronDown, Cigarette, ClipboardList, Droplets, HeartPulse, Loader2, RotateCcw, Scale, Stethoscope } from "lucide-react";
import { Button } from "../../../components/ui/Button";
import { Card, CardHeader } from "../../../components/ui/Card";
import type { AssessmentHistoryItem } from "../assessment-history/AssessmentHistoryPage";
import { CompareView } from "./components/CompareView";
import { ControlCard, Segmented, Track } from "./components/FactorControls";
import { FixedFactors } from "./components/FixedFactors";
import { GuidanceCards } from "./components/GuidanceCards";
import { WhereToStart, actionPhrase } from "./components/PlainView";
import { RiskPill, formatPercent } from "../risk-display";
import { RiskHero } from "./components/RiskHero";
import { RiskIconArray } from "./components/RiskVisuals";
import { PathwayChart } from "./components/SimulatorCharts";
import { MAX_SAVED_SCENARIOS, useSavedScenarios, type SavedScenario } from "./savedScenarios";
import {
  inputsFromAssessment,
  normaliseInputs,
  simulateScenario,
  type Category,
  type FixedInputs,
  type RiskLevel,
  type ScenarioInputs,
  type SimulationResult,
  type WeightCategory,
} from "./simulatorApi";
import { BMI_GOAL, CARD_CUT_OFFS, bmiFor, bpTargetFor, weightForBmi, type GuidanceTopic } from "./targets";

export type SimulatorSummary = {
  current_risk_percentage: number;
  projected_risk_percentage: number;
  best_achievable_percentage: number;
  /** Scenario minus current, in percentage points (absolute, never relative). */
  risk_change_points: number;
  current_category: RiskLevel;
  projected_category: RiskLevel;
  changes: { change: string; from: string; to: string; effect_alone_points: number }[];
  best_first_order: string[];
  safety_warnings: string[];
  prediction_source: SimulationResult["prediction_source"];
};

type SimulatorPageProps = {
  assessment: AssessmentHistoryItem | null;
  userId?: string;
  isLoading: boolean;
  onStartAssessment: () => void;
  onSummaryChange?: (summary: SimulatorSummary | null) => void;
};

type Preset = {
  id: string;
  title: string;
  desc: string;
  /** The inputs this suggestion changes, so it can be switched off again. */
  fields: (keyof ScenarioInputs)[];
  apply: (current: ScenarioInputs) => ScenarioInputs;
};

type Tab = "explore" | "compare";

const CATEGORY_LABELS: Record<Category, string> = {
  normal: "Normal",
  above_normal: "Above normal",
  well_above_normal: "Well above normal",
  unknown: "Not sure",
};

const WEIGHT_LABELS: Record<WeightCategory, string> = {
  healthy: "Healthy weight",
  overweight: "Overweight",
  obese: "Obese",
  unsure: "Not sure",
};

// Slider limits stay inside what server-api accepts; safety warnings flag unsafe values inside them.
const LIMITS = {
  systolic: { min: 80, max: 220 },
  diastolic: { min: 40, max: 130 },
  weight: { min: 30, max: 200 },
  cholesterol: { min: 100, max: 400 },
};

// Lowest safe values, as in server-api's simulation_safety.py (LOW_SYSTOLIC, LOW_DIASTOLIC, UNDERWEIGHT_BMI).
const SAFE_LIMITS = { systolic: 90, diastolic: 60, bmi: 18.5 };

const DEBOUNCE_MS = 350;

export function SimulatorPage({ assessment, userId, isLoading, onStartAssessment, onSummaryChange }: SimulatorPageProps) {
  useEffect(() => {
    if (!assessment || !userId) onSummaryChange?.(null);
  }, [assessment, userId, onSummaryChange]);

  if (isLoading) {
    return (
      <Card className="flex items-center gap-3 p-6 text-slate-600">
        <Loader2 className="h-5 w-5 animate-spin text-cyan-700" />
        Loading your latest assessment...
      </Card>
    );
  }

  if (!assessment || !userId) {
    return (
      <section className="grid gap-6">
        <PageIntro />
        <Card className="grid justify-items-start gap-4 p-6">
          <span className="grid h-12 w-12 place-items-center rounded-2xl bg-cyan-50 text-cyan-700">
            <ClipboardList className="h-6 w-6" />
          </span>
          <div>
            <h3 className="text-lg font-bold tracking-tight text-slate-950">Complete a risk assessment first</h3>
            <p className="mt-2 max-w-xl leading-7 text-slate-600">
              The simulator starts from your own saved health information, then lets you explore how changing blood pressure,
              weight, cholesterol, blood sugar and smoking may affect your estimated risk.
            </p>
          </div>
          <Button onClick={onStartAssessment}>Start assessment</Button>
        </Card>
      </section>
    );
  }

  // Keyed so the scenario resets whenever a different assessment becomes the baseline.
  return <Simulator key={assessment.assessment_id} assessment={assessment} userId={userId} onSummaryChange={onSummaryChange} />;
}

function Simulator({
  assessment,
  userId,
  onSummaryChange,
}: {
  assessment: AssessmentHistoryItem;
  userId: string;
  onSummaryChange?: (summary: SimulatorSummary | null) => void;
}) {
  const { fixed, inputs: baseline } = useMemo(() => inputsFromAssessment(assessment, userId), [assessment, userId]);
  const [tab, setTab] = useState<Tab>("explore");
  const [scenario, setScenario] = useState<ScenarioInputs>(baseline);
  const [result, setResult] = useState<SimulationResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isScoring, setIsScoring] = useState(true);
  const [showDetails, setShowDetails] = useState(false);
  const saved = useSavedScenarios(userId);
  const usesWeightKg = fixed.heightCm !== null;
  const bpTarget = bpTargetFor(fixed.diabetesHistory);

  useEffect(() => {
    const controller = new AbortController();
    setIsScoring(true);
    const timer = window.setTimeout(() => {
      simulateScenario(fixed, baseline, scenario, controller.signal)
        .then((data) => {
          setResult(data);
          setError(null);
        })
        .catch((reason: unknown) => {
          if (controller.signal.aborted) return;
          setError(reason instanceof Error ? reason.message : "Unable to score this scenario.");
        })
        .finally(() => {
          if (!controller.signal.aborted) setIsScoring(false);
        });
    }, DEBOUNCE_MS);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [fixed, baseline, scenario]);

  useEffect(() => {
    if (!result) return;
    onSummaryChange?.({
      current_risk_percentage: result.baseline.risk_percentage,
      projected_risk_percentage: result.scenario.risk_percentage,
      best_achievable_percentage: result.best_achievable.risk_percentage,
      risk_change_points: result.delta_pp,
      current_category: result.baseline.risk_category,
      projected_category: result.scenario.risk_category,
      changes: result.changes.map((change) => ({
        change: change.label,
        from: change.from_value,
        to: change.to_value,
        effect_alone_points: Math.round(change.risk_change_alone * 1000) / 10,
      })),
      best_first_order: [...result.changes].sort((a, b) => a.rank - b.rank).map((change) => change.label),
      safety_warnings: result.safety_warnings
        .filter((warning) => warning.severity !== "info")
        .map((warning) => `${warning.title}: ${warning.message}`),
      prediction_source: result.prediction_source,
    });
  }, [result, onSummaryChange]);

  const update = <Key extends keyof ScenarioInputs>(key: Key, value: ScenarioInputs[Key]) =>
    setScenario((current) => ({ ...current, [key]: value }));
  const setSystolic = (value: number) =>
    setScenario((current) => ({ ...current, systolicBp: value, diastolicBp: Math.min(current.diastolicBp, value - 10) }));
  const setDiastolic = (value: number) =>
    setScenario((current) => ({ ...current, diastolicBp: value, systolicBp: Math.max(current.systolicBp, value + 10) }));

  const presets = useMemo(() => buildPresets(baseline, fixed, bpTarget), [baseline, fixed, bpTarget]);
  const isPresetActive = (preset: Preset) => {
    const applied = preset.apply(scenario);
    return (
      preset.fields.every((field) => applied[field] === scenario[field]) &&
      preset.fields.some((field) => scenario[field] !== baseline[field])
    );
  };
  const togglePreset = (preset: Preset) =>
    setScenario((current) =>
      isPresetActive(preset)
        ? { ...current, ...Object.fromEntries(preset.fields.map((field) => [field, baseline[field]])) }
        : preset.apply(current),
    );
  const isChanged = (...keys: (keyof ScenarioInputs)[]) => keys.some((key) => scenario[key] !== baseline[key]);
  const hasChanges = (Object.keys(baseline) as (keyof ScenarioInputs)[]).some((key) => isChanged(key));

  // Only show warnings once they match the inputs on screen (results are debounced).
  const warnings = result && !isScoring ? result.safety_warnings : [];
  const leverWarnings = (lever: string) => warnings.filter((warning) => warning.lever === lever && warning.severity !== "info");
  const generalWarnings = warnings.filter((warning) => warning.lever === null && warning.severity !== "info");
  const crossingsFor = (lever: string) => (result && !isScoring ? result.small_crossings.filter((crossing) => crossing.lever === lever) : []);
  const lineStatus = (factor: string) => {
    const line = result?.card_lines.find((item) => item.factor === factor && item.modifiable);
    if (!line) return undefined;
    return line.scenario_applies
      ? { text: "Raising your score", tone: "raises" as const }
      : { text: "Below the score's cut-off", tone: "clear" as const };
  };

  const baselineBmi = bmiFor(baseline.weightKg, fixed.heightCm);
  const relevantGuidance = useMemo(() => {
    const topics = new Set<GuidanceTopic>(["eating"]);
    if (baseline.smoking) topics.add("smoking");
    if (fixed.alcohol) topics.add("alcohol");
    if (fixed.activityLevel === "low") topics.add("activity");
    if ((baselineBmi !== null && baselineBmi >= BMI_GOAL) || baseline.weightCategory === "overweight" || baseline.weightCategory === "obese") {
      topics.add("weight");
    }
    if (fixed.diagnosedHypertension === "yes" || baseline.systolicBp >= bpTarget.systolic || baseline.diastolicBp >= bpTarget.diastolic) {
      topics.add("salt");
    }
    return topics;
  }, [baseline, fixed, baselineBmi, bpTarget]);

  const loadScenario = (item: SavedScenario) => {
    setScenario(normaliseInputs(item.inputs, baseline));
    setTab("explore");
  };

  const diastolicUnknown = fixed.unknown.diastolic && scenario.diastolicBp === baseline.diastolicBp;
  const systolicUnknown = fixed.unknown.systolic && scenario.systolicBp === baseline.systolicBp;
  const weightUnknown = fixed.unknown.weight && scenario.weightKg === baseline.weightKg;
  const diabetesDiagnosed = fixed.diabetesHistory === "yes";
  // Below a safe range (same cut-offs as server-api's simulation_safety.py) or a danger warning: never "At goal".
  const isDanger = (lever: string) => leverWarnings(lever).some((warning) => warning.severity === "danger");
  const scenarioBmi = bmiFor(scenario.weightKg, fixed.heightCm);
  const weightUnsafe = (scenarioBmi !== null && scenarioBmi < SAFE_LIMITS.bmi) || isDanger("weight") || leverWarnings("weight").some((warning) => warning.code === "underweight");
  const bpUnsafe = scenario.systolicBp < SAFE_LIMITS.systolic || scenario.diastolicBp < SAFE_LIMITS.diastolic || isDanger("blood_pressure");

  return (
    <section className="grid gap-6">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <PageIntro />
        {tab === "explore" ? (
          <Button variant="secondary" onClick={() => setScenario(baseline)} disabled={!hasChanges}>
            <RotateCcw className="h-4 w-4" />
            Reset to my values
          </Button>
        ) : null}
      </div>

      <div role="tablist" aria-label="Simulator view" className="inline-flex w-fit rounded-2xl border border-slate-200 bg-slate-50 p-1">
        <TabButton active={tab === "explore"} onClick={() => setTab("explore")}>Explore</TabButton>
        <TabButton active={tab === "compare"} onClick={() => setTab("compare")}>
          Compare{saved.scenarios.length ? ` (${saved.scenarios.length})` : ""}
        </TabButton>
      </div>

      {tab === "compare" ? (
        <CompareView
          scenarios={saved.scenarios}
          fixed={fixed}
          baseline={baseline}
          currentAssessmentId={assessment.assessment_id}
          onLoad={loadScenario}
          onDelete={saved.remove}
          onGoExplore={() => setTab("explore")}
        />
      ) : (
        <>
          <div className="grid gap-6 pb-24 xl:grid-cols-[1.1fr_0.9fr] xl:pb-0">
            <div className="grid content-start gap-6">
              {result ? <FixedFactors fixed={fixed} lines={result.card_lines} /> : null}

              {presets.length ? (
                <Card className="grid gap-4 p-6">
                  <CardHeader title="Start with a suggestion" subtitle="Tap one or more to add them to your scenario. Tap again to remove it." />
                  <div className="grid gap-3 sm:grid-cols-2">
                    {presets.map((preset) => {
                      const active = isPresetActive(preset);
                      return (
                        <button
                          key={preset.id}
                          type="button"
                          aria-pressed={active}
                          onClick={() => togglePreset(preset)}
                          className={`rounded-[20px] border p-4 text-left transition ${
                            active ? "border-cyan-500 bg-cyan-50 ring-2 ring-cyan-100" : "border-slate-200 bg-white hover:border-cyan-200 hover:bg-cyan-50"
                          }`}
                        >
                          <span className="flex items-start justify-between gap-3">
                            <span className="font-bold tracking-tight text-slate-900">{preset.title}</span>
                            <span
                              aria-hidden="true"
                              className={`grid h-6 w-6 shrink-0 place-items-center rounded-full border ${
                                active ? "border-cyan-600 bg-cyan-600 text-white" : "border-slate-300 bg-white"
                              }`}
                            >
                              {active ? <Check className="h-3.5 w-3.5" /> : null}
                            </span>
                          </span>
                          <span className="mt-1 block text-sm leading-6 text-slate-600">{preset.desc}</span>
                        </button>
                      );
                    })}
                  </div>
                </Card>
              ) : null}

              <Card className="grid gap-4 p-6">
                <CardHeader
                  title="What you can change on this score"
                  subtitle="Each track shows your clinical goal and the score's cut-off (the point where the estimate changes)."
                />

                <ControlCard
                  icon={Cigarette}
                  label="Smoking"
                  status={baseline.smoking ? lineStatus("smoking") : undefined}
                  changed={isChanged("smoking")}
                  was="smoking"
                  warnings={leverWarnings("smoking")}
                >
                  {baseline.smoking ? (
                    <>
                      <Segmented
                        label="Smoking"
                        value={scenario.smoking ? "keep" : "quit"}
                        options={[{ value: "quit", label: "Quit" }, { value: "keep", label: "Keep smoking" }]}
                        onChange={(value) => update("smoking", value === "keep")}
                      />
                      {fixed.cigarettesPerDay !== "10_or_more" ? (
                        <p className="text-xs leading-5 text-slate-500">
                          This score only counts 10 or more cigarettes a day, so quitting may not change the number here. Quitting
                          still lowers your real-world risk.
                        </p>
                      ) : null}
                    </>
                  ) : (
                    <p className="text-sm text-slate-600">You do not smoke. Keep it that way.</p>
                  )}
                </ControlCard>

                <ControlCard
                  icon={Scale}
                  label="Weight"
                  status={lineStatus("weight")}
                  changed={isChanged("weightKg", "weightCategory")}
                  was={usesWeightKg ? (fixed.unknown.weight ? "not entered" : `${baseline.weightKg} kg`) : WEIGHT_LABELS[baseline.weightCategory]}
                  warnings={leverWarnings("weight")}
                  crossings={crossingsFor("weight")}
                >
                  {usesWeightKg && fixed.heightCm ? (
                    <>
                      <Track
                        label="Body weight"
                        value={scenario.weightKg}
                        min={Math.min(LIMITS.weight.min, baseline.weightKg)}
                        max={Math.max(LIMITS.weight.max, baseline.weightKg)}
                        unit="kg"
                        goal={{ value: weightForBmi(BMI_GOAL, fixed.heightCm), label: `Goal: BMI ${BMI_GOAL}` }}
                        milestone={{ value: weightForBmi(CARD_CUT_OFFS.bmi, fixed.heightCm), label: `Score milestone: BMI ${CARD_CUT_OFFS.bmi}` }}
                        unsafe={weightUnsafe}
                        display={(value) =>
                          weightUnknown ? "Not entered" : `${value} kg · BMI ${Math.round((bmiFor(value, fixed.heightCm) ?? 0) * 10) / 10}`
                        }
                        onChange={(value) => update("weightKg", value)}
                      />
                      <p className="text-xs leading-5 text-slate-500">
                        Goal: BMI below {BMI_GOAL} (Malaysian target), about {weightForBmi(BMI_GOAL, fixed.heightCm)} kg at{" "}
                        {fixed.heightCm} cm. The score itself only counts BMI {CARD_CUT_OFFS.bmi} or more. Weight changes BMI only here,
                        not blood pressure.
                      </p>
                      {fixed.unknown.weight ? (
                        <p className="text-xs leading-5 text-amber-700">
                          No weight was saved with your assessment, so the score leaves it out until you move the slider.
                        </p>
                      ) : null}
                    </>
                  ) : (
                    <>
                      <Segmented
                        label="Weight"
                        value={scenario.weightCategory}
                        options={weightOptions(baseline.weightCategory)}
                        onChange={(value) => update("weightCategory", value)}
                      />
                      <p className="text-xs leading-5 text-slate-500">
                        Your height was not saved, so weight is shown as a group. Add your height in a new assessment to use a slider.
                      </p>
                    </>
                  )}
                </ControlCard>

                <ControlCard
                  icon={HeartPulse}
                  label="Blood pressure"
                  status={lineStatus("blood_pressure")}
                  changed={isChanged("systolicBp", "diastolicBp")}
                  was={
                    systolicUnknown && fixed.unknown.diastolic
                      ? "not entered"
                      : `${fixed.unknown.systolic ? "?" : baseline.systolicBp}/${fixed.unknown.diastolic ? "?" : baseline.diastolicBp} mmHg`
                  }
                  warnings={leverWarnings("blood_pressure")}
                  crossings={crossingsFor("blood_pressure")}
                >
                  <Track
                    label="Bottom number (diastolic)"
                    value={scenario.diastolicBp}
                    min={LIMITS.diastolic.min}
                    max={Math.max(LIMITS.diastolic.max, baseline.diastolicBp)}
                    unit="mmHg"
                    goal={{ value: bpTarget.diastolic, label: `Goal: below ${bpTarget.diastolic}` }}
                    milestone={{ value: CARD_CUT_OFFS.diastolic, label: `Score milestone: ${CARD_CUT_OFFS.diastolic}` }}
                    unsafe={bpUnsafe}
                    display={(value) => (diastolicUnknown ? "Not entered" : `${value} mmHg`)}
                    onChange={setDiastolic}
                  />
                  <Track
                    label="Top number (systolic)"
                    value={scenario.systolicBp}
                    min={LIMITS.systolic.min}
                    max={Math.max(LIMITS.systolic.max, baseline.systolicBp)}
                    unit="mmHg"
                    goal={{ value: bpTarget.systolic, label: `Goal: below ${bpTarget.systolic}` }}
                    unsafe={bpUnsafe}
                    display={(value) => (systolicUnknown ? "Not entered" : `${value} mmHg`)}
                    onChange={setSystolic}
                  />
                  <p className="text-xs leading-5 text-slate-500">
                    Target {bpTarget.label} mmHg. {bpTarget.source} The score uses only the bottom number (100 or more counts);
                    the top number is shown for your target and the safety checks.
                  </p>
                  {fixed.unknown.diastolic ? (
                    <p className="text-xs leading-5 text-amber-700">
                      No bottom number was saved, so the score counts it as below 100 until you move the slider.
                    </p>
                  ) : null}
                  {!fixed.unknown.diastolic && baseline.diastolicBp >= CARD_CUT_OFFS.diastolic ? (
                    <p className="text-xs font-semibold leading-5 text-slate-700">
                      A bottom number of 100 or more is stage 2 blood pressure: lowering it is done with your doctor, usually with treatment.
                    </p>
                  ) : null}
                </ControlCard>

                <ControlCard
                  icon={Stethoscope}
                  label="Cholesterol"
                  status={lineStatus("cholesterol")}
                  changed={isChanged("cholesterolMgdl", "cholesterol")}
                  was={baseline.cholesterolMgdl !== null ? `${baseline.cholesterolMgdl} mg/dL` : CATEGORY_LABELS[baseline.cholesterol]}
                  warnings={leverWarnings("cholesterol")}
                  crossings={crossingsFor("cholesterol")}
                >
                  {scenario.cholesterolMgdl !== null && baseline.cholesterolMgdl !== null ? (
                    <Track
                      label="Total cholesterol"
                      value={scenario.cholesterolMgdl}
                      min={Math.min(LIMITS.cholesterol.min, baseline.cholesterolMgdl)}
                      max={Math.max(LIMITS.cholesterol.max, baseline.cholesterolMgdl)}
                      unit="mg/dL"
                      milestone={{ value: CARD_CUT_OFFS.cholesterol, label: `Score milestone: ${CARD_CUT_OFFS.cholesterol}` }}
                      display={(value) => `${value} mg/dL (${(value / 38.67).toFixed(1)} mmol/L)`}
                      onChange={(value) => update("cholesterolMgdl", value)}
                    />
                  ) : (
                    <Segmented
                      label="Cholesterol"
                      value={scenario.cholesterol}
                      options={categoryOptions(baseline.cholesterol)}
                      onChange={(value) => update("cholesterol", value)}
                    />
                  )}
                  <p className="text-xs leading-5 text-slate-500">
                    The score counts total cholesterol of 200 mg/dL (5.2 mmol/L) or more. Your doctor may set a target based on
                    your other risks.
                  </p>
                </ControlCard>

                <ControlCard
                  icon={Droplets}
                  label="Blood sugar"
                  status={lineStatus("glucose")}
                  changed={isChanged("glucose")}
                  was={CATEGORY_LABELS[baseline.glucose]}
                  warnings={leverWarnings("glucose")}
                >
                  {diabetesDiagnosed ? (
                    <p className="rounded-xl bg-slate-50 px-3 py-2 text-sm leading-6 text-slate-600">
                      You have diagnosed diabetes, so blood sugar is managed with your doctor rather than changed here. The best
                      achievable estimate assumes it is brought below the diabetes range with your doctor.
                    </p>
                  ) : (
                    <>
                      <Segmented
                        label="Blood sugar"
                        value={scenario.glucose}
                        options={categoryOptions(baseline.glucose)}
                        onChange={(value) => update("glucose", value)}
                      />
                      <p className="text-xs leading-5 text-slate-500">
                        The score only counts "well above normal" (the diabetes range, 126 mg/dL or 7.0 mmol/L or more on a casual
                        reading). Talk to your doctor about any high reading.
                      </p>
                    </>
                  )}
                </ControlCard>
              </Card>

              <GuidanceCards relevant={relevantGuidance} />
            </div>

            <Card className="self-start p-6 xl:sticky xl:top-6">
              {error && !result ? <div className="rounded-2xl border border-red-100 bg-red-50 p-4 text-sm text-red-700">{error}</div> : null}
              {!result && !error ? (
                <div className="flex h-40 items-center justify-center text-slate-400">
                  <Loader2 aria-label="Scoring" className="h-6 w-6 animate-spin" />
                </div>
              ) : null}

              {result ? (
                <div className="grid gap-5">
                  {error ? <p className="rounded-2xl border border-red-100 bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p> : null}
                  <RiskHero result={result} hasChanges={hasChanges} isScoring={isScoring} generalWarnings={generalWarnings} />

                  {warnings.some((warning) => warning.severity === "danger") ? (
                    <p className="rounded-2xl border border-red-200 bg-red-50 px-3 py-2 text-sm font-semibold text-red-800">
                      Some numbers in this scenario are outside a safe range, so this is not a target to aim for.
                    </p>
                  ) : null}

                  <div className={`transition-opacity ${isScoring ? "opacity-60" : ""}`}>
                    <WhereToStart
                      changes={result.changes}
                      baseline={baseline}
                      scenario={scenario}
                      usesWeightKg={usesWeightKg}
                      baselinePercentage={result.baseline.risk_percentage}
                    />
                  </div>

                  <div className="grid gap-2 sm:grid-cols-[1fr_auto] sm:items-start">
                    <SaveScenario
                      key={JSON.stringify(scenario)}
                      disabled={!hasChanges || isScoring}
                      isFull={saved.isFull}
                      defaultName={defaultScenarioName(result, baseline, scenario, usesWeightKg, saved.scenarios.length)}
                      onSave={(name) => saved.save(name, assessment.assessment_id, scenario, result)}
                      onOpenCompare={() => setTab("compare")}
                    />
                    <Button variant="ghost" aria-expanded={showDetails} onClick={() => setShowDetails((open) => !open)}>
                      {showDetails ? "Hide details" : "Show details"}
                      <ChevronDown aria-hidden="true" className={`h-4 w-4 transition ${showDetails ? "rotate-180" : ""}`} />
                    </Button>
                  </div>
                  <p className="text-xs leading-5 text-slate-500">Questions? Ask the virtual assistant, which can see this scenario.</p>
                </div>
              ) : null}
            </Card>
          </div>

          {result && showDetails ? (
            <div className={`grid gap-6 transition-opacity xl:grid-cols-2 ${isScoring ? "opacity-60" : ""}`}>
              <Card className="grid content-start gap-4 p-6">
                <CardHeader title="Out of 100 people" subtitle="People with these values, over the next 10 years." />
                <RiskIconArray current={result.baseline.risk_percentage} projected={result.scenario.risk_percentage} category={result.scenario.risk_category} />
              </Card>

              <Card className="grid content-start gap-4 p-6">
                <CardHeader title="Score lines" subtitle="Which of the score's rules apply now and in this scenario." />
                <CardLinesTable result={result} />
              </Card>

              {result.pathway.length ? (
                <Card className="grid content-start gap-4 p-6 xl:col-span-2">
                  <CardHeader
                    title="Step by step"
                    subtitle="Your changes added one at a time, in the 'where to start' order. Each bar is re-scored with the earlier changes included."
                  />
                  <PathwayChart baseline={result.baseline} scenario={result.scenario} pathway={result.pathway} />
                </Card>
              ) : null}

              <div className="xl:col-span-2">
                <MethodNote result={result} />
              </div>
            </div>
          ) : null}

          {result ? <MobileResultBar result={result} hasChanges={hasChanges} isScoring={isScoring} /> : null}
        </>
      )}
    </section>
  );
}

function PageIntro() {
  return (
    <div className="max-w-3xl">
      <p className="text-sm font-semibold text-cyan-700">What-if simulator</p>
      <h2 className="mt-2 text-3xl font-bold tracking-tight text-slate-950 md:text-4xl">See what you can change</h2>
      <p className="mt-4 text-base leading-7 text-slate-600">
        Try changes to your health numbers and see how your estimated 10-year chance of a heart attack or stroke could change. It
        uses the same score as your Risk Explorer. It supports planning; it is not a prediction of what will happen.
      </p>
    </div>
  );
}

function TabButton({ active, onClick, children }: { active: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      onClick={onClick}
      className={`h-9 rounded-xl px-4 text-sm font-semibold transition ${active ? "bg-white text-cyan-700 shadow-sm" : "text-slate-500 hover:text-slate-800"}`}
    >
      {children}
    </button>
  );
}

function SaveScenario({
  disabled,
  isFull,
  defaultName,
  onSave,
  onOpenCompare,
}: {
  disabled: boolean;
  isFull: boolean;
  defaultName: string;
  onSave: (name: string) => void;
  onOpenCompare: () => void;
}) {
  const [isNaming, setIsNaming] = useState(false);
  const [name, setName] = useState(defaultName);
  const [justSaved, setJustSaved] = useState(false);

  if (justSaved) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
        <span className="flex items-center gap-2 font-semibold">
          <Check aria-hidden="true" className="h-4 w-4" />
          Scenario saved
        </span>
        <Button variant="secondary" onClick={onOpenCompare}>Compare scenarios</Button>
      </div>
    );
  }

  if (isNaming) {
    return (
      <form
        className="grid gap-2 rounded-2xl border border-slate-200 bg-white p-3"
        onSubmit={(event) => {
          event.preventDefault();
          onSave(name.trim() || defaultName);
          setJustSaved(true);
        }}
      >
        <label className="grid gap-1 text-sm font-semibold text-slate-700">
          Scenario name
          <input className="form-input" value={name} maxLength={60} autoFocus onChange={(event) => setName(event.target.value)} />
        </label>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={() => setIsNaming(false)}>Cancel</Button>
          <Button type="submit">Save</Button>
        </div>
      </form>
    );
  }

  return (
    <div className="grid gap-1.5">
      <Button variant="secondary" disabled={disabled || isFull} onClick={() => setIsNaming(true)}>
        <Bookmark aria-hidden="true" className="h-4 w-4" />
        Save scenario
      </Button>
      {isFull ? <p className="text-xs text-slate-500">You can keep up to {MAX_SAVED_SCENARIOS} scenarios. Delete one in Compare to save another.</p> : null}
    </div>
  );
}

function CardLinesTable({ result }: { result: SimulationResult }) {
  return (
    <table className="w-full text-left text-sm">
      <thead className="text-xs text-slate-500">
        <tr>
          <th className="pb-2 font-semibold">Rule</th>
          <th className="pb-2 font-semibold">Now</th>
          <th className="pb-2 font-semibold">Scenario</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-slate-100">
        {result.card_lines.map((line) => (
          <tr key={`${line.field}-${line.threshold}`} className={line.modifiable ? "" : "text-slate-400"}>
            <td className="py-2 pr-3">
              {line.label}
              {line.modifiable ? null : <span className="ml-1 text-xs">(fixed)</span>}
            </td>
            <td className="py-2 pr-3">{line.baseline_applies ? "Applies" : "—"}</td>
            <td className={`py-2 ${line.baseline_applies !== line.scenario_applies ? "font-semibold text-cyan-800" : ""}`}>
              {line.scenario_applies ? "Applies" : "—"}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function MethodNote({ result }: { result: SimulationResult }) {
  const moderate = Math.round((result.risk_thresholds.moderate ?? 0.1) * 100);
  const high = Math.round((result.risk_thresholds.high ?? 0.2) * 100);
  return (
    <details className="rounded-2xl border border-slate-200 bg-white p-4 text-sm leading-6 text-slate-600">
      <summary className="cursor-pointer font-semibold text-slate-900">How this is calculated</summary>
      <ul className="mt-2 grid list-disc gap-1 pl-5">
        <li>
          {result.model_name ?? "Points-based score"}, learned from the Framingham Heart Study teaching dataset (about 3,700 adults)
          to estimate the 10-year chance of a heart attack, death from heart disease, or stroke. The same score is used by your
          Risk Explorer.
        </li>
        <li>Each rule adds points when it applies; the total points give the estimate. Your current values and the scenario are scored the same way.</li>
        <li>Only five rules can change here: smoking 10+ a day, bottom blood pressure 100+, BMI 25+, total cholesterol 200+ and blood sugar in the diabetes range.</li>
        <li>Because the score uses cut-offs, a change only moves the number when it crosses one. Real risk changes more gradually.</li>
        <li>"Best achievable" sets every changeable rule below its cut-off and keeps your age, sex and diagnoses.</li>
        <li>
          Risk bands: low below {moderate}%, moderate from {moderate}%, high from {high}%. In the high band the score tends to
          overestimate (about 34% predicted vs 24% observed on test data).
        </li>
        <li>Lifestyle habits such as diet, salt, alcohol, activity, sleep and stress are not in this score; see "How to reach your targets".</li>
        <li>Safety warnings use common screening cut-offs and are not medical advice.</li>
      </ul>
    </details>
  );
}

function buildPresets(baseline: ScenarioInputs, fixed: FixedInputs, bpTarget: ReturnType<typeof bpTargetFor>): Preset[] {
  const presets: Preset[] = [];

  if (baseline.smoking && fixed.cigarettesPerDay === "10_or_more") {
    presets.push({
      id: "smoking",
      title: "Stop smoking",
      desc: "See the estimated effect of becoming smoke-free. mQuit services can help.",
      fields: ["smoking"],
      apply: (current) => ({ ...current, smoking: false }),
    });
  }
  if (!fixed.unknown.diastolic && baseline.diastolicBp >= CARD_CUT_OFFS.diastolic) {
    presets.push({
      id: "bp",
      title: `Blood pressure to ${bpTarget.label}, with your doctor`,
      desc: "A bottom number of 100 or more is stage 2 blood pressure, which is usually lowered with your doctor's treatment.",
      fields: ["systolicBp", "diastolicBp"],
      apply: (current) => ({
        ...current,
        systolicBp: Math.min(baseline.systolicBp, bpTarget.systolic - 1),
        diastolicBp: Math.min(baseline.diastolicBp, bpTarget.diastolic - 1),
      }),
    });
  }
  if (fixed.heightCm && !fixed.unknown.weight) {
    const bmi = bmiFor(baseline.weightKg, fixed.heightCm);
    if (bmi !== null && bmi >= CARD_CUT_OFFS.bmi) {
      const target = Math.floor(weightForBmi(CARD_CUT_OFFS.bmi - 0.1, fixed.heightCm));
      presets.push({
        id: "weight",
        title: `Reach ${target} kg (BMI below ${CARD_CUT_OFFS.bmi})`,
        desc: `About ${Math.round(baseline.weightKg - target)} kg less. Your longer-term goal is BMI below ${BMI_GOAL}.`,
        fields: ["weightKg"],
        apply: (current) => ({ ...current, weightKg: target }),
      });
    }
  } else if (!fixed.heightCm && (baseline.weightCategory === "overweight" || baseline.weightCategory === "obese")) {
    presets.push({
      id: "weight",
      title: "Reach a healthy weight",
      desc: "See the effect of moving to a healthy weight.",
      fields: ["weightCategory"],
      apply: (current) => ({ ...current, weightCategory: "healthy" }),
    });
  }
  if (baseline.cholesterolMgdl !== null && baseline.cholesterolMgdl >= CARD_CUT_OFFS.cholesterol) {
    presets.push({
      id: "cholesterol",
      title: "Cholesterol below 200 mg/dL",
      desc: `From ${baseline.cholesterolMgdl} mg/dL. Diet, activity and, if your doctor advises, medicine can help.`,
      fields: ["cholesterolMgdl"],
      apply: (current) => ({ ...current, cholesterolMgdl: CARD_CUT_OFFS.cholesterol - 1 }),
    });
  } else if (baseline.cholesterolMgdl === null && (baseline.cholesterol === "above_normal" || baseline.cholesterol === "well_above_normal")) {
    presets.push({
      id: "cholesterol",
      title: "Cholesterol to normal",
      desc: `From ${CATEGORY_LABELS[baseline.cholesterol].toLowerCase()} to normal.`,
      fields: ["cholesterol"],
      apply: (current) => ({ ...current, cholesterol: "normal" }),
    });
  }
  if (fixed.diabetesHistory !== "yes" && baseline.glucose === "well_above_normal") {
    presets.push({
      id: "glucose",
      title: "Blood sugar below the diabetes range",
      desc: "A reading in the diabetes range needs a check with your doctor.",
      fields: ["glucose"],
      apply: (current) => ({ ...current, glucose: "above_normal" }),
    });
  }
  return presets;
}

function defaultScenarioName(result: SimulationResult, baseline: ScenarioInputs, scenario: ScenarioInputs, usesWeightKg: boolean, count: number) {
  const ranked = [...result.changes].sort((a, b) => a.rank - b.rank);
  if (!ranked.length) return `Scenario ${count + 1}`;
  const first = actionPhrase(ranked[0].lever, baseline, scenario, usesWeightKg);
  const name = first.charAt(0).toUpperCase() + first.slice(1);
  return ranked.length > 1 ? `${name} + ${ranked.length - 1} more` : name;
}

function categoryOptions(baseline: Category) {
  const options: { value: Category; label: string }[] = [
    { value: "normal", label: CATEGORY_LABELS.normal },
    { value: "above_normal", label: CATEGORY_LABELS.above_normal },
    { value: "well_above_normal", label: CATEGORY_LABELS.well_above_normal },
  ];
  return baseline === "unknown" ? [...options, { value: "unknown" as const, label: CATEGORY_LABELS.unknown }] : options;
}

function weightOptions(baseline: WeightCategory) {
  const options: { value: WeightCategory; label: string }[] = [
    { value: "healthy", label: WEIGHT_LABELS.healthy },
    { value: "overweight", label: WEIGHT_LABELS.overweight },
    { value: "obese", label: WEIGHT_LABELS.obese },
  ];
  return baseline === "unsure" ? [...options, { value: "unsure" as const, label: WEIGHT_LABELS.unsure }] : options;
}

/** Small bar pinned to the bottom on narrow screens so the result stays visible while adjusting. */
function MobileResultBar({ result, hasChanges, isScoring }: { result: SimulationResult; hasChanges: boolean; isScoring: boolean }) {
  return (
    <div className="fixed inset-x-0 bottom-0 z-40 border-t border-slate-200 bg-white/95 py-3 pl-4 pr-20 backdrop-blur xl:hidden">
      <div aria-live="polite" className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
        <span className="text-slate-500">{hasChanges ? "Estimated risk" : "Your estimated risk"}</span>
        <strong className="text-slate-950">
          {hasChanges
            ? `${formatPercent(result.baseline.risk_percentage)} → ${formatPercent(result.scenario.risk_percentage)}`
            : formatPercent(result.baseline.risk_percentage)}
        </strong>
        {/* No changes: the baseline band, never a band left over from an earlier scenario. */}
        <RiskPill level={hasChanges ? result.scenario.risk_category : result.baseline.risk_category} />
        {isScoring ? <Loader2 aria-label="Updating" className="h-4 w-4 animate-spin text-cyan-700" /> : null}
      </div>
    </div>
  );
}
