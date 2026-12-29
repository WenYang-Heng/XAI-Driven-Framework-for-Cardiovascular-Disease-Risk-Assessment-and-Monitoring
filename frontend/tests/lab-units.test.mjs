import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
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
const labs = await vite.ssrLoadModule('/src/lib/labUnits.ts');
const { withLabUnits } = await vite.ssrLoadModule('/src/pages/domain-expert/utils.ts');
const { featureMeta } = await vite.ssrLoadModule('/src/pages/domain-expert/constants.ts');
const { QuickAssessmentForm } = await vite.ssrLoadModule('/src/pages/domain-expert/components/QuickAssessmentForm.tsx');
const { CARD_CUT_OFFS } = await vite.ssrLoadModule('/src/pages/patient/action-plan/targets.ts');
const { RANGES, stepCholesterol } = await vite.ssrLoadModule('/src/pages/patient/chatbot/what-if/fineTune.ts');

test('a typed mmol/L value becomes the mg/dL the model expects, and comes back the same', () => {
  assert.equal(labs.toMgdl('tot_chol', '6.4'), 247.5);
  assert.equal(labs.toMgdl('glucose', '5.4'), 97.3);
  assert.equal(labs.toMgdl('sys_bp', '152'), 152); // other readings are not touched
  for (let tenths = 25; tenths <= 180; tenths += 1) {
    const typed = tenths / 10;
    assert.equal(labs.toMmol('tot_chol', labs.toMgdl('tot_chol', String(typed))), typed);
    assert.equal(labs.toMmol('glucose', labs.toMgdl('glucose', String(typed))), typed);
  }
});

test('the limits a form shows are values it accepts', () => {
  for (const key of ['tot_chol', 'hdl', 'glucose']) {
    const { min, max } = featureMeta[key];
    const [low, high] = labs.typedLimits(key, [min, max]);
    assert.ok(labs.toMgdl(key, String(low)) >= min, `${key} ${low}`);
    assert.ok(labs.toMgdl(key, String(high)) <= max, `${key} ${high}`);
  }
  assert.deepEqual(labs.typedLimits('glucose', [40, 500]), [2.3, 27.7]);
  assert.deepEqual(labs.typedLimits('sys_bp', [70, 300]), [70, 300]);
});

test('a value typed in mg/dL by mistake is always outside the limits', () => {
  for (const key of ['tot_chol', 'hdl', 'glucose']) {
    const { min, max } = featureMeta[key];
    assert.ok(min > labs.typedLimits(key, [min, max])[1]);
  }
});

test('the cut-offs on screen agree with the ones the score uses', () => {
  assert.equal(labs.cholesterolText(CARD_CUT_OFFS.cholesterol), '5.2 mmol/L');
  assert.ok(labs.toMgdl('tot_chol', '5.2') >= CARD_CUT_OFFS.cholesterol && labs.toMgdl('tot_chol', '5.1') < CARD_CUT_OFFS.cholesterol);
  assert.ok(labs.toMgdl('glucose', '7.0') >= 126 && labs.toMgdl('glucose', '6.9') < 126);
  assert.ok(labs.toMgdl('glucose', '5.6') >= 100 && labs.toMgdl('glucose', '5.5') < 100);
});

test('model comments saved before the change are shown in mmol/L', () => {
  assert.equal(withLabUnits('Total cholesterol of 247.5 mg/dL is high (>= 240 mg/dL).'), 'Total cholesterol of 6.4 mmol/L is high (>= 6.2 mmol/L).');
  const today = 'Total cholesterol of 6.4 mmol/L is high (6.2 mmol/L or higher).';
  assert.equal(withLabUnits(today), today);
});

test('the clinician form asks for labs in mmol/L, with no unit to choose', () => {
  const html = renderToStaticMarkup(createElement(QuickAssessmentForm, { clinicianId: 'c', inputs: ['tot_chol', 'hdl', 'glucose', 'sys_bp'], onCompleted() {}, onCancel() {} }));
  assert.equal(html.match(/mmol\/L/g).length, 3); // one beside each lab field
  assert.doesNotMatch(html, /mg\/dL/);
});

test('each tap moves cholesterol by 0.2 mmol/L and can cross the score milestone', () => {
  const seen = [];
  for (let mgdl = 240; mgdl !== null; mgdl = stepCholesterol(mgdl, -1)) seen.push(mgdl);
  assert.deepEqual(seen.slice(0, 7).map((mgdl) => labs.toMmol('tot_chol', mgdl)), [6.2, 6, 5.8, 5.6, 5.4, 5.2, 5]);
  assert.ok(seen[5] >= CARD_CUT_OFFS.cholesterol && seen[6] < CARD_CUT_OFFS.cholesterol);
  assert.ok(seen.every((mgdl) => mgdl >= RANGES.cholesterol[0] && Number.isInteger(mgdl)));
  assert.equal(stepCholesterol(RANGES.cholesterol[1], 1), null); // nothing the chat would refuse
});

test('no screen mentions mg/dL', () => {
  const files = readdirSync('src', { recursive: true }).filter((name) => /\.(tsx?|jsx?)$/.test(name) && !name.endsWith('lib/labUnits.ts'));
  const found = files.flatMap((name) =>
    readFileSync(join('src', name), 'utf8').split(/\r?\n/)
      .map((line, index) => [`${name}:${index + 1}`, line.replace(/\/\/.*$/, '')])
      .filter(([, line]) => /mg\/dL/i.test(line) && !/^\s*(\/?\*|\/\*)/.test(line) && !line.includes('.replace('))
      .map(([place]) => place),
  );
  assert.deepEqual(found, []);
});
