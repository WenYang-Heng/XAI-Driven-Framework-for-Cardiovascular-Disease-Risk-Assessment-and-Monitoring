import assert from 'node:assert/strict';
import { after, afterEach, test } from 'node:test';
import { createServer } from 'vite';

const vite = await createServer({
  configFile: false,
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
});
after(() => vite.close());
const { loadStart, scenarioFor, withLever } = await vite.ssrLoadModule('/src/pages/patient/chatbot/what-if/fineTune.ts');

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
