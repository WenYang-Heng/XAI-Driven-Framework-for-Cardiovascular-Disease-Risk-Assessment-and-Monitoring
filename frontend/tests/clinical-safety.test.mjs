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
const { riskDisplay } = await vite.ssrLoadModule('/src/pages/domain-expert/safety.ts');
const { ClinicalReview } = await vite.ssrLoadModule('/src/pages/domain-expert/components/ClinicalReview.tsx');
const { RiskPill } = await vite.ssrLoadModule('/src/pages/domain-expert/components/Shared.tsx');

const plain = (level) => ({ score_applies: true, risk_category: level, alerts: [] });
const veryHighBp = {
  score_applies: true,
  risk_category: 'high',
  alerts: [{ code: 'very_high_blood_pressure', severity: 'urgent', title: 'Very high blood pressure: 194/122 mmHg', message: 'Assess promptly.' }],
};
const stroke = {
  score_applies: false,
  risk_category: 'high',
  alerts: [{ code: 'established_cvd', severity: 'warning', title: 'Previous stroke: this score does not apply', message: 'Secondary prevention.' }],
};

test('the model band is shown when no guideline rule applies', () => {
  assert.deepEqual(riskDisplay('low', 0.0424, plain('low')), { level: 'low', text: 'Low · 4%', source: 'model' });
  // Other outcomes, and API versions without the rules, keep the stored band.
  assert.deepEqual(riskDisplay('moderate', 0.15, null), { level: 'moderate', text: 'Moderate · 15%', source: 'model' });
});

test('a guideline rule replaces a lower model band', () => {
  assert.deepEqual(riskDisplay('low', 0.0424, veryHighBp), { level: 'high', text: 'High · by guideline', source: 'guideline' });
});

test('a score that agrees with the guideline is still shown', () => {
  assert.equal(riskDisplay('high', 0.33, veryHighBp).text, 'High · 33%');
});

test('a score that does not apply is never shown, even when the band matches', () => {
  assert.deepEqual(riskDisplay('high', 0.4424, stroke), { level: 'high', text: 'High · score not used', source: 'not_applicable' });
});

const noContext = { available: false, reason: 'unavailable', peers: null, model_range: null, track_record: null };

function page(risk_level, risk_score, safety) {
  const assessment = {
    outcome: 'cvd_10y', result_id: 'r', request_id: 'q', model_name: 'logistic_regression', risk_score, risk_level,
    predicted_class: 0, explanation: ['A saved model comment.'], xai: null, assessed_at: '2026-12-20T03:00:00Z', patient_case_id: null,
    input_features: { sys_bp: 194, dia_bp: 122 }, patient: null, reviews: [], my_review: null, safety,
  };
  const agreement = { available: true, scores: ['random_forest', 'xgboost'].map((model_name) => ({ model_name, risk_score: 0.0777, risk_level: 'low' })), spread: null, agrees: null, message: null };
  return renderToStaticMarkup(createElement(ClinicalReview, { clinicianId: 'c', assessment, agreement, context: noContext, onAssessmentChange() {} }));
}

test('very high blood pressure shows an alert and never a "Low risk" headline', () => {
  const html = page('low', 0.0424, veryHighBp);
  assert.match(html, /role="alert"/);
  assert.match(html, /194\/122 mmHg/);
  assert.match(html, /High risk/);
  assert.doesNotMatch(html, /Low risk/);
  assert.match(html, /CVD risk of 4%/); // the model output stays visible, as secondary information
  assert.doesNotMatch(html, /models say|Each model|8%/); // other low estimates would contradict the alert
});

test('previous stroke hides the score, its reasons and the other models', () => {
  const html = page('high', 0.4424, stroke);
  assert.match(html, /this score does not apply/);
  assert.doesNotMatch(html, /44\.24|44%/);
  assert.doesNotMatch(html, /Why |What drives|models say|Each model|A saved model comment/);
  assert.match(html, /Your review/);
});

test('the review names the guideline category, and never suggests the model band', () => {
  assert.match(page('low', 0.0424, veryHighBp), /value="high"[^>]*\/>High \(by guideline\)/);
  assert.doesNotMatch(page('low', 0.0424, plain('low')), /by guideline|agrees with model/);
  assert.doesNotMatch(page('low', 0.0424, veryHighBp), /name="risk-judgement"[^>]*checked/);
});

test('an ordinary result is unchanged', () => {
  const html = page('low', 0.0424, plain('low'));
  assert.match(html, /Low risk/);
  assert.match(html, /All 2 models say low risk/);
  assert.doesNotMatch(html, /role="alert"/);
});

test('list pills are red for a guideline high risk', () => {
  const html = renderToStaticMarkup(createElement(RiskPill, { level: 'low', score: 0.0424, safety: veryHighBp }));
  assert.match(html, /bg-red-50/);
  assert.match(html, /High · by guideline/);
});
