// The Tehran model on the clinician pages: its two extra inputs, its own wording, and patients who get no percentage.
import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { createServer } from 'vite';

// Use Vite's TS loader, without opening a port or starting the web app.
const vite = await createServer({
  configFile: false,
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
});
after(() => vite.close());
const load = (path) => vite.ssrLoadModule(`/src/pages/${path}`);
const { studyOf, driversOf } = await load('domain-expert/studies.ts');
const { modelLabels, navMeta } = await load('domain-expert/constants.ts');
const { explanationMatches } = await load('domain-expert/explanations.ts');
const { buildEffects } = await load('domain-expert/effects.ts');
const { riskDisplay } = await load('domain-expert/safety.ts');
const { hdlProblem } = await load('domain-expert/utils.ts');
const { ClinicalReview } = await load('domain-expert/components/ClinicalReview.tsx');
const { ExplanationComparison } = await load('domain-expert/components/ExplanationComparison.tsx');
const { QuickAssessmentForm } = await load('domain-expert/components/QuickAssessmentForm.tsx');
const { AssessmentFields } = await load('domain-expert/components/AssessmentForm.tsx');
const { PatientPage } = await load('domain-expert/components/PatientPage.tsx');
const { NewPatientForm } = await load('domain-expert/components/Patients.tsx');
const { FormStatus, RiskPill } = await load('domain-expert/components/Shared.tsx');
const { SinceLastVisit } = await load('domain-expert/pages/PatientDetailPage.tsx');
const { DriftContent } = await load('admin/components/Drift.tsx');
const { driftSummary } = await load('admin/summaries.ts');

const render = (component, props) => renderToStaticMarkup(createElement(component, props));
// Pages with links need a router around them.
const renderPage = (component, props) => renderToStaticMarkup(createElement(MemoryRouter, null, createElement(component, props)));
const text = (html) => html.replace(/<[^>]+>/g, ' ').replace(/&#x27;/g, "'").replace(/\s+/g, ' ');

// A made-up patient.
const inputs = {
  sex: 1, age: 58, current_smoker: 1, cigs_per_day: 15, bp_meds: 1, prevalent_stroke: 0, prevalent_chd: 0, prevalent_hyp: 1, diabetes: 0,
  tot_chol: 247.5, hdl: 34.8, sys_bp: 148, dia_bp: 92, bmi: 28.4, heart_rate: 60, glucose: 92,
};
const rows = (values) => studyOf('tehran_network').inputs.map((feature) => ({ feature, value: values[feature] ?? 0 }));
const xai = {
  shap: { base_value: 0.17, final_value: 0.297, contributions: rows({ age: 0.03, sex: 0.02, sys_bp: 0.03, bp_meds: 0.01, current_smoker: 0.02, tot_chol: 0.01, hdl: 0.017, earlier_disease: -0.01 }) },
  lime: { contributions: rows({ sys_bp: 0.05, hdl: 0.02, current_smoker: 0.03, tot_chol: 0.01 }) },
  summary: [],
};
// What server-api says each model needs. The first list is the Tehran model's.
const asked = ['sex', 'age', 'current_smoker', 'bp_meds', 'prevalent_stroke', 'prevalent_chd', 'diabetes', 'tot_chol', 'hdl', 'sys_bp', 'dia_bp', 'glucose'];
const askedByFramingham = [...asked.filter((key) => key !== 'hdl'), 'cigs_per_day', 'prevalent_hyp', 'bmi', 'heart_rate'];
const onlyFramingham = /Cigarettes per day|Hypertension|Height|Weight|BMI|[Hh]eart rate/;
const effects = (values) => Object.entries(values).map(([factor, value]) => ({ factor, value }));
const context = {
  available: true, reason: null,
  peers: { count: 210, typical_risk: 0.2, effects: effects({ blood_pressure: 0.04, smoking: 0.025, hdl: 0.015, cholesterol: 0.012, glucose: 0.005 }) },
  model_range: null,
  track_record: { low: 0.25, high: 0.35, people: 240, events: 70 },
};
const missing = { available: false, reason: 'age_outside_study', peers: null, model_range: null, track_record: null };
const assessment = {
  outcome: 'cvd_10y', result_id: 'r', request_id: 'q', model_name: 'tehran_network', risk_score: 0.297, risk_level: 'high',
  predicted_class: 1, explanation: [], xai, assessed_at: '2026-12-28T03:00:00Z', patient_case_id: null, input_features: inputs, input_sources: {},
  patient: null, reviews: [], my_review: null, safety: { score_applies: true, risk_category: 'high', alerts: [] },
};
const page = (change = {}, props = {}) => render(ClinicalReview, {
  clinicianId: 'c', assessment: { ...assessment, ...change }, context, onAssessmentChange() {}, ...props,
});
const beforeDetails = (html) => html.slice(0, html.indexOf('<details'));

test('the Tehran model asks its own ten questions', () => {
  assert.equal(modelLabels.tehran_network, 'Tehran Model');
  assert.equal(studyOf('tehran_network').inputs.length, 10);
  assert.equal(studyOf('logistic_regression').inputs.length, 14);
  assert.equal(studyOf('fasterrisk'), studyOf('xgboost'));
  // The study's single question is two in the app, and a clinician can doubt either answer.
  assert.deepEqual(driversOf('tehran_network').filter((key) => /prevalent/.test(key)), ['prevalent_chd', 'prevalent_stroke']);
  assert.ok(!driversOf('tehran_network').includes('bmi') && !driversOf('logistic_regression').includes('hdl'));
});

test('an explanation is checked against the inputs of its own model', () => {
  assert.ok(explanationMatches(xai, 0.297, 'tehran_network'));
  assert.equal(explanationMatches(xai, 0.297, 'logistic_regression'), false);
});

test('the quick form asks for HDL and earlier heart disease', () => {
  const html = render(QuickAssessmentForm, { clinicianId: 'c', inputs: asked, onCompleted() {}, onCancel() {} });
  assert.match(html, /HDL cholesterol/);
  assert.match(html, /Earlier heart disease/);
});

const quickForm = (inputs) => render(QuickAssessmentForm, { clinicianId: 'c', inputs, onCompleted() {}, onCancel() {} });
const prefillOf = (keys) => ({
  patient_case_id: 'p', missing: keys, stale: [], ready: false,
  fields: Object.fromEntries(keys.map((key) => [key, { value: null, source: null, recorded_at: null, days_old: null, stale: false }])),
});
const patientForm = (keys) => render(AssessmentFields, { clinicianId: 'c', patientCaseId: 'p', prefill: prefillOf(keys), onCompleted() {}, onCancel() {} });

test('both forms ask only for what the Tehran model needs', () => {
  for (const html of [quickForm(asked), patientForm(asked)]) {
    assert.doesNotMatch(text(html), onlyFramingham);
    assert.match(html, /Diastolic BP/); // for the very high blood pressure warning
    assert.equal(html.match(/<(input|select)[^>]*(type="(number|date)"|<select|class="mt-2 min-h-12)/g).length, 12);
  }
});

test('when a Framingham model is the default, both forms ask for its inputs instead', () => {
  for (const html of [quickForm(askedByFramingham), patientForm(askedByFramingham)]) {
    for (const label of ['Cigarettes per day', 'Hypertension', 'Height', 'Weight', 'BMI', 'Resting heart rate']) assert.match(html, new RegExp(label));
    assert.doesNotMatch(html, /HDL/);
  }
});

test('a new patient record asks for the history the Tehran model reads', () => {
  const html = text(render(NewPatientForm, { clinicianId: 'c', onCreated() {}, onCancel() {} }));
  assert.match(html, /Current smoker/);
  assert.match(html, /Earlier heart disease/);
  assert.doesNotMatch(html, onlyFramingham);
});

test('the patient record shows what is no longer asked only when it was recorded', () => {
  const record = (patient, reading) => text(renderPage(PatientPage, {
    detail: {
      patient: { patient_case_id: 'p', patient_reference_id: 'P-1', case_status: 'active', ...patient }, assessments: [],
      measurements: [{ measurement_id: 'm', measured_at: '2026-12-01', source: 'clinician', sys_bp: 148, dia_bp: 92, ...reading }],
    },
  }));
  assert.doesNotMatch(record({ current_smoker: 1 }, {}), onlyFramingham);
  const older = record({ current_smoker: 1, cigs_per_day: 15, prevalent_hyp: 0 }, { bmi: 28.4 });
  assert.match(older, /Cigarettes per day 15/);
  assert.match(older, /Hypertension No/);
  assert.match(older, /BMI.*28\.4/);
  assert.doesNotMatch(older, /heart rate/i);
});

test('the result lists the readings that were asked for, with no blanks', () => {
  const input_features = Object.fromEntries(asked.map((key) => [key, inputs[key]]));
  const html = text(page({ input_features }));
  assert.doesNotMatch(html, onlyFramingham);
  assert.match(html, /Diastolic BP 92 mmHg/);
});

test('an old reading is a caution only when the estimate used it', () => {
  const old = { source: 'clinician', recorded_at: null, stale: true };
  const main = (change) => text(beforeDetails(page(change)));
  assert.match(main({ input_sources: { bmi: old, dia_bp: old, tot_chol: old } }), /Out-of-date readings were used: total cholesterol, diastolic BP\./);
  assert.doesNotMatch(main({ input_sources: { bmi: old, heart_rate: old } }), /Out-of-date/);
});

test('HDL is part of total cholesterol, so it can never be as high', () => {
  assert.equal(hdlProblem(200, 50), null);
  assert.equal(hdlProblem(null, 50), null);
  assert.equal(hdlProblem(200, undefined), null);
  assert.match(hdlProblem(100, 100), /lower than total cholesterol/);
});

test('the form says it is ready only when nothing is missing or wrong', () => {
  const says = (missing, toCorrect) => text(render(FormStatus, { missing, toCorrect }));
  assert.match(says([], []), /Ready/);
  assert.match(says([], ['HDL cholesterol']), /Check: HDL cholesterol/);
  assert.doesNotMatch(says([], ['HDL cholesterol']), /Ready/);
  assert.match(says(['Age'], ['HDL cholesterol']), /Missing: Age.*Check: HDL cholesterol/);
  assert.doesNotMatch(says(['Age'], []), /Ready|Check/);
});

test('each reason shows only the readings the Tehran model uses', () => {
  const readings = Object.fromEntries(buildEffects(assessment, context).rows.map((row) => [row.label, row.reading]));
  assert.deepEqual(readings, {
    'Blood pressure': '148 mmHg systolic, on medication',
    Smoking: 'Smokes',
    'HDL cholesterol': '0.9 mmol/L',
    'Total cholesterol': '6.4 mmol/L',
    Glucose: '5.1 mmol/L',
  });
});

test('without people of the same age, the saved explanation still adds up and leaves out unused readings', () => {
  const result = buildEffects(assessment, missing);
  const shown = result.rows.map((row) => row.label).join(', ');
  assert.match(shown, /Earlier heart disease or stroke/);
  assert.doesNotMatch(shown, /BMI|heart rate/i);
  assert.ok(Math.abs(result.rows.at(-1).to - 0.297) < 0.0001);
});

test('the result says what this percentage counts', () => {
  const main = text(beforeDetails(page()));
  assert.match(main, /Estimated chance of coronary heart disease, a stroke or death from either within 10 years: about 30 in 100 people/);
  assert.match(main, /70 \(29%\) developed coronary heart disease, had a stroke or died from either within 10 years/);
  assert.doesNotMatch(main, /first heart attack/);
  const framingham = { ...assessment, model_name: 'logistic_regression', xai: null };
  assert.match(text(beforeDetails(page(framingham))), /Estimated chance of a first heart attack or stroke within 10 years/);
});

test('a result shows only the model that made it, in the technical details too', () => {
  const shown = text(page());
  assert.match(shown, /Technical comparison: SHAP and LIME/);
  assert.doesNotMatch(shown, /Logistic Regression|Random Forest|XGBoost|Neural Network|models say|Each model's estimate/);
  assert.doesNotMatch(shown, /The study took place in the United States/);
});

const under30 = {
  risk_score: 0.031, risk_level: 'low', input_features: { ...inputs, age: 26 },
  explanation: ["There isn't enough data to estimate 10-year risk under age 30: nobody in the study was younger."],
  safety: {
    score_applies: false, risk_category: null,
    alerts: [{ code: 'not_enough_data', severity: 'info', title: 'Under 30: not enough data for a percentage', message: 'Act on the readings themselves.' }],
  },
};

test('under 30 there is no percentage and no category, only the reason and the readings', () => {
  const html = page(under30);
  assert.match(text(html), /Not enough data/);
  assert.match(text(html), /Under 30: not enough data for a percentage/);
  assert.doesNotMatch(text(html), /\d%|(Low|Moderate|High) risk|Set by guideline|Logistic Regression/);
  assert.doesNotMatch(html, /text-red-700/);
  assert.match(html, /6\.4 mmol\/L/);
  assert.match(html, /Your review/);
  assert.doesNotMatch(html, /by guideline/);
});

test('an under-30 with diabetes is still high risk', () => {
  const safety = { ...under30.safety, risk_category: 'high' };
  assert.match(text(page({ ...under30, safety })), /High risk Set by guideline/);
});

test('list pills never fall back to a hidden estimate', () => {
  assert.deepEqual(riskDisplay('low', 0.031, under30.safety), { level: null, text: 'Not enough data', source: 'not_enough_data' });
  const html = render(RiskPill, { level: 'low', score: 0.031, safety: under30.safety });
  assert.match(html, /Not enough data/);
  assert.doesNotMatch(html, /emerald|green|3%/);
});

test('an age above the study range is pointed out beside the estimate', () => {
  const caution = 'Few people in the study were older than 79, so this estimate is less certain.';
  assert.match(text(beforeDetails(page({ explanation: [caution], input_features: { ...inputs, age: 84 } }, { context: missing }))), /Few people in the study were older than 79/);
});

const { hdl: _hdl, prevalent_chd: _chd, ...olderInputs } = inputs;
const framinghamRows = studyOf('logistic_regression').inputs.map((feature) => ({ feature, value: 0 }));
const older = {
  ...assessment, model_name: 'logistic_regression', input_features: olderInputs, risk_score: 0.2, risk_level: 'high',
  xai: { shap: { base_value: 0.2, final_value: 0.2, contributions: framinghamRows }, lime: { contributions: framinghamRows }, summary: [] },
};

test('an older assessment keeps its own model and explanation, with no blanks for questions that were not asked', () => {
  const html = page(older, { context: missing });
  assert.match(text(html), /Logistic Regression/);
  assert.match(text(html), /Technical comparison: SHAP and LIME/);
  assert.doesNotMatch(text(html), /Tehran|Random Forest|XGBoost|Neural Network/);
  assert.doesNotMatch(html, /HDL cholesterol<\/dt>|Earlier heart disease<\/dt>/);
  assert.match(html, /BMI<\/dt>/);
  assert.match(render(ExplanationComparison, { assessment: older, patientValues: {} }), /Resting heart rate/);
  const current = render(ExplanationComparison, { assessment, patientValues: { earlier_disease: 'No' } });
  assert.match(text(current), /Earlier heart disease or stroke No/);
  assert.doesNotMatch(current, /Resting heart rate/);
});

const visit = (id, model_name, risk_score, more = {}) => ({
  outcome: 'cvd_10y', result_id: id, model_name, risk_score, risk_level: 'high', safety: { score_applies: true, risk_category: 'high', alerts: [] },
  assessed_at: '2026-12-01T03:00:00Z', patient_case_id: 'p', input_features: inputs, review_status: 'unreviewed', ...more,
});

test('visits scored by different models are not compared as if the patient had changed', () => {
  const change = (previous) => text(render(SinceLastVisit, { latest: visit('b', 'tehran_network', 0.3), previous: visit('a', previous, 0.22) }));
  assert.match(change('tehran_network'), /Model estimate \+8\.0 percentage points/);
  assert.match(change('logistic_regression'), /different models/);
  assert.doesNotMatch(change('logistic_regression'), /percentage points/);
});

test('the patient page plots one model at a time and shows labs in mmol/L', () => {
  const measurement = { measurement_id: 'm', measured_at: '2026-12-01', source: 'clinician', sys_bp: 148, dia_bp: 92, tot_chol: 247.5, hdl: 34.8, glucose: 92 };
  const html = text(renderPage(PatientPage, {
    detail: {
      patient: { patient_case_id: 'p', patient_reference_id: 'P-1', case_status: 'active', prevalent_chd: 0 }, measurements: [measurement],
      assessments: [visit('c', 'tehran_network', 0.3), visit('b', 'tehran_network', 0.28), visit('a', 'logistic_regression', 0.22)],
    },
  }));
  assert.match(html, /1 earlier assessment used a different model and is not plotted/);
  assert.match(html, /6\.4 mmol\/L/);
  assert.match(html, /0\.9 mmol\/L/);
  assert.doesNotMatch(html, /247\.5|34\.8/);
  assert.match(html, /Earlier heart disease No/);
});

test('the result credits the study and says where the model has not been tested', () => {
  const html = text(page());
  assert.match(html, /Sardarinia et al\. 2016.*CC BY 4\.0/);
  assert.match(html, /not been tested on patients in Malaysia/);
});

test('the clinician workspace has no Model page', () => {
  assert.deepEqual(Object.values(navMeta).map((item) => item.path), ['/home', '/patients', '/assessments', '/reviews', '/schedule']);
});

test('number fields accept decimals, so Enter runs the assessment', () => {
  // Without this, the browser only allows whole steps from the last value and blocks 8.4 mmol/L when Enter is pressed.
  const form = quickForm(askedByFramingham); // the longest form
  const fields = form.match(/<input[^>]*type="number"[^>]*>/g);
  assert.ok(fields.length >= 9);
  fields.forEach((field) => assert.match(field, /step="any"/));
});

const driftFeature = (feature, label, values) => ({
  feature, label, kind: 'numeric', training_mean: 200, training_min: 80, training_max: 400, current_mean: 247.5,
  outside_training: 0, psi: null, status: 'not_enough_data', distribution: [], ...values,
});

test('the drift page shows labs in mmol/L and says how many assessments were left out', () => {
  const data = {
    model_name: 'tehran_network', left_out: 3, days: 90, ready: false, current_size: 12, training_size: 2244, min_records: 100, psi_moderate: 0.1, psi_significant: 0.25,
    records_outside_training: 0, trend: [], features: [
      driftFeature('tot_chol', 'Total cholesterol'),
      driftFeature('earlier_disease', 'Earlier heart disease or stroke', { kind: 'binary', training_mean: 0.13, training_min: 0, training_max: 1, current_mean: 0, distribution: [{ label: 'No' }, { label: 'Yes' }] }),
    ],
  };
  const html = text(render(DriftContent, { data }));
  assert.match(html, /Total cholesterol \(mmol\/L\) 5\.2 6\.4 2\.1–10\.3/);
  assert.match(html, /Earlier heart disease or stroke 13% 0% Both/);
  assert.match(driftSummary(data).detail, /3 assessments made with another model were left out because they lack an input this one reads/);
  assert.doesNotMatch(driftSummary({ ...data, left_out: 0 }).detail, /left out/);
});
