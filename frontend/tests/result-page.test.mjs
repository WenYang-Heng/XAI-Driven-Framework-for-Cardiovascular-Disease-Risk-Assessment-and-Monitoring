import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';

// Use Vite's TS loader, without opening a port or starting the web app.
const vite = await createServer({
  configFile: false,
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
});
after(() => vite.close());
const { agreementText, buildEffects, effectSentence, effectTitle, limeSentence, peopleIn100, scaleMax } = await vite.ssrLoadModule('/src/pages/domain-expert/effects.ts');
const { ClinicalReview } = await vite.ssrLoadModule('/src/pages/domain-expert/components/ClinicalReview.tsx');
const { studyOf } = await vite.ssrLoadModule('/src/pages/domain-expert/studies.ts');

// A made-up patient.
const inputs = {
  sex: 1, age: 58, current_smoker: 1, cigs_per_day: 15, bp_meds: 0, prevalent_stroke: 0, prevalent_hyp: 1, diabetes: 0,
  tot_chol: 247, sys_bp: 148, dia_bp: 92, bmi: 28.4, heart_rate: 60, glucose: 92,
};
const contributions = (values) => studyOf('logistic_regression').inputs.map((feature) => ({ feature, value: values[feature] ?? 0 }));
const xai = {
  shap: { base_value: 0.095, final_value: 0.297, contributions: contributions({ age: 0.053, sex: 0.063, sys_bp: 0.04, prevalent_hyp: 0.01, cigs_per_day: 0.02, tot_chol: 0.01, bmi: 0.004, glucose: 0.002 }) },
  lime: { contributions: contributions({ sys_bp: 0.05, prevalent_hyp: 0.017, cigs_per_day: 0.015, tot_chol: -0.002, bmi: -0.023, diabetes: -0.037 }) },
  summary: [],
};
const effects = (values) => Object.entries(values).map(([factor, value]) => ({ factor, value }));
const context = {
  available: true,
  reason: null,
  peers: { count: 258, typical_risk: 0.203, effects: effects({ blood_pressure: 0.053, smoking: 0.021, bmi: 0.011, cholesterol: 0.01, glucose: 0.002, heart_rate: -0.003 }) },
  model_range: { low: 0.234, high: 0.367, refits: 300 },
  track_record: { low: 0.25, high: 0.35, people: 129, events: 32 },
};
const missing = (reason) => ({ available: false, reason, peers: null, model_range: null, track_record: null });
const agreement = {
  available: true, spread: 0.05, agrees: true, message: null,
  scores: ['logistic_regression', 'random_forest', 'xgboost', 'neural_network'].map((model_name) => ({ model_name, risk_score: 0.28, risk_level: 'high' })),
};
const assessment = {
  outcome: 'cvd_10y', result_id: 'r', request_id: 'q', model_name: 'logistic_regression', risk_score: 0.297, risk_level: 'high',
  predicted_class: 1, explanation: ['Blood pressure of 148/92 mmHg is in the hypertensive range.'], xai,
  assessed_at: '2026-12-20T03:00:00Z', patient_case_id: null, input_features: inputs, input_sources: {},
  patient: null, reviews: [], my_review: null, safety: { score_applies: true, risk_category: 'high', alerts: [] },
};

function page(change = {}, props = {}) {
  return renderToStaticMarkup(createElement(ClinicalReview, {
    clinicianId: 'c', assessment: { ...assessment, ...change }, agreement, context, onAssessmentChange() {}, ...props,
  }));
}
const text = (html) => html.replace(/<[^>]+>/g, ' ').replace(/&#x27;/g, "'").replace(/\s+/g, ' ');
const beforeDetails = (html) => html.slice(0, html.indexOf('<details'));

test('the steps run from a typical person of the same age and sex to this patient', () => {
  const result = buildEffects(assessment, context);
  assert.equal(result.reference, 'peers');
  assert.equal(result.startLabel, 'Typical man, 58');
  assert.deepEqual(result.rows.map((row) => row.label), ['Blood pressure', 'Smoking', 'BMI', 'Cholesterol', 'Heart rate, glucose']);
  assert.equal(result.rows[0].from, 0.203);
  assert.ok(Math.abs(result.rows.at(-1).to - result.end) < 0.0001);
  result.rows.slice(1).forEach((row, index) => assert.equal(row.from, result.rows[index].to));
  assert.equal(result.rows[0].reading, '148/92 mmHg, hypertension');
  assert.equal(result.rows[1].reading, '15 a day');
});

test('LIME is checked input by input against the same people as SHAP, in one sentence', () => {
  const sentence = (lime, change = {}) => limeSentence({ ...assessment, xai: { ...xai, lime: { contributions: contributions(lime) }, ...change } });
  // Diabetes has a LIME weight but no SHAP value here, so there is nothing to compare.
  assert.equal(sentence({ age: 0.02, sex: 0.03, sys_bp: 0.05, prevalent_hyp: 0.017, cigs_per_day: 0.015, tot_chol: 0.01, diabetes: -0.037 }),
    'Cross-check: a second method, LIME, points the same way as SHAP for all 6 inputs with a clear effect, compared with the average person in the study.');
  assert.match(sentence({ age: 0.02, sex: 0.03, sys_bp: -0.05, tot_chol: -0.01 }), /for 2 of 4 inputs with a clear effect, .* It differs for total cholesterol and systolic BP\.$/);
  assert.match(sentence({ age: 0.02 }), /for the only input with a clear effect/);
  assert.equal(sentence({}), null);
  // A saved explanation that does not add up to the score is not used for the check either.
  assert.equal(sentence({ age: 0.02 }, { shap: { ...xai.shap, base_value: 0.4 } }), null);
});

test('the steps carry no LIME verdict, because they compare with other people than LIME does', () => {
  const html = beforeDetails(page());
  assert.doesNotMatch(text(html), /differs|too small|a tick/);
  assert.equal((html.match(/<th scope="col"/g) ?? []).length, 3);
  assert.match(text(html), /Cross-check: a second method, LIME/);
});

test('without a same-age comparison the saved SHAP values are used, and still add up', () => {
  const result = buildEffects(assessment, missing('age_outside_study'));
  assert.equal(result.reference, 'average');
  assert.equal(result.startLabel, 'Average person in the study');
  assert.equal(result.start, 0.095);
  assert.deepEqual(result.rows.slice(0, 3).map((row) => row.label), ['Sex', 'Age', 'Blood pressure']);
  assert.ok(Math.abs(result.rows.at(-1).to - 0.297) < 0.0001);
  assert.equal(buildEffects({ ...assessment, xai: null }, missing('unavailable')), null);
});

test('one sentence sums up what matters most, for any mix of effects', () => {
  const sentence = (values, change = {}) => effectSentence(buildEffects(
    { ...assessment, ...change }, { ...context, peers: { ...context.peers, effects: effects({ blood_pressure: 0, smoking: 0, bmi: 0, cholesterol: 0, glucose: 0, heart_rate: 0, ...values }) } },
  ));
  assert.equal(sentence({ blood_pressure: 0.053, smoking: 0.021, bmi: 0.011 }),
    "Compared with a typical man of the same age, this patient's blood pressure adds the most to the estimate, followed by smoking.");
  assert.equal(sentence({ smoking: 0.03, blood_pressure: -0.02 }),
    "Compared with a typical man of the same age, this patient's smoking adds the most to the estimate. Blood pressure lowers it the most.");
  assert.equal(sentence({ smoking: -0.03, bmi: -0.01 }, { input_features: { ...inputs, sex: 0, current_smoker: 0, cigs_per_day: 0 } }),
    "Compared with a typical woman of the same age, this patient's smoking status lowers the estimate the most, followed by BMI.");
  assert.equal(sentence({ blood_pressure: 0.002 }),
    "Compared with a typical man of the same age, no single reading changes the estimate by half a point or more.");
  // Several small effects can add up to a visible step, but they are not one factor.
  assert.equal(sentence({ blood_pressure: 0.053, bmi: 0.004, cholesterol: 0.004 }),
    "Compared with a typical man of the same age, this patient's blood pressure adds the most to the estimate.");
});

test('rows name what they hold', () => {
  const rows = (values, inputs_ = {}) => buildEffects(
    { ...assessment, input_features: { ...inputs, ...inputs_ } }, { ...context, peers: { ...context.peers, effects: effects(values) } },
  ).rows;
  assert.equal(rows({ glucose: 0.2, bmi: 0.01 }, { diabetes: 1 })[0].label, 'Glucose and diabetes');
  const [all, ...others] = rows({ blood_pressure: -0.004, smoking: -0.003, bmi: 0.001 }, { current_smoker: 0, cigs_per_day: 0 });
  assert.deepEqual([all.label, all.reading, others.length], ['All readings', 'Each under half a point', 0]);
  const merged = rows({ blood_pressure: 0.05, bmi: 0.001, smoking: -0.001 }, { current_smoker: 0, cigs_per_day: 0 }).at(-1);
  assert.equal(merged.reading, '28.4 kg/m², does not smoke');
});

test('the heading asks the question the chart answers', () => {
  assert.equal(effectTitle({ start: 0.203, end: 0.297 }), 'Why 30% and not 20%?');
  assert.equal(effectTitle({ start: 0.0312, end: 0.0342 }), 'Why 3%?');
});

test('a risk is put as people in 100 without crossing a band', () => {
  assert.equal(peopleIn100(0.297), 'about 30 in 100');
  assert.equal(peopleIn100(0.196), 'just under 20 in 100');
  assert.equal(peopleIn100(0.0951), 'just under 10 in 100');
  assert.equal(peopleIn100(0.002), 'fewer than 1 in 100');
});

test('the scale always has room for the estimate and its range', () => {
  assert.equal(scaleMax(0.297, 0.367), 0.4);
  assert.equal(scaleMax(0.39, 0.45), 0.6);
  assert.equal(scaleMax(0.93, null), 1);
});

test('the other models are summed up in one line, and a disagreement names the model', () => {
  assert.equal(agreementText(agreement, 'xgboost'), 'All 4 models say high risk.');
  const mixed = { ...agreement, agrees: false, scores: agreement.scores.map((score) => (score.model_name === 'xgboost' ? { ...score, risk_level: 'moderate', risk_score: 0.17 } : score)) };
  assert.equal(agreementText(mixed, 'xgboost'), '3 of 4 models say high risk. XGBoost says moderate (17%).');
  assert.equal(agreementText(null, 'xgboost'), null);
  assert.equal(agreementText({ ...agreement, available: false, scores: [] }, 'xgboost'), null);
});

test('the main page shows the estimate, range, reasons and track record without technical numbers', () => {
  const main = text(beforeDetails(page()));
  assert.match(main, /30% High risk/);
  assert.match(main, /about 30 in 100 people with these readings/);
  assert.match(main, /Model range 23% to 37%\. All 4 models say high risk\./);
  assert.match(main, /Why 30% and not 20%\?/);
  assert.match(main, /\+5\.3/);
  assert.match(main, /They do not show how much treatment would lower the risk/);
  assert.match(main, /129 people had an estimate between 25% and 35%\. Of these, 32 \(25%\) had a heart attack or stroke within 10 years/);
  assert.doesNotMatch(main, /Rank agreement|local weight/);
});

test('a rare event is not rounded down to none', () => {
  const main = text(beforeDetails(page({}, { context: { ...context, track_record: { low: 0, high: 0.01, people: 307, events: 1 } } })));
  assert.match(main, /Of these, 1 \(under 1%\) had a heart attack or stroke/);
  assert.match(main, /Fewer than 1 in 100 had an event/);
});

test('the band names fit on the wider scales', () => {
  assert.match(page(), />Moderate<\/span>/);
  assert.match(page({}, { context: { ...context, model_range: { low: 0.2, high: 0.5, refits: 300 } } }), />Mod\.<\/span>/);
});

test('the clinician judges the risk before being led by the model', () => {
  const html = page();
  assert.equal((html.match(/<input[^>]*name="risk-judgement"/g) ?? []).length, 3);
  assert.doesNotMatch(html, /<input[^>]*name="risk-judgement"[^>]*checked/);
  assert.doesNotMatch(html, /agrees with model/);
  assert.match(html, /<button[^>]*disabled=""[^>]*>(?:(?!<\/button>).)*Sign off/);
  const draft = page({ my_review: { review_status: 'draft', clinician_risk_level: 'moderate', flagged_features: [] } });
  assert.match(draft, /<input[^>]*name="risk-judgement"[^>]*checked=""[^>]*value="moderate"/);
});

test('missing pieces are explained instead of guessed', () => {
  assert.match(text(page({}, { context: null })), /Comparing with people of the same age/);
  const older = text(page({}, { context: missing('model_changed') }));
  assert.match(older, /model has been retrained since this assessment/);
  assert.doesNotMatch(older, /Model range|How did similar estimates turn out/);
  assert.match(text(page({}, { context: { ...context, track_record: null } })), /Too few people in the study had a similar estimate/);
  assert.match(text(page({ xai: null }, { context: missing('unavailable') })), /No explanation was stored/);
});

test('an age outside the study and out-of-date readings are not buried in the details', () => {
  const main = text(beforeDetails(page({
    explanation: ['Age 75 is outside the 32-70 range of the training data, so this estimate is an extrapolation.'],
    input_features: { ...inputs, age: 75 },
    input_sources: { tot_chol: { source: 'lab', recorded_at: null, stale: true } },
  }, { context: missing('age_outside_study') })));
  assert.match(main, /Age 75 is outside the 32-70 range/);
  assert.match(main, /Out-of-date readings were used: total cholesterol/);
});

test('a guideline category is never softened by a reassuring model figure', () => {
  const html = page(
    { risk_level: 'low', risk_score: 0.0424, xai: null, safety: { score_applies: true, risk_category: 'high', alerts: [] } },
    { context: { ...context, model_range: { low: 0.03, high: 0.06, refits: 300 } } },
  );
  assert.match(text(html), /High risk Set by guideline, not by the model/);
  // Not in the closed details either: a list of "Low" models would contradict the alert.
  assert.doesNotMatch(text(html), /Model range|models say|similar estimates|Each model's estimate/i);
});

test('the printed report keeps the readings, and leaves the closed details out', () => {
  const html = page();
  assert.match(html, /<div class="hidden print:block">(?:(?!<details).)*Readings used(?:(?!<details).)*6\.4 mmol\/L/s);
  assert.match(html, /<details class="[^"]*print:hidden/);
});
