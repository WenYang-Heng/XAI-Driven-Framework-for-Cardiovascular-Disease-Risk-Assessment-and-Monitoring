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
const { formatFeatureValue, riskPercent } = await vite.ssrLoadModule('/src/pages/domain-expert/utils.ts');
const { ClinicalReview } = await vite.ssrLoadModule('/src/pages/domain-expert/components/ClinicalReview.tsx');
const { INPUT_LABELS } = await vite.ssrLoadModule('/src/pages/domain-expert/reviews/reviewLabels.ts');
const { featureMeta } = await vite.ssrLoadModule('/src/pages/domain-expert/constants.ts');

test('risk is shown as a whole percentage', () => {
  assert.equal(riskPercent(0.326), '33%');
  assert.equal(riskPercent(0.0424), '4%');
  assert.equal(riskPercent(0.0092), '1%');
  assert.equal(riskPercent(0.002), '<1%');
  assert.equal(riskPercent(null), '–');
});

test('rounding never moves a risk into the next band', () => {
  assert.equal(riskPercent(0.196), '19.6%'); // moderate, so never "20%"
  assert.equal(riskPercent(0.19996), '19.9%');
  assert.equal(riskPercent(0.0951), '9.5%');
  assert.equal(riskPercent(0.1), '10%');
  assert.equal(riskPercent(0.2), '20%');
  assert.equal(riskPercent(0.194), '19%');
});

test('lab values show mmol/L first, with the mg/dL the model used', () => {
  assert.equal(formatFeatureValue('tot_chol', 247.5), '6.4 mmol/L (247.5 mg/dL)');
  assert.equal(formatFeatureValue('glucose', 97.3), '5.4 mmol/L (97.3 mg/dL)');
  assert.equal(formatFeatureValue('tot_chol', 193.4), '5.0 mmol/L (193.4 mg/dL)');
  assert.equal(formatFeatureValue('sys_bp', 152), '152 mmHg');
  assert.equal(formatFeatureValue('glucose', null), 'Not recorded');
  assert.equal(INPUT_LABELS.find((row) => row.key === 'total_cholesterol').format(247.5), '6.4 mmol/L (247.5 mg/dL)');
});

const noContext = { available: false, reason: 'unavailable', peers: null, model_range: null, track_record: null };

function page(change = {}) {
  const assessment = {
    outcome: 'cvd_10y', result_id: 'r', request_id: 'q', model_name: 'logistic_regression', risk_score: 0.326, risk_level: 'high',
    predicted_class: 1, explanation: ['Total cholesterol of 247.5 mg/dL is high (>= 240 mg/dL).'], xai: null,
    assessed_at: '2026-12-20T03:00:00Z', patient_case_id: null, input_features: { tot_chol: 247.5, glucose: 97.3 },
    patient: null, reviews: [], my_review: null, safety: { score_applies: true, risk_category: 'high', alerts: [] }, ...change,
  };
  const agreement = { available: true, scores: [{ model_name: 'random_forest', risk_score: 0.26304, risk_level: 'high' }], spread: null, agrees: null, message: null };
  return renderToStaticMarkup(createElement(ClinicalReview, { clinicianId: 'c', assessment, agreement, context: noContext, onAssessmentChange() {} }));
}

test('the result page has no two-decimal risks and shows labs in both units', () => {
  const html = page();
  assert.match(html, />33%</);
  assert.match(html, />26%</);
  assert.doesNotMatch(html, /\d\.\d\d%/);
  assert.match(html, /6\.4 mmol\/L \(247\.5 mg\/dL\)/);
  assert.match(html, /Total cholesterol of 6\.4 mmol\/L \(247\.5 mg\/dL\) is high/);
});

test('every result says on screen that it is not a diagnosis', () => {
  const notice = /<p[^>]*class="[^"]*print:hidden[^"]*"[^>]*>[^<]*not a diagnosis/; // the printed report has its own line
  assert.match(page(), notice);
  assert.match(page({ safety: { score_applies: false, risk_category: 'high', alerts: [] } }), notice);
  assert.match(page({ outcome: 'cleveland_disease', safety: null }), /not a diagnosis/);
});

function conflictingExplanation() {
  const rows = (values) => Object.keys(featureMeta).map((feature) => ({ feature, value: values[feature] ?? 0 }));
  return {
    shap: { base_value: 0.1, final_value: 0.326, contributions: rows({ age: 0.15, sex: 0.1, sys_bp: -0.024 }) },
    lime: { contributions: rows({ age: -0.1, sex: -0.1, sys_bp: 0.1, diabetes: -0.2 }) },
    summary: [],
  };
}

test('LIME numbers appear only in the technical comparison, with a note on why they differ', () => {
  const [result, comparison] = page({ xai: conflictingExplanation() }).split('Technical comparison: SHAP and LIME');
  // The points come from SHAP, which adds up to the estimate. LIME only says whether it points the same way.
  assert.match(result, /\+15\.0/);
  assert.match(result, /differs/);
  assert.doesNotMatch(result, /local weight/);
  assert.match(comparison, /LIME asks a different question/);
  assert.match(comparison, /a condition the patient does not have/);
  assert.match(comparison, /When they differ, use SHAP/);
});

test('the technical comparison starts closed, so the main result is what clinicians read', () => {
  const html = page({ xai: conflictingExplanation() });
  const [opening] = html.match(/<details[^>]*><summary[^>]*>(?:(?!<\/summary>).)*All readings and technical details/) ?? [];
  assert.ok(opening, 'the comparison is not in a fold');
  assert.doesNotMatch(opening, /^<details[^>]*\sopen(=|\s|>)/);
  assert.match(html.slice(html.indexOf(opening)), /<\/summary>.*Technical comparison: SHAP and LIME.*Rank agreement.*<\/details>/s);
});
