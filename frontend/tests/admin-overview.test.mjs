import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { createServer } from 'vite';

const vite = await createServer({
  configFile: false,
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
});
after(() => vite.close());
const { overviewChecks, overviewHeadline } = await vite.ssrLoadModule('/src/pages/admin/overviewChecks.ts');

const model = (changes = {}) => ({
  model_name: 'tehran_network', below_target: [], calibration_metrics: { mean_predicted_risk: 0.1, observed_rate: 0.1 },
  confusion_matrix: { true_negative: 60, false_positive: 40, false_negative: 3, true_positive: 7 }, ...changes,
});
const group = (name, changes = {}) => ({
  group: name, observed_rate: 0.1, predicted_rate: 0.1, calibration_status: 'in_line', sensitivity: 0.7, sensitivity_status: 'in_line', ...changes,
});
const loaded = (changes = {}) => ({
  requests: { data: 0 },
  usage: { data: { days: 30, clinician: { total: 12 }, patient: { total: 5 }, failed_runs: 0 } },
  performance: { data: { source: 'live', default_model: 'tehran_network', models: [model()] } },
  fairness: { data: { model_name: 'tehran_network', attributes: [{ label: 'Sex', groups: [group('Women'), group('Men')] }] } },
  drift: { data: { days: 90, ready: true, current_size: 140, min_records: 100, left_out: 0, records_outside_training: 0, features: [] } },
  assistant: { data: { days: 30, requests: { total: 120, unavailable: 1 }, last_24_hours: { total: 8, unavailable: 0, main_reason: null },
    chat: { total: 90, blocked: 0 }, month: { cost_rm: 1, budget_rm: 20 }, alerts: [] } },
  ...changes,
});
const byTab = (changes) => Object.fromEntries(overviewChecks(loaded(changes)).map((check) => [check.id, check]));

test('when all is well, every area says OK and nothing needs action', () => {
  const checks = overviewChecks(loaded());
  assert.deepEqual(checks.map((check) => check.status), checks.map(() => 'ok'));
  assert.equal(overviewHeadline(checks).title, 'Nothing needs action');
});

test('people waiting for access need action', () => {
  const { requests } = byTab({ requests: { data: 2 } });
  assert.deepEqual([requests.status, requests.text, requests.tab], ['action', '2 people are waiting for clinician access', 'applications']);
  assert.equal(byTab({ requests: { data: 1 } }).requests.text, '1 person is waiting for clinician access');
});

test('a silent model service is an action, and old results are not passed off as new', () => {
  const saved = byTab({ performance: { data: { source: 'saved', default_model: 'tehran_network', models: [model()] } } });
  assert.equal(saved.service.status, 'action');
  assert.equal(saved.service.text, 'The model service is not responding, so new risk estimates will fail');
  assert.equal(saved.performance.status, 'unavailable');

  const down = byTab({ performance: { error: 'x' }, fairness: { error: "Fairness can't be checked." }, drift: { error: 'x' } });
  assert.equal(down.service.status, 'action');
  assert.deepEqual([down.fairness.status, down.fairness.text], ['unavailable', "Fairness can't be checked."]);
});

test('a missed target needs action, an uneven group is worth checking', () => {
  const checks = byTab({
    performance: { data: { source: 'live', default_model: 'tehran_network', models: [model({ below_target: ['auc_roc'] })] } },
    fairness: { data: { model_name: 'tehran_network', attributes: [{ label: 'Sex', groups: [group('Women', { sensitivity: 0.3, sensitivity_status: 'misses_more' }), group('Men')] }] } },
  });
  assert.equal(checks.performance.status, 'action');
  assert.equal(checks.fairness.status, 'check');
  assert.equal(checks.fairness.text, 'Finds 30% of events in women, against 70% in men.');
});

test('several uneven groups are counted, not listed', () => {
  const uneven = group('Women', { sensitivity: 0.3, sensitivity_status: 'misses_more', calibration_status: 'underestimates', observed_rate: 0.2 });
  const { fairness } = byTab({ fairness: { data: { model_name: 'tehran_network', attributes: [{ label: 'Sex', groups: [uneven, group('Men')] }] } } });
  assert.equal(fairness.text, '2 differences between groups. The first: Finds 30% of events in women, against 70% in men.');
});

test('too little data is never called OK', () => {
  const checks = byTab({
    usage: { data: { days: 30, clinician: { total: 0 }, patient: { total: 0 }, failed_runs: 0 } },
    drift: { data: { ...loaded().drift.data, ready: false, current_size: 12 } },
    assistant: { data: { ...loaded().assistant.data, requests: { total: 3, unavailable: 0 } } },
  });
  assert.deepEqual([checks.usage.status, checks.drift.status, checks.assistant.status], ['early', 'early', 'early']);
  assert.equal(checks.drift.text, 'Too early to judge: 12 of the 100 assessments needed');
});

test('failed estimates and a failing AI are told apart', () => {
  const checks = byTab({
    usage: { data: { days: 30, clinician: { total: 12 }, patient: { total: 5 }, failed_runs: 3 } },
    assistant: { data: { ...loaded().assistant.data, alerts: ['ai_failing'], last_24_hours: { total: 8, unavailable: 5, main_reason: 'no_key' } } },
  });
  assert.deepEqual([checks.usage.status, checks.usage.text], ['check', '3 of 20 risk estimates failed in the last 30 days']);
  assert.equal(checks.assistant.status, 'action');
});

test('the list puts what needs action first and says how much there is', () => {
  const checks = overviewChecks(loaded({
    requests: { data: 2 }, drift: { data: { ...loaded().drift.data, records_outside_training: 4 } },
    assistant: { data: { ...loaded().assistant.data, alerts: ['budget'] } }, fairness: { error: 'No answer.' },
  }));
  assert.deepEqual(checks.map((check) => check.status), ['action', 'action', 'check', 'unavailable', 'ok', 'ok', 'ok']);
  assert.deepEqual(overviewHeadline(checks), { title: '2 areas need action', detail: '1 is worth checking and 1 could not be checked.' });
});

test('nothing is judged before it has loaded', () => {
  const checks = overviewChecks({ requests: {}, usage: {}, performance: {}, fairness: {}, drift: {}, assistant: {} });
  assert.deepEqual(new Set(checks.map((check) => check.status)), new Set(['checking']));
  assert.equal(overviewHeadline(checks).title, 'Checking 7 areas…');
});
