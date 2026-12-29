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
const PATIENT = '/src/pages/patient';
const { checkInFrom, checkInPayload, checkInProblems, emptyCheckIn } = await vite.ssrLoadModule(`${PATIENT}/assessment/checkIn.ts`);
const { comparisonKey, methodTag, newestKey } = await vite.ssrLoadModule(`${PATIENT}/risk-explorer/comparison.ts`);
const { EstimateCard } = await vite.ssrLoadModule(`${PATIENT}/risk-explorer/EstimateCard.tsx`);
const { ReasonsCard } = await vite.ssrLoadModule(`${PATIENT}/risk-explorer/ReasonsCard.tsx`);
const { CheckInHistory } = await vite.ssrLoadModule(`${PATIENT}/assessment-history/CheckInHistory.tsx`);
const { RiskAssessment } = await vite.ssrLoadModule(`${PATIENT}/assessment/RiskAssessment.tsx`);
const text = (component, props) => renderToStaticMarkup(createElement(component, props)).replace(/<[^>]+>/g, ' ').replace(/&#x27;/g, "'").replace(/&quot;/g, '"').replace(/\s+/g, ' ');

const answered = {
  ...emptyCheckIn(), age: 58, sex: 'male', heightCm: 170, weightKg: 82, systolicBp: 148, diastolicBp: 92, bpMedication: 'no', totalCholesterolMmol: 6,
  hdlMmol: 1.1, glucoseMmol: 5.8, diabetes: 'no', heartDisease: 'no', stroke: 'no', smoking: 'yes', activity: 'no', alcoholIntake: 'no',
};

// ---- the answers

test('nothing is filled in or assumed on a first form', () => {
  const problems = checkInProblems(emptyCheckIn());
  for (const key of ['age', 'sex', 'heightCm', 'weightKg', 'systolicBp', 'diastolicBp', 'totalCholesterolMmol', 'hdlMmol', 'glucoseMmol', 'bpMedication', 'diabetes', 'heartDisease', 'stroke', 'smoking', 'activity', 'alcoholIntake']) {
    assert.ok(problems[key], key);
  }
  assert.deepEqual(checkInProblems(answered), {});
});

test('readings are sent in mg/dL exactly as the clinician form converts them', () => {
  const body = checkInPayload(answered, 'me');
  assert.equal(body.risk_model, 'tehran_network');
  assert.deepEqual([body.total_cholesterol, body.hdl_cholesterol, body.fasting_glucose], [232, 42.5, 104.5]);
  assert.deepEqual([body.diabetes_history, body.bp_medication, body.earlier_heart_disease, body.earlier_stroke, body.activity_level], ['no', 'no', 'no', 'no', 'low']);
  assert.equal('cholesterol_category' in body || 'cigarettes_per_day' in body, false);
});

test('impossible readings, and mg/dL typed as mmol/L, are stopped with a reason', () => {
  const problem = (changes) => checkInProblems({ ...answered, ...changes });
  assert.match(problem({ totalCholesterolMmol: 232 }).totalCholesterolMmol, /2\.1 to 18\.1 mmol\/L/);
  assert.match(problem({ glucoseMmol: 104 }).glucoseMmol, /2\.3 to 27\.7 mmol\/L/);
  assert.match(problem({ hdlMmol: 1.15 }).hdlMmol, /one decimal place/);
  assert.match(problem({ hdlMmol: 6, totalCholesterolMmol: 5 }).hdlMmol, /0\.3 to 5\.1/);
  assert.match(problem({ hdlMmol: 4.9, totalCholesterolMmol: 4.8 }).hdlMmol, /lower than your total cholesterol/);
  assert.match(problem({ diastolicBp: 150 }).diastolicBp, /smaller than the upper number/);
  assert.match(problem({ age: 58.5 }).age, /whole years/);
});

test('a saved reading survives being opened and sent again', () => {
  for (let typed = 2.1; typed <= 18.1; typed = Math.round((typed + 0.1) * 10) / 10) {
    const saved = checkInPayload({ ...answered, totalCholesterolMmol: typed }, 'me').total_cholesterol;
    const opened = checkInFrom({ total_cholesterol: saved, hdl_cholesterol: 42.5, fasting_glucose: 104.5 });
    assert.deepEqual([opened.totalCholesterolMmol, opened.hdlMmol, opened.glucoseMmol], [typed, 1.1, 5.8]);
  }
});

test('an older check-in never fills in a reading or a diagnosis', () => {
  const form = checkInFrom({ age: 58, sex: 1, cholesterol_input_type: 'category', cholesterol_category: 'above_normal', total_cholesterol: null, glucose_category: 'well_above_normal', diabetes_history: 'unsure', smoking_status: 'no' });
  assert.ok([form.totalCholesterolMmol, form.hdlMmol, form.glucoseMmol].every(Number.isNaN));
  assert.deepEqual([form.diabetes, form.bpMedication, form.heartDisease, form.stroke, form.sex, form.smoking], ['', '', '', '', 'male', 'no']);
});

const Plain = ({ children }) => createElement('div', null, children);
const formText = (form, step, more = {}) => text(RiskAssessment, { form, step, setStep() {}, updateField() {}, onComplete() {}, questions: 'tehran_network', Notice: Plain, SectionTitle: Plain, ...more });

test('the form asks for exact readings, and the review shows them', () => {
  const numbers = formText(answered, 1);
  assert.match(numbers, /Total cholesterol.*HDL cholesterol.*Fasting blood glucose/);
  assert.doesNotMatch(numbers, /Not sure|Above normal|mg\/dL \)/);
  const history = formText(answered, 2);
  assert.match(history, /blood pressure medicine/i); assert.match(history, /diabetes/i); assert.match(history, /heart disease/i); assert.match(history, /stroke/i);
  assert.doesNotMatch(history, /cigarettes a day/);
  const review = formText(answered, 3);
  for (const shown of ['6.0 mmol/L', '1.1 mmol/L', '5.8 mmol/L', '148/92 mmHg', '82 kg']) assert.ok(review.includes(shown), shown);
});

// ---- the result

const model = {
  model_name: 'tehran_network', outcome: '10-year chance', score_applies: true, typical_risk: 0.15, alerts: [],
  factors: [
    { key: 'smoking', label: 'Smoking', reading: 'You smoke', applies: true, weight: 0.08, note: null },
    { key: 'blood_pressure', label: 'Blood pressure', reading: '148/92 mmHg', applies: true, weight: 0.03, note: null },
    { key: 'glucose', label: 'Blood sugar', reading: '5.8 mmol/L', applies: false, weight: -0.006, note: 'This is common at your age, so it is still at or above 5.6 mmol/L.' },
    { key: 'hdl', label: 'HDL ("good") cholesterol', reading: '1.6 mmol/L', applies: false, weight: -0.01, note: null },
  ],
};
const item = (more = {}) => ({ assessment_id: 'a', created_at: '2026-12-30T01:00:00Z', risk_score: 0.2741, risk_category: 'high', confidence_level: 'high', prediction_method: 'tehran_network', score_card_version: null, age: 58, sex: 1, explanation: { risk_model: model }, ...more });

test('the result shows the estimate, and reasons against a typical person', () => {
  const shown = text(EstimateCard, { item: item(), model });
  assert.match(shown, /27%/); assert.match(shown, /High risk/); assert.match(shown, /27 in 100/); assert.match(shown, /not a medical diagnosis/);
  const reasons = text(ReasonsCard, { item: item(), model });
  assert.match(reasons, /typical man of 58.*15%/); assert.ok(reasons.indexOf('Smoking') < reasons.indexOf('Blood pressure'));
  assert.match(reasons, /still at or above 5\.6/); assert.match(reasons, /not been tested on people in Malaysia/);
});

const reasonsHtml = (factors) => renderToStaticMarkup(createElement(ReasonsCard, { item: item(), model: { ...model, factors } }));
test('a reading that adds little is not ticked as good; not smoking is', () => {
  const small = { key: 'cholesterol', label: 'Total cholesterol', reading: '5.1 mmol/L', applies: false, weight: 0.004, note: null };
  const html = reasonsHtml([small, model.factors[3]]);
  assert.match(html, /5\.1 mmol\/L/); assert.match(html, /1\.6 mmol\/L/); assert.doesNotMatch(html, /emerald/);
  assert.match(html, /Other factors considered/); assert.match(html, /No individual factor stands out/);
  assert.match(reasonsHtml([{ key: 'smoking', label: 'Smoking', reading: "You don't smoke", applies: false, weight: -0.01, note: null }]), /emerald/);
});

test('the groups change at exactly 10% and 20%', () => {
  const shows = (risk_score, risk_category) => /Your estimate sits/.test(renderToStaticMarkup(createElement(EstimateCard, { item: item({ risk_score, risk_category }), model })));
  for (const [risk, level] of [[0.0999, 'low'], [0.1, 'moderate'], [0.1999, 'moderate'], [0.2, 'high']]) {
    for (const other of ['low', 'moderate', 'high']) assert.equal(shows(risk, other), other === level, `${risk} ${other}`);
  }
});

test('without a percentage there is no number at all', () => {
  for (const [risk_category, label] of [['high', /High risk/], [null, /Not enough data/]]) {
    const none = { ...model, score_applies: false, typical_risk: null, factors: [], alerts: [{ code: 'x', severity: 'warning', title: 'Why', message: 'Because of this.' }] };
    const shown = text(EstimateCard, { item: item({ risk_score: null, risk_category }), model: none });
    assert.match(shown, label); assert.match(shown, /Because of this\./); assert.doesNotMatch(shown, /\d%|NaN|null| in 100/);
    const list = text(CheckInHistory, { items: [item({ risk_score: null, risk_category })], onView() {}, onDelete() {} });
    assert.doesNotMatch(list, /0%|NaN|Pending/); assert.match(list, label);
  }
});

test('when a rule sets the category, the bar does not contradict it', () => {
  const alerts = [{ code: 'diabetes', severity: 'warning', title: 'High because of diabetes', message: 'Guidance.' }];
  const html = renderToStaticMarkup(createElement(EstimateCard, { item: item({ risk_score: 0.12 }), model: { ...model, alerts } }));
  assert.match(html, /12%/); assert.match(html, /High risk/); assert.doesNotMatch(html, /Your estimate sits/);
});

// ---- history

test('the trend of Tehran results has no coloured groups, which a rule can contradict', () => {
  const low = (id) => item({ assessment_id: id, risk_score: 0.09, risk_category: 'high' });
  assert.doesNotMatch(text(CheckInHistory, { items: [low('a'), low('b'), low('c')], onView() {}, onDelete() {} }), /under 10%/);
  const old = (id) => ({ ...item({ assessment_id: id }), prediction_method: 'fasterrisk_score_card', score_card_version: 'v8' });
  assert.match(text(CheckInHistory, { items: [old('a'), old('b'), old('c')], onView() {}, onDelete() {} }), /under 10%/);
});

test('a retrained model starts a new series, and a deleted result reveals the older one', () => {
  const version = (id, model_version) => item({ assessment_id: id, explanation: { risk_model: { ...model, model_version } } });
  assert.notEqual(comparisonKey(version('a', 'v2')), comparisonKey(version('b', 'v1')));
  const old = { ...item({ assessment_id: 'old' }), prediction_method: 'fasterrisk_score_card', score_card_version: 'v8' };
  assert.equal(methodTag(old, newestKey([version('a', 'v2'), old])), 'Earlier method'); assert.equal(methodTag(old, newestKey([old])), null);
  const none = item({ risk_score: null, explanation: { risk_model: { ...model, model_version: null, score_applies: false } } });
  assert.equal(methodTag(none, newestKey([none, version('a', 'v2')])), null);
});

test('a retake says that the answers are from last time', () => {
  assert.match(formText(answered, 1, { filledIn: true }), /filled in your previous answers/);
  assert.doesNotMatch(formText(answered, 1), /filled in your previous/);
});

test('results from different methods are never compared', () => {
  const old = (id, version = 'cvd10-8rule-2026-12-13') => ({ ...item({ assessment_id: id, risk_score: 0.36 }), prediction_method: 'fasterrisk_score_card', score_card_version: version });
  const items = [item(), item({ assessment_id: 'b', risk_score: 0.31 }), old('c'), old('d')];
  const newest = newestKey(items);
  assert.equal(newest, comparisonKey(items[1])); assert.notEqual(newest, comparisonKey(items[2]));
  assert.equal(methodTag(items[0], newest), null); assert.equal(methodTag(items[2], newest), 'Earlier method');
  const list = text(CheckInHistory, { items, onView() {}, onDelete() {} });
  assert.match(list, /Down from 31%/); assert.doesNotMatch(list, /from 36%/); assert.equal(list.match(/Earlier method/g).length, 2);
  assert.match(text(CheckInHistory, { items: [old('c'), { ...old('d'), risk_score: 0.4 }], onView() {}, onDelete() {} }), /Down from 40%/);
  assert.equal(methodTag(old('e', null), comparisonKey(old('c'))), 'Older score');
});
