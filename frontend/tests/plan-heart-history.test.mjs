import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { createServer } from 'vite';

const vite = await createServer({ configFile: false, server: { middlewareMode: true, hmr: false, ws: false, watch: null }, optimizeDeps: { noDiscovery: true } });
after(() => vite.close());
const { heartHistoryOf } = await vite.ssrLoadModule('/src/pages/patient/action-plan/heartHistory.ts');
const of = (earlier_heart_disease, earlier_stroke) => heartHistoryOf({ earlier_heart_disease, earlier_stroke });

test('the plan asks about heart disease and stroke only when the check-in does not say', () => {
  assert.deepEqual([of('yes', 'no'), of('no', 'yes'), of('yes', null)], [true, true, true]);
  assert.equal(of('no', 'no'), false);
  assert.deepEqual([of(null, null), of('no', null), heartHistoryOf(null), heartHistoryOf(undefined)], [undefined, undefined, undefined, undefined]);
});
