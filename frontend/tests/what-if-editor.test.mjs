import assert from 'node:assert/strict';
import { after, afterEach, test } from 'node:test';
import { createServer } from 'vite';

const vite = await createServer({
  configFile: false,
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
});
after(() => vite.close());
const { absoluteLevers, liveCard, loadBaseline, loadStart, scenarioFor, simulate, withLever } = await vite.ssrLoadModule('/src/pages/patient/chatbot/what-if/fineTune.ts');
const { createPreviewQueue } = await vite.ssrLoadModule('/src/pages/patient/chatbot/what-if/previewQueue.ts');

const realFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = realFetch; });

const checkIn = {
  assessment_id: 'new', assessed_at: '2026-12-20T08:00:00', score_card_version: 'v8', age: 62, sex: 1, height_cm: 170, weight: 82,
  bp_input_type: 'exact', systolic_bp: 150, diastolic_bp: 92, cholesterol_input_type: 'category', cholesterol_category: 'above_normal',
  glucose_category: 'normal', diabetes_history: 'no', smoking_status: 'yes', cigarettes_per_day: '10_or_more',
};
const point = { risk_percentage: 36.2, risk_category: 'high' };
const scored = { card_version: 'v8', baseline: point, scenario: point, best_achievable: { ...point, with_your_doctor: [] }, changes: [], small_crossings: [], safety_warnings: [], disclaimer: 'Estimate only.' };

/** Fake server: the saved check-ins and the simulator. Returns the scoring requests it got. */
function serve(items, simulation = scored, status = 200) {
  const sent = [];
  globalThis.fetch = async (url, options) => {
    if (String(url).includes('/history/')) return Response.json({ items });
    assert.match(String(url), /\/simulate$/);
    sent.push(JSON.parse(options.body));
    return Response.json(simulation, { status });
  };
  return sent;
}
const start = () => loadStart('patient', new AbortController().signal);

test('the editor starts from the newest check-in, unchanged', async () => {
  const sent = serve([checkIn, { ...checkIn, assessment_id: 'old', weight: 95 }]);
  const result = await start();
  assert.equal(result.status, 'ready');
  assert.equal(result.card.assessment_id, 'new');
  assert.equal(result.card.assessed_at, checkIn.assessed_at);
  assert.deepEqual(result.card.levers, {});
  assert.equal(result.card.baseline_label, '36%');
  assert.deepEqual(sent, [{ baseline: result.baseline, scenario: result.baseline }]);
  assert.equal(result.baseline.weight, 82);
  assert.equal(result.baseline.total_cholesterol, undefined); // a category is never turned into a number
});

test('no check-in, or one from another version of the score: nothing to start from', async () => {
  assert.deepEqual(serve([]), []);
  assert.deepEqual(await start(), { status: 'none' });
  serve([{ ...checkIn, score_card_version: 'v6' }]);
  assert.deepEqual(await start(), { status: 'older_score' });
  serve([{ ...checkIn, score_card_version: null }]);
  assert.deepEqual(await start(), { status: 'older_score' });
});

test('no estimate is made up when scoring is down', async () => {
  serve([checkIn], {}, 503);
  await assert.rejects(start());
});

test('changes add up, and going back to the saved value removes the change', async () => {
  serve([checkIn]);
  const { baseline } = await start();
  let levers = withLever({}, 'smoking', { action: 'quit' }, baseline);
  levers = withLever(levers, 'weight', { kg: 80 }, baseline);
  const scenario = scenarioFor(baseline, levers);
  assert.equal(scenario.smoking_status, 'no');
  assert.equal(scenario.weight, 80);
  assert.equal(scenario.diastolic_bp, 92);
  assert.equal(baseline.weight, 82);
  assert.deepEqual(withLever(levers, 'weight', { kg: 82 }, baseline), { smoking: { action: 'quit' } });
});

// ---------- each change's own estimate ----------

// What the real score returned for the browser QA patient (62, smoker, 82 kg) on 2026-12-23: quitting, 80 kg, and both.
const at = (risk_score, risk_percentage, risk_category = 'high') => ({ risk_score, risk_percentage, risk_category });
const change = (lever, risk_score_alone, points_removed, rank) => ({ lever, label: lever, from_value: 'a', to_value: 'b', risk_score_alone, effect: -Math.sign(points_removed) || 0, rank, small_crossing: false });
const both = {
  ...scored, baseline: at(0.3613, 36.1), scenario: at(0.2425, 24.2), best_achievable: { ...at(0.0929, 9.3, 'low'), with_your_doctor: [] },
  changes: [change('weight', 0.3613, 0, 2), change('smoking', 0.2425, 2, 1)],
};
const source = { assessment_id: 'new', assessed_at: checkIn.assessed_at };
const quitAnd80 = { smoking: { action: 'quit' }, weight: { kg: 80 } };
const card = (result, levers = quitAnd80, baseline = checkIn) => liveCard(result, source, levers, baseline);

test('one preview keeps the estimate of every change, on the same scale as now and combined', async () => {
  const sent = serve([checkIn], both);
  const baseline = await loadBaseline('patient', 'new');
  const result = card(await simulate(baseline, scenarioFor(baseline, quitAnd80), new AbortController().signal), quitAnd80, baseline);
  assert.deepEqual(result.estimates, { baseline: 36.1, scenario: 24.2, alone: { smoking: 24.2, weight: 36.1 } });
  assert.equal(sent.length, 1);
  assert.deepEqual(result.changes.map((item) => [item.lever, item.effect]), [['smoking', -1], ['weight', 0]]);
});

test('an estimate that is not the one now or the combined one is converted once, to one decimal', () => {
  const result = card({ ...both, scenario: at(0.1524, 15.2, 'moderate'), changes: [change('smoking', 0.2831, 2, 1), change('cholesterol', 0.0041, 9, 2)] });
  assert.deepEqual(result.estimates.alone, { smoking: 28.3, cholesterol: 0.4 });
});

test('a change that leaves the score alone is never called higher or lower because of rounding', () => {
  const result = card({ ...both, baseline: at(0.2425, 24.2), scenario: at(0.2425, 24.2), changes: [change('weight', 0.2425, 0, 1)] }, { weight: { kg: 80 } });
  assert.equal(result.changes[0].change_text, 'No change on this score');
  assert.equal(result.change_text, 'No change on this score');
});

test('a change for the worse says so', () => {
  const result = card({ ...both, scenario: at(0.45, 45), changes: [change('cholesterol', 0.45, -2, 1)] }, { cholesterol: { mgdl: 250 } });
  assert.equal(result.change_text, '9 percentage points higher');
  assert.equal(result.changes[0].change_text, '9 percentage points higher');
  assert.equal(result.changes[0].effect, 1);
});

test('warnings, crossings, the caveat, the disclaimer and the best achievable stay with the result', () => {
  const danger = { code: 'low_bp', lever: 'blood_pressure', severity: 'danger', title: 'Too low', message: 'm' };
  const crossing = { lever: 'weight', field: 'BMI', label: 'BMI', threshold: 25, from_value: 25.1, to_value: 24.9 };
  const result = card({ ...both, safety_warnings: [{ ...danger, severity: 'info' }, danger], small_crossings: [crossing], best_achievable: { ...both.best_achievable, with_your_doctor: ['glucose'] } });
  assert.deepEqual(result.warnings, [danger]);
  assert.deepEqual(result.small_crossings, [crossing]);
  assert.equal(result.high_band_caveat, true);
  assert.equal(result.disclaimer, 'Estimate only.');
  assert.equal(result.best_label, '9%');
  assert.deepEqual(result.with_your_doctor, ['glucose']);
  assert.equal(result.best_achievable_only, false); // an empty or edited draft is never the best achievable
  assert.equal(result.card_version, 'v8');
});

// ---------- inputs ----------

test('relative, percentage, BMI and exact weights all start from the saved weight, which stays as it was', () => {
  const before = structuredClone(checkIn);
  const kg = (weight, baseline = checkIn) => absoluteLevers({ weight }, baseline).weight;
  assert.deepEqual(kg({ delta_kg: -2 }), { kg: 80 });
  assert.deepEqual(kg({ delta_pct: -10 }), { kg: 73.8 });
  assert.deepEqual(kg({ kg: 75 }), { kg: 75 });
  assert.equal(scenarioFor(checkIn, { weight: { kg: 80 } }).weight, 80);
  assert.deepEqual(checkIn, before);
  assert.equal(kg({ delta_kg: -2 }, { ...checkIn, weight: undefined }), undefined); // never made up
});

test('missing and category answers stay missing and categories', () => {
  const noBottom = { ...checkIn, diastolic_bp: undefined };
  assert.deepEqual(absoluteLevers({ blood_pressure: { systolic: 130 } }, noBottom), { blood_pressure: { systolic: 130 } });
  assert.equal('diastolic_bp' in scenarioFor(noBottom, { blood_pressure: { systolic: 130 } }), false);
  const scenario = scenarioFor(checkIn, { cholesterol: { category: 'normal' } });
  assert.equal(scenario.cholesterol_category, 'normal');
  assert.equal(scenario.total_cholesterol, undefined);
  assert.deepEqual(absoluteLevers({ glucose: { category: 'normal' } }, { ...checkIn, diabetes_history: 'yes' }), {}); // managed with a doctor
});

test('a card is only adjusted on the check-in it was scored on', async () => {
  serve([checkIn, { ...checkIn, assessment_id: 'old', weight: 95 }]);
  assert.equal((await loadBaseline('patient', 'old')).weight, 95);
  await assert.rejects(loadBaseline('patient', 'deleted'), /no longer available/);
});

// ---------- which preview wins ----------

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
function queue() {
  const seen = [];
  return { seen, ...createPreviewQueue({ delay: 5, onPending: () => seen.push('pending'), onResult: (value) => seen.push(value), onFailure: () => seen.push('failed') }) };
}
/** A request answered by hand. */
function request() {
  const made = { calls: 0 };
  made.task = (signal) => { made.calls += 1; made.signal = signal; return new Promise((resolve, reject) => Object.assign(made, { resolve, reject })); };
  return made;
}

test('fast taps ask once, for the last value', async () => {
  const { run, seen } = queue();
  const asked = [];
  for (const value of [1, 2, 3]) run(async () => { asked.push(value); return value; });
  await wait(20);
  assert.deepEqual(asked, [3]);
  assert.deepEqual(seen, ['pending', 'pending', 'pending', 3]);
});

test('a late answer or a late failure never replaces a newer one', async () => {
  for (const finish of ['resolve', 'reject']) {
    const { run, seen } = queue();
    const first = request();
    run(first.task); await wait(15);
    run(async () => 'new'); await wait(15);
    assert.equal(first.signal.aborted, true);
    first[finish]('old'); await wait(5);
    assert.deepEqual(seen, ['pending', 'pending', 'new']);
  }
});

test('a failure is reported and can be tried again', async () => {
  const { run, seen } = queue();
  run(async () => { throw new Error('503'); }); await wait(15);
  run(async () => 'ok'); await wait(15);
  assert.deepEqual(seen, ['pending', 'failed', 'pending', 'ok']);
});

test('cancelling drops the waiting request and the answer on its way', async () => {
  const { run, cancel, seen } = queue();
  const waiting = request();
  run(waiting.task); cancel(); await wait(15);
  assert.equal(waiting.calls, 0);
  const sent = request();
  run(sent.task); await wait(15); cancel(); sent.resolve('old'); await wait(5);
  assert.deepEqual(seen, ['pending', 'pending']);
});
