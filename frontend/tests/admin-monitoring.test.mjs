import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { createServer } from 'vite';

const vite = await createServer({
  configFile: false,
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
});
after(() => vite.close());
const text = await vite.ssrLoadModule('/src/pages/admin/summaries.ts');

const model = (changes = {}) => ({
  model_name: 'logistic_regression', accuracy: 0.84, sensitivity_recall: 0.3582, specificity: 0.8881, auc_roc: 0.7444,
  brier_score: 0.0787, below_target: [], calibration_metrics: { mean_predicted_risk: 0.0958, observed_rate: 0.0898 },
  moderate_cutoff: { decision_threshold: 0.1, sensitivity_recall: 0.6567, specificity: 0.7202 },
  confusion_matrix: { true_negative: 603, false_positive: 76, false_negative: 43, true_positive: 24 },
  ...changes,
});
const performance = (changes) => ({ default_model: 'logistic_regression', models: [model(changes)] });

test('performance names the missed targets and says what they mean in people', () => {
  const summary = text.performanceSummary(performance({ below_target: ['auc_roc', 'calibration_gap'] }));
  assert.equal(summary.tone, 'warning');
  assert.equal(summary.title, 'Logistic Regression misses 2 of 2 targets: AUC and average risk');
});

test('meeting the targets still shows how many events are missed', () => {
  const summary = text.performanceSummary(performance());
  assert.equal(summary.tone, 'success');
  assert.equal(summary.title, 'Logistic Regression meets both targets');
  assert.equal(summary.detail,
    'At the 20% line it flagged 24 of the 67 test patients who went on to have a cardiovascular event, and 76 of the 679 who did not.');
});

test('a target that could not be checked is not claimed as met', () => {
  const summary = text.performanceSummary(performance({ calibration_metrics: null }));
  assert.equal(summary.title, 'Logistic Regression meets the AUC target. Average risk could not be checked');
  assert.equal(summary.tone, 'soft');
});

const group = (name, changes = {}) => ({
  group: name, sample_size: 1000, events: 100, observed_rate: 0.1, predicted_rate: 0.1, calibration_status: 'in_line',
  sensitivity: 0.4, false_positive_rate: 0.1, sensitivity_gap: 0, sensitivity_status: 'in_line', ...changes,
});

test('fairness compares the worst-served group with the best-served one', () => {
  const findings = text.fairnessFindings({ label: 'Sex', groups: [
    group('Women', { sensitivity: 0.2439, sensitivity_gap: -0.1826, sensitivity_status: 'misses_more' }),
    group('Men', { sensitivity: 0.4265 }),
  ] });
  assert.deepEqual(findings, ['Finds 24% of events in women, against 43% in men.']);
});

test('fairness reports a group whose risk is misjudged', () => {
  const findings = text.fairnessFindings({ label: 'Sex', groups: [
    group('Women', { predicted_rate: 0.1151, observed_rate: 0.0594, calibration_status: 'overestimates' }), group('Men'),
  ] });
  assert.deepEqual(findings, ['Overestimates risk in women: 12% predicted, 6% happened.']);
});

test('fairness with nothing flagged has no findings', () => {
  assert.deepEqual(text.fairnessFindings({ label: 'Sex', groups: [group('Women'), group('Men')] }), []);
});

const drift = (changes = {}) => ({
  days: 30, ready: false, current_size: 12, min_records: 100, records_outside_training: 0, features: [], ...changes,
});

test('drift gives no verdict until there are enough assessments', () => {
  const summary = text.driftSummary(drift());
  assert.equal(summary.tone, 'soft');
  assert.equal(summary.title, 'Too early to judge: 12 of the 100 assessments needed');
});

test('drift names the inputs that moved', () => {
  const summary = text.driftSummary(drift({ ready: true, current_size: 240, features: [
    { label: 'Glucose', status: 'significant' }, { label: 'BMI', status: 'moderate' }, { label: 'Age', status: 'stable' },
  ] }));
  assert.equal(summary.tone, 'warning');
  assert.equal(summary.title, 'Clearly different from the training patients: Glucose');
});

test('drift warns about people the model has not learned from', () => {
  assert.match(text.driftSummary(drift({ records_outside_training: 3 })).detail,
    /^3 of 12 assessments had a value outside the range the model learned from/);
});

test('log entries read as plain words', () => {
  assert.equal(text.actionLabel('USER_LOGIN'), 'Signed in');
  assert.equal(text.actionLabel('PREDICTION_FAILED'), 'Risk estimate failed');
  assert.equal(text.actionLabel('SOMETHING_NEW_HAPPENED'), 'Something new happened');
  assert.equal(text.actionLabel('Domain Expert application approved'), 'Domain Expert application approved');
});

const assistant = (changes = {}) => ({
  days: 30, requests: { total: 120, unavailable: 3 }, last_24_hours: { total: 10, unavailable: 0, main_reason: null },
  chat: { total: 200, blocked: 5 }, month: { cost_rm: 1.2, budget_rm: 20 }, alerts: [], ...changes,
});

test('the AI page says when the AI is failing now, why, and what patients see', () => {
  const summary = text.aiSummary(assistant({ alerts: ['ai_failing'], last_24_hours: { total: 8, unavailable: 5, main_reason: 'no_key' } }));
  assert.equal(summary.tone, 'warning');
  assert.equal(summary.title, 'The AI is failing: 5 of 8 requests in the last 24 hours');
  assert.equal(summary.detail, 'The server has no OpenAI key. Patients are given answers written by the app instead.');
});

test('the AI page warns before the budget runs out', () => {
  const nearly = { alerts: ['budget'], month: { cost_rm: 16.2, budget_rm: 20 } };
  assert.equal(text.aiSummary(assistant(nearly)).title, 'RM16.20 of the RM20 budget for this month is used');
  const both = text.aiSummary(assistant({ ...nearly, alerts: ['ai_failing', 'budget'], last_24_hours: { total: 4, unavailable: 4, main_reason: 'timeout' } }));
  assert.match(both.title, /^The AI is failing/);
  assert.match(both.detail, /RM16\.20 of the RM20 budget for this month is used\.$/);
});

test('the AI page gives no verdict on too few requests', () => {
  assert.deepEqual(text.aiSummary(assistant({ requests: { total: 0, unavailable: 0 }, chat: { total: 0, blocked: 0 } })), {
    tone: 'soft', title: 'Nothing counted in the last 30 days', detail: 'Chat messages and action plans are counted from the day this page went live.' });
  assert.equal(text.aiSummary(assistant({ requests: { total: 1, unavailable: 0 } })).title, 'Too early to judge: 1 AI request in the last 30 days');
  assert.equal(text.aiSummary(assistant({ requests: { total: 0, unavailable: 0 } })).tone, 'soft');
});

test('the AI page never calls the answers safe or correct', () => {
  const summary = text.aiSummary(assistant());
  assert.equal(summary.tone, 'success');
  assert.equal(summary.title, 'The AI is answering and within budget');
  assert.equal(summary.detail, 'In the last 30 days, 3 of 120 AI requests failed and the checks blocked 5 chat answers.');
  assert.equal(text.aiSummary(assistant({ month: { cost_rm: 1.2, budget_rm: 0 } })).title, 'The AI is answering');
});

test('failures earlier in the period are not called working', () => {
  const summary = text.aiSummary(assistant({ requests: { total: 40, unavailable: 13 } }));
  assert.equal(summary.tone, 'soft');
  assert.equal(summary.title, '13 of 40 AI requests failed in the last 30 days');
});

test('small shares and costs are not rounded down to nothing', () => {
  assert.deepEqual([text.share(0, 0), text.share(0, 9), text.share(1, 300), text.share(1, 3)], ['–', '0%', 'Under 1%', '33%']);
  assert.deepEqual([0, 0.004, 1.5, 20].map((value) => text.ringgit(value)), ['RM0.00', 'Under RM0.01', 'RM1.50', 'RM20.00']);
  assert.deepEqual([null, 880, 2340].map((value) => text.seconds(value)), ['–', '0.9 s', '2.3 s']);
});

test('CSV export has every section and cannot run formulas in a spreadsheet', () => {
  const csv = text.reportCsv({
    generated_at: '2026-12-22T09:00:00+00:00', days: 30, unavailable: ['drift'],
    overview: { days: 30, clinician: { total: 2, low: 1, moderate: 0, high: 1 }, patient: { total: 1, low: 1, moderate: 0, high: 0 },
      active_users: 2, failed_runs: 0, daily: [{ day: '2026-12-22', clinician: 2, patient: 1 }] },
    performance: { default_model: 'logistic_regression', models: [model(), model({ model_name: 'xgboost' })], targets: {}, history: [] },
    fairness: { model_name: 'logistic_regression', attributes: [{ label: 'Sex', groups: [group('=Women, "all"')] }] },
    drift: null,
  });
  const lines = csv.split('\r\n');
  assert.equal(lines[0], 'Section,Item,Measure,Value');
  assert.ok(lines.includes('Assessment activity,Clinician assessments,High risk,1'));
  assert.ok(lines.includes('Assessment activity,2026-12-22,Patient check-ins,1'));
  assert.ok(lines.includes('Model performance,Logistic Regression,Sensitivity at 20%,0.3582'));
  assert.ok(lines.includes('Model performance,Logistic Regression,Sensitivity at 10%,0.6567'));
  assert.ok(lines.includes('Model performance,Logistic Regression,Average predicted risk,0.0958'));
  assert.doesNotMatch(csv, /XGBoost/); // only the default model is reported
  assert.ok(lines.some((line) => line.startsWith(`Fairness (Logistic Regression),"'=Women, ""all""",`)));
  assert.ok(lines.includes('Input drift,,Not available when this report was made,'));
});

test('recording a sign-in never fails or holds up the sign-in', async (t) => {
  const { recordSignIn } = await vite.ssrLoadModule('/src/lib/activity.ts');
  const calls = [];
  t.mock.method(globalThis, 'fetch', async (url, init) => { calls.push([url, init.method]); throw new TypeError('offline'); });
  await recordSignIn('login');
  assert.equal(calls.length, 1);
  assert.match(calls[0][0], /\/api\/activity\/login$/);
  assert.equal(calls[0][1], 'POST');

  // A server that never answers: given up on after two seconds.
  fetch.mock.mockImplementation((_url, init) => new Promise((_resolve, reject) => {
    const alive = setTimeout(() => {}, 10_000);
    init.signal.addEventListener('abort', () => { clearTimeout(alive); reject(init.signal.reason); });
  }));
  const started = Date.now();
  await recordSignIn('logout');
  assert.ok(Date.now() - started < 3000);
});
