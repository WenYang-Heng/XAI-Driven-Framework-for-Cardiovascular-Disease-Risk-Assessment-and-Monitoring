import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { createServer } from 'vite';

const vite = await createServer({
  configFile: false,
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
});
after(() => vite.close());
const { assessmentProblems, firstProblemStep, cholesterolCategoryFor } = await vite.ssrLoadModule('/src/pages/patient/assessment/assessmentModel.ts');

const good = { age: 58, heightCm: 170, weightKg: 88.5, systolicBp: 152, diastolicBp: 94 };

test('values the server accepts have no problems', () => {
  assert.deepEqual(assessmentProblems(good), {});
  assert.equal(firstProblemStep({}), null);
  assert.deepEqual(assessmentProblems({ ...good, systolicBp: 235, diastolicBp: 130 }), {});
});

test('empty, out-of-range and part-year values say what to do', () => {
  const problems = assessmentProblems({ ...good, age: 5, heightCm: NaN, weightKg: 900 });
  assert.equal(problems.age, 'Enter a value from 18 to 120 years.');
  assert.equal(problems.heightCm, 'Enter your height.');
  assert.match(problems.weightKg, /20 to 350 kg/);
  assert.match(assessmentProblems({ ...good, age: 58.5 }).age, /whole years/);
});

test('the lower blood pressure number must be smaller, and its step is found', () => {
  const problems = assessmentProblems({ ...good, systolicBp: 90, diastolicBp: 120 });
  assert.match(problems.diastolicBp, /smaller than the upper number/);
  assert.equal(firstProblemStep(problems), 1);
  assert.equal(firstProblemStep({ ...problems, age: 'x' }), 0);
});

test('an exact cholesterol is shown in the right range', () => {
  assert.deepEqual([199, 200, 239, 240].map(cholesterolCategoryFor), ['normal', 'above_normal', 'above_normal', 'well_above_normal']);
});
