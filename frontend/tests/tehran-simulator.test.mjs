import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { createServer } from 'vite';

const vite = await createServer({
  configFile: false,
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
  plugins: [{
    name: 'react-for-tests',
    resolveId: (id) => (id === '/virtual-react.js' ? id : undefined),
    load: (id) => (id === '/virtual-react.js' ? "export { createElement } from 'react'; export { renderToStaticMarkup } from 'react-dom/server';" : undefined),
  }],
});
after(() => vite.close());
const { createElement, renderToStaticMarkup } = await vite.ssrLoadModule('/virtual-react.js');
const FOLDER = '/src/pages/patient/chatbot/what-if';
const { FACTORS, factorSummary, factorsFor, stepFactor } = await vite.ssrLoadModule(`${FOLDER}/factorValues.ts`);
const { absoluteLevers, liveCard, scenarioFor, withLever } = await vite.ssrLoadModule(`${FOLDER}/fineTune.ts`);
const { FactorControls } = await vite.ssrLoadModule(`${FOLDER}/FactorControls.tsx`);
const { InlineControls } = await vite.ssrLoadModule(`${FOLDER}/InlineControls.tsx`);
const { WhatIfCard } = await vite.ssrLoadModule(`${FOLDER}/WhatIfCard.tsx`);
const { resultInsight, worthReaching } = await vite.ssrLoadModule(`${FOLDER}/simulationInsights.ts`);
const { adviceText } = await vite.ssrLoadModule(`${FOLDER}/replyText.ts`);
const { assessmentIntake } = await vite.ssrLoadModule('/src/pages/patient/risk-explorer/bestAchievable.ts');
const show = (component, props) => renderToStaticMarkup(createElement(component, props)).replace(/<[^>]+>/g, ' ').replace(/&#x27;/g, "'").replace(/\s+/g, ' ');

/** 58, smokes, 148/92, 6.0 / 1.1 / 7.2 mmol/L, as the history returns it. */
const saved = {
  assessment_id: 'a-1', prediction_method: 'tehran_network', risk_score: 0.38, risk_category: 'high', confidence_level: null, age: 58, sex: 1, height_cm: 170, weight: 82,
  bp_input_type: 'exact', systolic_bp: 148, diastolic_bp: 92, cholesterol_input_type: 'exact', total_cholesterol: 232, hdl_cholesterol: 42.5, fasting_glucose: 129.7, glucose_category: 'well_above_normal',
  bp_medication: 'no', diabetes_history: 'no', earlier_heart_disease: 'no', earlier_stroke: 'no', smoking_status: 'yes', activity_level: 'low', alcohol_intake: 'no',
};
const baseline = assessmentIntake(saved, 'me');
const none = () => {};

test('a check-in starts the simulator with every answer the model needs', () => {
  assert.equal(baseline.risk_model, 'tehran_network');
  for (const key of ['hdl_cholesterol', 'fasting_glucose', 'bp_medication', 'earlier_heart_disease', 'earlier_stroke']) assert.equal(baseline[key], saved[key]);
  assert.equal('risk_model' in assessmentIntake({ ...saved, prediction_method: 'fasterrisk_score_card' }, 'me'), false);
});

test('only what the model reads can be tried, and weight is not', () => {
  assert.deepEqual(factorsFor(baseline), ['smoking', 'blood_pressure', 'cholesterol', 'glucose']);
  assert.deepEqual(factorsFor({}), FACTORS);
  assert.deepEqual(absoluteLevers({ weight: { delta_kg: -5 }, smoking: { action: 'quit' } }, baseline), { smoking: { action: 'quit' } });
});

test('blood sugar moves by exact readings, and back to the saved one is no change', () => {
  const down = stepFactor(baseline, {}, 'glucose', -1);
  assert.deepEqual(down, { factor: 'glucose', spec: { mgdl: 126.1 } }); // 7.2 -> 7.0 mmol/L
  const levers = withLever({}, 'glucose', down.spec, baseline);
  assert.equal(factorSummary('glucose', baseline, levers).text, '7.2 → 7.0 mmol/L');
  assert.deepEqual(withLever(levers, 'glucose', stepFactor(baseline, levers, 'glucose', 1).spec, baseline), {});
  const scenario = scenarioFor(baseline, { glucose: { mgdl: 124.3 } });
  assert.deepEqual([scenario.fasting_glucose, scenario.glucose_category, baseline.fasting_glucose], [124.3, 'above_normal', 129.7]);
  assert.equal(stepFactor({ ...baseline, fasting_glucose: 41 }, {}, 'glucose', -1), null);
});

test('cholesterol cannot be stepped below HDL', () => {
  assert.equal(stepFactor({ ...baseline, total_cholesterol: 89, hdl_cholesterol: 85 }, {}, 'cholesterol', -1), null);
});

test('diabetes keeps blood sugar with the doctor', () => {
  const diabetic = { ...baseline, diabetes_history: 'yes' };
  assert.equal(factorSummary('glucose', diabetic, {}).editable, false);
  assert.deepEqual(absoluteLevers({ glucose: { mgdl: 99 } }, diabetic), {});
});

test('the controls say what counts and promise no cut-off', () => {
  const controls = show(FactorControls, { factors: factorsFor(baseline), baseline, levers: {}, setLever: none });
  assert.match(controls, /7\.2 mmol\/L/); assert.match(controls, /Only the top number moves this estimate/);
  assert.doesNotMatch(controls, /milestone|10 or more a day|Diabetes range/);
  assert.match(show(InlineControls, { factors: ['glucose'], baseline, levers: {}, setLever: none }), /7\.2 mmol\/L/);
});

test('the result page offers only changes that fit the readings', async () => {
  const { changesToTry } = await vite.ssrLoadModule('/src/pages/patient/risk-explorer/TryChangesCard.tsx');
  assert.deepEqual(changesToTry(saved).map((chip) => chip.label), ['Quit smoking', 'Reach my BP target (below 140/90)', 'Cholesterol below 5.2 mmol/L', 'Blood sugar in the normal range']);
  assert.deepEqual(changesToTry({ ...saved, smoking_status: 'no', systolic_bp: 120, total_cholesterol: 180, diabetes_history: 'yes' }), []);
});

const point = (risk_percentage, risk_category) => ({ risk_score: risk_percentage / 100, risk_percentage, risk_category });
const change = (lever, from_value, to_value, alone, effect, rank = 1) => ({ lever, label: lever, from_value, to_value, risk_score_alone: alone, effect, rank, small_crossing: false });
const answer = (scenario, changes, more = {}) => ({
  card_version: 'v', prediction_source: 'tehran_network', baseline: point(38, 'high'), scenario, best_achievable: null, changes, small_crossings: [], safety_warnings: [], disclaimer: 'Model estimates only.', ...more,
});
const cardOf = (result, levers) => liveCard(result, { assessment_id: 'a-1', assessed_at: '2026-12-30T01:00:00' }, levers, baseline);
const quit = cardOf(answer(point(27, 'high'), [change('smoking', 'smoker', 'non-smoker', 0.27, -1)]), { smoking: { action: 'quit' } });
const turn = { status: 'card', assessment_id: 'a-1', chips: [], unscored: ['weight'], salt_substitute: false, notes: [] };
const cardProps = { turn, isLatest: true, isCurrent: true, cleared: false, busy: false, pendingChip: null, onChip: none, onReset: none, onCompare: none, onAdjust: none, onOpenSimulator: none };

test('the card names the chance, claims no best result and no measured caveat', () => {
  assert.deepEqual([quit.method, quit.best_label, quit.best_percentage, quit.high_band_caveat, quit.with_your_doctor], ['tehran_network', null, null, false, []]);
  const shown = show(WhatIfCard, { ...cardProps, whatIf: quit });
  assert.match(shown, /chance of heart disease or a stroke/); assert.match(shown, /38%/); assert.match(shown, /27%/);
  assert.match(shown, /Weight isn't part of this estimate/); assert.doesNotMatch(shown, /null|heart attack or stroke|points for/);
});

test('reasons talk about blood pressure, not its bottom number, and never about steps', () => {
  const both = cardOf(answer(point(24, 'high'), [change('smoking', 'smoker', 'non-smoker', 0.27, -1), change('blood_pressure', '148/92 mmHg', '130/92 mmHg', 0.33, -1, 2)]), { smoking: { action: 'quit' }, blood_pressure: { systolic: 130, diastolic: 92 } });
  assert.match(resultInsight(both), /Quitting smoking makes the biggest difference/);
  const still = cardOf(answer(point(38, 'high'), [change('blood_pressure', '148/92 mmHg', '148/80 mmHg', 0.38, 0)]), { blood_pressure: { systolic: 148, diastolic: 80 } });
  assert.doesNotMatch(resultInsight(still), /steps/); assert.equal(worthReaching(still), true);
  const mixed = cardOf(answer(point(36, 'high'), [change('blood_pressure', '148/92 mmHg', '130/92 mmHg', 0.33, -1), change('cholesterol', '6.0 mmol/L', '7.0 mmol/L', 0.41, 1, 2)]), { blood_pressure: { systolic: 130, diastolic: 92 }, cholesterol: { mgdl: 271 } });
  assert.match(resultInsight(mixed), /Changing your blood pressure lowers/); assert.equal(worthReaching(mixed), false);
});

test('a chat reply is not repeated next to its card', () => {
  const reply = 'With these changes, your estimated 10-year chance of heart disease or a stroke would be about 27%, compared with 38% from your check-in on 30 Dec 2026 (11 percentage points lower). This is a model estimate, not a diagnosis.\n\nSet a quit date.';
  assert.equal(adviceText(reply, quit), 'Set a quit date.');
});
