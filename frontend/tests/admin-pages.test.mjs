// What the admin pages say with real-shaped data. The rules behind the overview are in admin-overview.test.mjs.
import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { createServer } from 'vite';

const vite = await createServer({
  configFile: false,
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
});
after(() => vite.close());
const load = (path) => vite.ssrLoadModule(`/src/pages/admin/${path}`);
const { AdminAIMonitoringPanel } = await load('AdminAIMonitoringPanel.tsx');
const { OverviewContent } = await load('components/Overview.tsx');
const { UsageContent } = await load('components/Usage.tsx');
const { PerformanceContent } = await load('components/Performance.tsx');
const { Fairness, FairnessContent } = await load('components/Fairness.tsx');
const { DriftContent } = await load('components/Drift.tsx');

const render = (component, props, path = '/admin') =>
  renderToStaticMarkup(createElement(MemoryRouter, { initialEntries: [path] }, createElement(component, props)));
const text = (html) => html.replace(/<[^>]+>/g, ' ').replace(/&#x27;/g, "'").replace(/\s+/g, ' ');

const model = (model_name, changes = {}) => ({
  model_name, evaluated_on: '549 adults in the Tehran study', accuracy: 0.69, auc_roc: 0.8052, sensitivity_recall: 0.8271, specificity: 0.6466, brier_score: 0.14,
  below_target: [], calibration_metrics: { mean_predicted_risk: 0.2252, observed_rate: 0.2423 },
  moderate_cutoff: { decision_threshold: 0.1, sensitivity_recall: 0.9398, specificity: 0.4495 },
  confusion_matrix: { true_negative: 269, false_positive: 147, false_negative: 23, true_positive: 110 }, ...changes,
});
const performance = {
  source: 'live', measured_at: '2026-12-28T03:00:00Z', default_model: 'tehran_network', targets: { auc_roc: 0.7, calibration_gap: 0.02 },
  models: [model('xgboost', { auc_roc: 0.7546 }), model('tehran_network')], reference: null, history: [],
};
const usage = {
  days: 30, clinician: { total: 7, low: 3, moderate: 2, high: 2 }, patient: { total: 10, low: 5, moderate: 3, high: 2 },
  active_users: 6, failed_runs: 1, daily: [{ day: '2026-12-28', clinician: 1, patient: 2 }],
};
const group = (name, changes = {}) => ({
  group: name, sample_size: 1500, events: 300, observed_rate: 0.2, predicted_rate: 0.21, calibration_status: 'in_line',
  sensitivity: 0.84, false_positive_rate: 0.46, sensitivity_gap: 0, sensitivity_status: 'in_line', ...changes,
});
const fairness = {
  model_name: 'tehran_network', sample_size: 2793, folds: 5, decision_threshold: 0.2, min_group_events: 30, sensitivity_gap_limit: 0.1,
  attributes: [{ attribute: 'sex', label: 'Sex', groups: [group('Women', { sensitivity: 0.67, sensitivity_status: 'misses_more' }), group('Men')] }],
};
const input = (feature, label, changes = {}) => ({
  feature, label, kind: 'numeric', training_mean: 130, training_min: 90, training_max: 220, current_mean: 140, outside_training: 0,
  psi: null, status: 'not_enough_data', distribution: [], ...changes,
});
const drift = {
  model_name: 'tehran_network', days: 90, training_size: 2244, current_size: 7, left_out: 0, min_records: 100, ready: false,
  psi_moderate: 0.1, psi_significant: 0.25, records_outside_training: 0, trend: [],
  features: [input('age', 'Age', { training_mean: 53 }), input('sys_bp', 'Systolic BP')],
};

test('the admin menu opens on the overview, and each page has its own address', () => {
  const html = render(AdminAIMonitoringPanel, { currentUser: { fullName: 'Demo Admin', email: 'admin@example.test' } });
  assert.match(html, /<h1[^>]*>Overview<\/h1>/);
  for (const tab of ['usage', 'assistant', 'activity', 'performance', 'fairness', 'drift', 'applications', 'reports']) {
    assert.ok(html.includes(`href="/admin?tab=${tab}"`), `no menu link to ${tab}`);
  }
  assert.match(text(html), /Demo Admin/);
  assert.match(render(AdminAIMonitoringPanel, {}, '/admin?tab=applications'), /<h1[^>]*>Clinician requests<\/h1>/);
  assert.match(render(AdminAIMonitoringPanel, {}, '/admin?tab=nonsense'), /<h1[^>]*>Overview<\/h1>/);
});

test('the overview says what needs action, names the state in words, and links to each page', () => {
  const html = render(OverviewContent, {
    data: {
      requests: { data: 2 }, usage: { data: usage }, performance: { data: performance }, fairness: { data: fairness }, drift: { data: drift },
      assistant: { error: 'The server could not be reached.' },
    },
  });
  const shown = text(html);
  assert.match(shown, /1 area needs action/);
  assert.match(shown, /Action needed Clinician requests 2 people are waiting for clinician access/);
  assert.match(shown, /Unavailable AI assistant The server could not be reached\./);
  assert.ok(shown.indexOf('Action needed') < shown.indexOf('Worth checking'));
  assert.ok(html.includes('href="/admin?tab=applications"') && html.includes('href="/admin?tab=fairness"'));
  assert.match(shown, /Clinician assessments 7/);
  assert.match(shown, /Tehran Model/);
});

test('the overview shows no figures for what has not loaded', () => {
  const nothing = Object.fromEntries(['requests', 'usage', 'performance', 'fairness', 'drift', 'assistant'].map((key) => [key, {}]));
  const shown = text(render(OverviewContent, { data: nothing }));
  assert.match(shown, /Checking 7 areas…/);
  assert.doesNotMatch(shown, /undefined|NaN|Clinician assessments 0/);
});

test('performance is about the default model, in plain figures', () => {
  const shown = text(render(PerformanceContent, { data: performance }));
  const first = shown.slice(0, shown.indexOf('Earlier models'));
  assert.match(first, /AUC .*0\.805 Target: 0\.70 or more Met/);
  assert.match(first, /22\.5% predicted, 24\.2% happened/);
  assert.match(first, /Sensitivity at the 20% line 110 of the 133 people who had an event were flagged as high risk\. 83%/);
  assert.match(first, /Specificity at the 20% line 269 of the 416 people without an event were not flagged\. 65%/);
  assert.match(first, /Accuracy .*69%/);
  assert.match(first, /At the 10% line .*94% sensitivity, 45% specificity/);
  assert.doesNotMatch(first, /XGBoost/);
});

test('the earlier models wait in one closed section, which says they cannot be ranked against the default', () => {
  const reference = { name: 'Framingham', citation: '', test_auc: 0.739 };
  const html = render(PerformanceContent, { data: { ...performance, reference } });
  assert.equal((html.match(/<details/g) ?? []).length, 1);
  assert.doesNotMatch(html, /<details[^>]*\sopen/);
  const earlier = text(html.slice(html.indexOf('<details'), html.indexOf('</details>')));
  assert.match(earlier, /Earlier models.*cannot be ranked.*XGBoost 0\.755/);
  assert.match(earlier, /published Framingham score reaches an AUC of 0\.739/);
  assert.doesNotMatch(earlier, /Tehran Model 0\.805/);
  assert.doesNotMatch(render(PerformanceContent, { data: { ...performance, models: [model('tehran_network')] } }), /<details/);
});

test('after going back to an earlier model, the Tehran model is not called earlier', () => {
  const shown = text(render(PerformanceContent, { data: { ...performance, default_model: 'xgboost' } }));
  assert.match(shown, /XGBoost, the clinicians' default/);
  assert.match(shown, /Other models.*Tehran Model 0\.805/);
  assert.doesNotMatch(shown, /Earlier models/);
});

test('changes over time are those of the default model', () => {
  const change = (model_name) => ({ ...model(model_name), created_at: '2026-12-28T03:00:00Z' });
  const html = render(PerformanceContent, { data: { ...performance, models: [model('tehran_network')], history: [change('xgboost'), change('tehran_network')] } });
  assert.match(text(html), /Changes over time/);
  assert.doesNotMatch(html, /XGBoost/);
  assert.doesNotMatch(render(PerformanceContent, { data: { ...performance, history: [change('xgboost')] } }), /Changes over time/);
});

test('the report covers the default model only', () => {
  const html = render(PerformanceContent, { data: performance, inReport: true });
  assert.match(html, /Tehran Model/);
  assert.doesNotMatch(html, /<details|XGBoost/);
});

test('a default model without results is said to have none, instead of an empty page', () => {
  const shown = text(render(PerformanceContent, { data: { ...performance, models: [model('xgboost')] } }));
  assert.match(shown, /no results for the Tehran Model/i);
});

test('fairness has no model to pick: it is always about the default', () => {
  assert.doesNotMatch(render(Fairness, {}), /<select/);
});

test('a result saved before average risk was measured says so instead of showing a number', () => {
  const old = { ...performance, source: 'saved', models: [model('tehran_network', { calibration_metrics: null, moderate_cutoff: null, evaluated_on: null })] };
  const shown = text(render(PerformanceContent, { data: old }));
  assert.match(shown, /Average risk.*Not saved/);
  assert.doesNotMatch(shown, /NaN|null|undefined/);
});

test('fairness puts the difference first and marks the group in the table', () => {
  const shown = text(render(FairnessContent, { data: fairness }));
  assert.ok(shown.indexOf('Finds 67% of events in women, against 84% in men.') < shown.indexOf('People'));
  assert.match(shown, /67% Misses more/);
});

test('data drift shows how far there is to go, and no empty result columns, until there is enough data', () => {
  const early = render(DriftContent, { data: drift });
  assert.match(text(early), /7 of the 100 assessments needed/);
  assert.match(early, /role="progressbar"[^>]*aria-valuenow="7"/);
  assert.doesNotMatch(early, /<th[^>]*>(PSI|Result)<\/th>/);

  const ready = render(DriftContent, { data: { ...drift, ready: true, current_size: 140, features: [
    input('age', 'Age', { psi: 0.02, status: 'stable' }), input('sys_bp', 'Systolic BP', { psi: 0.31, status: 'significant' }),
  ] } });
  assert.match(ready, /<th[^>]*>PSI<\/th>/);
  assert.doesNotMatch(ready, /progressbar/);
  // The input that differs most is on top.
  const rows = text(ready.slice(ready.indexOf('<tbody')));
  assert.ok(rows.indexOf('Systolic BP') < rows.indexOf('Age'));
});

test('the usage page links failures to the log, the printed report does not', () => {
  assert.ok(render(UsageContent, { data: usage, logLink: true }).includes('href="/admin?tab=activity&amp;status=failed"'));
  assert.doesNotMatch(render(UsageContent, { data: usage }), /<a /);
});
