import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { createServer } from 'vite';

// Use Vite's TS loader, without opening a port or starting the web app.
const vite = await createServer({
  configFile: false,
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
});
after(() => vite.close());
const { explanationMatches, deriveAgreement } = await vite.ssrLoadModule('/src/pages/domain-expert/explanations.ts');
const { studyOf } = await vite.ssrLoadModule('/src/pages/domain-expert/studies.ts');
const MODEL = 'logistic_regression';

function explanation(shap = {}, lime = {}) {
  const rows = (values) => studyOf(MODEL).inputs.map((feature) => ({ feature, value: values[feature] ?? 0 }));
  return {
    shap: { base_value: 0.1, final_value: 0.1, contributions: rows(shap) },
    lime: { contributions: rows(lime) },
  };
}

test('the saved baseline and contributions must reconstruct the displayed assessment', () => {
  const xai = explanation({ age: 0.0234, bmi: -0.0233 });
  assert.ok(explanationMatches(xai, 0.1, MODEL)); // legacy four-decimal rounding
  assert.equal(explanationMatches(xai, 0.8, MODEL), false);
  xai.shap.base_value = 0.8;
  assert.equal(explanationMatches(xai, 0.1, MODEL), false);
});

test('missing, duplicate and non-finite features cannot masquerade as zero', () => {
  for (const method of ['shap', 'lime']) {
    const xai = explanation();
    const rows = xai[method].contributions;
    rows[0].value = NaN;
    assert.equal(explanationMatches(xai, 0.1, MODEL), false);
    rows[0] = rows[1];
    assert.equal(explanationMatches(xai, 0.1, MODEL), false);
    rows.shift();
    assert.equal(explanationMatches(xai, 0.1, MODEL), false);
  }
});

test('agreement excludes neutral and near-zero pairs and matches by feature name', () => {
  assert.deepEqual(deriveAgreement(explanation()), { level: 'Unavailable', matchCount: 0, comparable: 0, conflicts: [] });
  const xai = explanation(
    { age: 0.03, glucose: -0.03, bmi: 0.001, sex: 0 },
    { age: 0.01, glucose: 0.04, bmi: -0.1, sex: -0.2 },
  );
  xai.lime.contributions.reverse();
  assert.deepEqual(deriveAgreement(xai), { level: 'Moderate', matchCount: 1, comparable: 2, conflicts: ['glucose'] });
});
