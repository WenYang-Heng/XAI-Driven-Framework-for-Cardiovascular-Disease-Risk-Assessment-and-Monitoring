import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { after, test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';

const vite = await createServer({
  configFile: false,
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
});
after(() => vite.close());
const FOLDER = '/src/pages/patient/chatbot/what-if';
const { FACTORS, bpPreset, factorSummary, factorValues, stepFactor } = await vite.ssrLoadModule(`${FOLDER}/factorValues.ts`);
const { FactorControls } = await vite.ssrLoadModule(`${FOLDER}/FactorControls.tsx`);
const { InlineControls } = await vite.ssrLoadModule(`${FOLDER}/InlineControls.tsx`);
const { SimulatorActions } = await vite.ssrLoadModule(`${FOLDER}/SimulatorActions.tsx`);
const { ScenarioBreakdown, ScenarioChanges } = await vite.ssrLoadModule(`${FOLDER}/ScenarioBreakdown.tsx`);
const { compareScenarios, scenariosFrom } = await vite.ssrLoadModule(`${FOLDER}/scenarios.ts`);
const { SHOW_HOW_TO_GET_THERE } = await vite.ssrLoadModule(`${FOLDER}/whatIfText.ts`);
const { resultInsight, worthReaching } = await vite.ssrLoadModule(`${FOLDER}/simulationInsights.ts`);
const { absoluteLevers, liveCard, scenarioFor, withLever } = await vite.ssrLoadModule(`${FOLDER}/fineTune.ts`);

const exact = {
  age: 62, sex: 'male', height_cm: 170, weight: 82, bp_input_type: 'exact', systolic_bp: 150, diastolic_bp: 92, cholesterol_input_type: 'exact',
  total_cholesterol: 240, glucose_category: 'normal', diabetes_history: 'no', smoking_status: 'yes', cigarettes_per_day: '10_or_more',
};
const category = {
  ...exact, height_cm: undefined, weight: undefined, weight_category: 'overweight', diastolic_bp: undefined,
  cholesterol_input_type: 'category', total_cholesterol: undefined, cholesterol_category: 'above_normal',
};
const controls = (factors, baseline = exact, levers = {}) =>
  renderToStaticMarkup(createElement(FactorControls, { factors, baseline, levers, setLever: () => {} }));
const text = (html) => html.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ');

// ---------- the controls ----------

test('the view decides which factors are shown, and in which order', () => {
  assert.deepEqual(FACTORS, ['smoking', 'weight', 'blood_pressure', 'cholesterol', 'glucose']);
  const two = text(controls(['weight', 'smoking']));
  assert.ok(two.indexOf('Weight') < two.indexOf('Smoking'));
  assert.doesNotMatch(two, /Blood pressure|Cholesterol|Blood sugar/);
  const all = text(controls(FACTORS));
  for (const name of ['Smoking', 'Weight', 'Blood pressure', 'Cholesterol', 'Blood sugar']) assert.match(all, new RegExp(name));
});

test('category answers get category controls, and nothing missing is filled in', () => {
  const shown = text(controls(FACTORS, category));
  assert.match(shown, /Weight group/);
  assert.match(shown, /Bottom number not entered/);
  assert.match(shown, /Borderline/);
  assert.doesNotMatch(shown, / kg|mg\/dL|Diastolic/);
  const values = factorValues(category, {});
  assert.deepEqual([values.kg, values.bmi, values.diastolic, values.mgdl], [null, null, null, null]);
  for (const control of ['weight', 'diastolic', 'cholesterol']) assert.equal(stepFactor(category, {}, control, -1), null);
});

test('diabetes keeps blood sugar with the doctor; a non-smoker has nothing to quit', () => {
  assert.match(text(controls(['glucose'], { ...exact, diabetes_history: 'yes' })), /Managed with your doctor/);
  assert.doesNotMatch(controls(['glucose'], { ...exact, diabetes_history: 'yes' }), /<button/);
  assert.doesNotMatch(controls(['smoking'], { ...exact, smoking_status: 'no' }), /<button/);
});

// ---------- the compact controls on a result card ----------

const inline = (factors, baseline = exact, levers = {}) => renderToStaticMarkup(createElement(InlineControls, { factors, baseline, levers, setLever: () => {} }));

test('the card shows only its own factors, without goals, milestones or notes', () => {
  const html = inline(['smoking', 'weight'], { ...exact, cigarettes_per_day: 'under_10' }, { smoking: { action: 'quit' }, weight: { kg: 80 } });
  assert.match(text(html), /Smoking.*Keep.*Quit.*Weight.*80 kg/);
  assert.doesNotMatch(text(html), /Goal|milestone|BMI|your check-in|only counts|Blood pressure|Cholesterol|Blood sugar/);
  assert.match(html, /aria-pressed="true"[^>]*>(?:(?!<\/button>).)*Quit/);
});

test('a control stays when its change is taken back, so it can be tried again', () => {
  assert.match(text(inline(['smoking', 'weight'], exact, {})), /Smoking.*Weight.*82 kg/);
});

test('compact controls have the same names, steps and limits as the full ones', () => {
  const names = (html) => [...html.matchAll(/aria-label="((?:Lower|Raise)[^"]*)"/g)].map(([, name]) => name);
  const stopped = (html) => [...html.matchAll(/<button[^>]*aria-label="((?:Lower|Raise)[^"]*)"[^>]*disabled=""/g)].map(([, name]) => name);
  for (const baseline of [exact, category, { ...exact, weight: 31, systolic_bp: 74, diastolic_bp: 72, total_cholesterol: 85 }]) {
    assert.deepEqual(names(inline(FACTORS, baseline)), names(controls(FACTORS, baseline)));
    assert.deepEqual(stopped(inline(FACTORS, baseline)), stopped(controls(FACTORS, baseline)));
  }
});

test('category answers get one list each, with the value in play chosen and nothing made up', () => {
  const html = inline(['cholesterol', 'weight', 'glucose'], category, { cholesterol: { category: 'normal' } });
  assert.equal(html.split('<select').length - 1, 3);
  assert.match(html, /<option value="normal" selected="">Normal<\/option>/);
  assert.match(html, /<option value="overweight" selected="">Overweight<\/option>/);
  assert.doesNotMatch(text(html), /\d+ (kg|mg\/dL)/);
  // An answer that was never given is shown as such, not as the first one in the list.
  assert.match(inline(['glucose'], { ...exact, glucose_category: 'unknown' }), /<option value="" selected=""[^>]*>Not entered<\/option>/);
});

test('blood pressure keeps a missing bottom number missing', () => {
  const html = text(inline(['blood_pressure'], category));
  assert.match(html, /150/);
  assert.match(html, /Bottom number not entered/);
});

// ---------- one tap ----------

test('a tap moves one step from the value in play, and back to the saved value is no change', () => {
  const step = (levers, control, sign) => {
    const next = stepFactor(exact, levers, control, sign);
    return withLever(levers, next.factor, next.spec, exact);
  };
  let levers = step({}, 'weight', -1);
  assert.deepEqual(levers, { weight: { kg: 80 } });
  levers = step(levers, 'weight', -1);
  assert.deepEqual(levers, { weight: { kg: 78 } });
  levers = step(levers, 'cholesterol', 1);
  assert.deepEqual(levers, { weight: { kg: 78 }, cholesterol: { mgdl: 248 } }); // 6.2 -> 6.4 mmol/L
  assert.deepEqual(step(step(levers, 'weight', 1), 'weight', 1), { cholesterol: { mgdl: 248 } });
  const other = { ...exact, total_cholesterol: 238 }; // 6.2 mmol/L as well
  const down = stepFactor(other, {}, 'cholesterol', -1);
  assert.deepEqual(stepFactor(other, { cholesterol: down.spec }, 'cholesterol', 1).spec, { mgdl: 238 });
  assert.equal(exact.weight, 82);
});

test('blood pressure keeps the number that was not touched, and a missing one stays missing', () => {
  assert.deepEqual(stepFactor(exact, {}, 'systolic', -1), { factor: 'blood_pressure', spec: { systolic: 145, diastolic: 92 } });
  assert.deepEqual(stepFactor(exact, {}, 'diastolic', -1), { factor: 'blood_pressure', spec: { systolic: 150, diastolic: 87 } });
  const { factor, spec } = stepFactor(category, {}, 'systolic', -1);
  assert.deepEqual(spec, { systolic: 145 });
  assert.equal('diastolic_bp' in scenarioFor(category, { [factor]: spec }), false);
});

test('no step leaves the range the chat accepts, or puts the bottom number above the top one', () => {
  const low = { ...exact, weight: 31, systolic_bp: 74, diastolic_bp: 72, total_cholesterol: 85 };
  const high = { ...exact, weight: 249, systolic_bp: 258, diastolic_bp: 138, total_cholesterol: 495 };
  for (const control of ['weight', 'systolic', 'cholesterol']) {
    assert.equal(stepFactor(low, {}, control, -1), null, control);
    assert.equal(stepFactor(high, {}, control, 1), null, control);
  }
  assert.equal(stepFactor(low, {}, 'diastolic', 1), null);
  assert.equal(stepFactor(high, {}, 'diastolic', 1), null);
  assert.equal(stepFactor({ ...exact, systolic_bp: 95, diastolic_bp: 91 }, {}, 'systolic', -1), null);
});

test('a blood pressure target never raises a reading', () => {
  assert.deepEqual(bpPreset(exact, {}, 'target'), { systolic: 139, diastolic: 89 });
  assert.deepEqual(bpPreset({ ...exact, systolic_bp: 120, diastolic_bp: 92 }, {}, 'target'), { systolic: 120, diastolic: 89 });
  assert.deepEqual(bpPreset({ ...exact, diastolic_bp: 104 }, {}, 'below_100'), { systolic: 150, diastolic: 99 });
});

// The preset button, and a chat card about "my blood pressure target" opened for adjusting: the same rule.
const targetFor = (baseline) => [bpPreset(baseline, {}, 'target'), absoluteLevers({ blood_pressure: { target: true } }, baseline).blood_pressure];

test('a target never makes up a bottom number that was not entered', () => {
  for (const [systolic, expected] of [[150, 139], [120, 120], [85, 85]]) {
    const baseline = { ...exact, systolic_bp: systolic, diastolic_bp: undefined };
    for (const spec of targetFor(baseline)) {
      assert.deepEqual(spec, { systolic: expected }, `${systolic}/not entered`);
      assert.equal('diastolic_bp' in scenarioFor(baseline, { blood_pressure: spec }), false);
    }
  }
  // The same when only a top number is being tried on an answer given as a category.
  const asCategory = { ...exact, bp_input_type: 'category', bp_category: 'above_normal', systolic_bp: undefined, diastolic_bp: undefined };
  assert.deepEqual(bpPreset(asCategory, { blood_pressure: { systolic: 150 } }, 'target'), { systolic: 139 });
});

test('a target is always a possible reading, and never above the one entered', () => {
  for (const diabetes_history of ['no', 'yes']) {
    for (let systolic = 70; systolic <= 260; systolic += 1) {
      for (const diastolic of [undefined, 40, 60, systolic - 1]) {
        if (diastolic !== undefined && (diastolic < 40 || diastolic > 140 || diastolic >= systolic)) continue;
        for (const spec of targetFor({ ...exact, diabetes_history, systolic_bp: systolic, diastolic_bp: diastolic })) {
          assert.ok(spec.systolic <= systolic, `${systolic}/${diastolic}`);
          assert.equal(spec.diastolic === undefined, diastolic === undefined);
          if (diastolic !== undefined) assert.ok(spec.diastolic < spec.systolic && spec.diastolic <= diastolic, `${systolic}/${diastolic}`);
        }
      }
    }
  }
});

test('with no reading at all, or only a category, the target itself is the reading to try', () => {
  const none = { ...exact, systolic_bp: undefined, diastolic_bp: undefined };
  for (const baseline of [{ ...none, bp_input_type: 'category', bp_category: 'above_normal' }, { ...none, bp_input_type: 'unknown' }]) {
    for (const spec of targetFor(baseline)) assert.deepEqual(spec, { systolic: 139, diastolic: 89 });
    for (const spec of targetFor({ ...baseline, diabetes_history: 'yes' })) assert.deepEqual(spec, { systolic: 139, diastolic: 79 });
  }
});

test('diabetes has its own target', () => {
  for (const spec of targetFor({ ...exact, diabetes_history: 'yes' })) assert.deepEqual(spec, { systolic: 139, diastolic: 79 });
});

// ---------- what a result says ----------

const NAMES = { smoking: 'Smoking', weight: 'Body weight', cholesterol: 'Cholesterol level', blood_pressure: 'Blood pressure', glucose: 'Blood glucose' };
/** A result scored in the browser. `alone` is each change's own estimate; `effects` which way the score moved. */
function result(baseline, scenario, alone, effects, more = {}) {
  return {
    levers: Object.fromEntries(Object.keys(alone).map((factor) => [factor, {}])), best_achievable_only: false, warnings: [], change_direction: Math.sign(scenario - baseline),
    baseline_label: `${Math.round(baseline)}%`, scenario_label: `${Math.round(scenario)}%`,
    changes: Object.keys(alone).map((lever, index) => ({ lever, label: NAMES[lever], rank: index + 1, effect: effects[lever] })),
    estimates: { baseline, scenario, alone }, ...more,
  };
}

test('one change of two does all the work: says so with the estimate it gives', () => {
  const said = resultInsight(result(36.1, 24.2, { smoking: 24.2, weight: 36.1 }, { smoking: -1, weight: 0 }));
  assert.equal(said, 'Quitting smoking alone gives the same estimate of 24%. Changing your weight as well keeps it there, but can still matter for your health.');
});

test('a single change needs no extra line, unless the estimate stays where it was', () => {
  assert.equal(resultInsight(result(36.1, 24.2, { smoking: 24.2 }, { smoking: -1 })), null);
  assert.match(resultInsight(result(36.1, 36.1, { weight: 36.1 }, { weight: 0 })), /moves in steps/);
  // The server knows the reason for this patient: that is used instead.
  assert.equal(resultInsight(result(36.1, 36.1, { weight: 36.1 }, { weight: 0 }, { unchanged: ['Your BMI stays above 25.'] })), 'Your BMI stays above 25.');
});

test('nothing moves: says so once, and never that the changes are useless', () => {
  const said = resultInsight(result(36.1, 36.1, { weight: 36.1, cholesterol: 36.1 }, { weight: 0, cholesterol: 0 }));
  assert.match(said, /Your estimate stays the same with these changes/);
  assert.match(said, /can still make a difference to your heart/);
});

test('the biggest difference is named only when there is one; equal ones are called equal', () => {
  assert.equal(
    resultInsight(result(45, 15.2, { glucose: 20.1, smoking: 33.2 }, { glucose: -1, smoking: -1 })),
    'Changing your blood sugar makes the biggest difference. On its own, it brings your estimate to 20%.',
  );
  assert.equal(
    resultInsight(result(36.1, 15.2, { smoking: 24.2, cholesterol: 24.2 }, { smoking: -1, cholesterol: -1 })),
    'Quitting smoking alone or changing your cholesterol alone gives the same estimate of 24%.',
  );
  // 24.4 and 23.6 both show as 24%: no winner by a difference nobody can see.
  assert.match(resultInsight(result(36.1, 15.2, { smoking: 23.6, cholesterol: 24.4 }, { smoking: -1, cholesterol: -1 })), /gives the same estimate of 24%/);
  // Two of three share the first place.
  assert.equal(
    resultInsight(result(60, 15.2, { smoking: 40, cholesterol: 40, glucose: 50 }, { smoking: -1, cholesterol: -1, glucose: -1 })),
    'Quitting smoking and changing your cholesterol make the biggest difference. Each one alone brings your estimate to 40%.',
  );
});

test('changes that go against each other are both named, and cancelling out is said', () => {
  const effects = { smoking: -1, cholesterol: 1 };
  assert.equal(resultInsight(result(24.2, 15.2, { smoking: 10, cholesterol: 36.1 }, effects)), 'Quitting smoking lowers your estimate, but changing your cholesterol raises it.');
  assert.equal(
    resultInsight(result(24.2, 24.2, { smoking: 15.2, cholesterol: 36.1 }, effects)),
    'Quitting smoking lowers your estimate, but changing your cholesterol raises it. Together they cancel out on this score.',
  );
});

test('changes for the worse are never presented as progress', () => {
  const said = resultInsight(result(15.2, 36.1, { cholesterol: 24.2, weight: 24.2 }, { cholesterol: 1, weight: 1 }));
  assert.equal(said, 'Each of these changes raises your estimate.');
});

test('an unsafe scenario, the best achievable and an empty draft get no insight', () => {
  const danger = [{ code: 'low_bp', lever: 'blood_pressure', severity: 'danger', title: 'Too low', message: 'm' }];
  const figures = [36.1, 24.2, { smoking: 24.2, weight: 36.1 }, { smoking: -1, weight: 0 }];
  assert.equal(resultInsight(result(...figures, { warnings: danger })), null);
  assert.equal(resultInsight(result(...figures, { best_achievable_only: true })), null);
  assert.equal(resultInsight(result(36.1, 36.1, {}, {})), null);
});

test('a chat card has no single estimates: says which change counts, without a figure', () => {
  const typed = (effects, more = {}) => ({ ...result(36.1, 24.2, Object.fromEntries(Object.keys(effects).map((factor) => [factor, 0])), effects), estimates: undefined, moved: ['server'], unchanged: [], ...more });
  assert.equal(resultInsight(typed({ smoking: -1, weight: 0 })), "Quitting smoking accounts for the reduction in this estimate. Changing your weight doesn't move it, but can still matter for your health.");
  assert.equal(resultInsight(typed({ smoking: -1, weight: 0, cholesterol: 0 })), "Quitting smoking accounts for the reduction in this estimate. Changing your weight and changing your cholesterol don't move it, but can still matter for your health.");
  assert.equal(resultInsight(typed({ smoking: -1, cholesterol: -1 })), 'Quitting smoking and changing your cholesterol each lower your estimate.');
  assert.equal(resultInsight(typed({ smoking: -1, cholesterol: 1 })), 'Quitting smoking lowers your estimate, but changing your cholesterol raises it.');
  assert.match(resultInsight(typed({ smoking: -1, cholesterol: 1 }, { change_direction: 0 })), /cancel out/);
  assert.match(resultInsight(typed({ weight: 0, cholesterol: 0 }, { change_direction: 0, moved: [], unchanged: ['Because.'] })), /^Your estimate stays the same with these changes/);
});

test('a chat stored before the effects were kept uses its own sentences', () => {
  const typed = { ...result(36.1, 24.2, { smoking: 0, weight: 0 }, {}), estimates: undefined, moved: ['Quitting smoking lowers your estimate.'], unchanged: ['Your BMI stays above 25.'] };
  assert.equal(resultInsight(typed), 'Quitting smoking lowers your estimate.');
  assert.equal(resultInsight({ ...typed, moved: undefined, unchanged: undefined }), null); // a chat stored before these existed
  assert.equal(resultInsight({ ...typed, moved: [], change_direction: 0 }), 'Your BMI stays above 25.');
});

test('three changes, and two that only look equal, are worded for what they are', () => {
  assert.equal(
    resultInsight(result(60, 15.2, { smoking: 40, cholesterol: 40, glucose: 40 }, { smoking: -1, cholesterol: -1, glucose: -1 })),
    'Quitting smoking, changing your cholesterol and changing your blood sugar each bring your estimate to 40% on their own.',
  );
  assert.equal(
    resultInsight(result(36.1, 24.2, { smoking: 24.4, weight: 36.1 }, { smoking: -1, weight: 0 })),
    'Quitting smoking alone gives about the same estimate of 24%. Changing your weight as well keeps it there, but can still matter for your health.',
  );
});

test('estimates that do not fit together get no explanation', () => {
  // Only smoking moves the score, but alone it does not give the combined result: say nothing rather than something wrong.
  assert.equal(resultInsight(result(36.1, 20, { smoking: 24.2, weight: 36.1 }, { smoking: -1, weight: 0 })), null);
});

// ---------- what may be worked towards ----------

const point = (percentage) => ({ risk_score: percentage / 100, risk_percentage: percentage, risk_category: percentage >= 20 ? 'high' : percentage >= 10 ? 'moderate' : 'low' });
/** A preview scored in the browser: `levers` on `baseline`, from one estimate to another. */
function preview(levers, now, next, { baseline = exact, warnings = [] } = {}) {
  const changes = Object.keys(levers).map((lever, index) => ({ lever, label: NAMES[lever], from_value: 'a', to_value: 'b', risk_score_alone: next / 100, effect: -(Math.sign(now - next)) || 0, rank: index + 1, small_crossing: false }));
  return liveCard({ card_version: 'v8', baseline: point(now), scenario: point(next), best_achievable: { ...point(9), with_your_doctor: [] }, changes, small_crossings: [], safety_warnings: warnings, disclaimer: 'd' }, { assessment_id: 'a', assessed_at: null }, levers, baseline);
}
const low = { code: 'low_bp', lever: 'blood_pressure', severity: 'danger', title: 'Too low', message: 'm' };

test('only a healthier scenario is something to work towards', () => {
  assert.equal(worthReaching(preview({ smoking: { action: 'quit' } }, 36, 24)), true);
  assert.equal(worthReaching(preview({ weight: { kg: 80 } }, 36, 36)), true); // healthy, but no cut-off crossed
  assert.equal(worthReaching(preview({ blood_pressure: { systolic: 150, diastolic: 105 } }, 36, 57)), false);
  assert.equal(worthReaching(preview({ weight: { kg: 90 } }, 36, 36)), false); // worse, though the score does not see it
  assert.equal(worthReaching(preview({ smoking: { action: 'quit' }, cholesterol: { mgdl: 260 } }, 36, 24)), false);
  assert.equal(worthReaching(preview({ blood_pressure: { systolic: 85, diastolic: 50 } }, 36, 36, { warnings: [low] })), false);
});

test('a change for the worse is told from the saved value, and never guessed when there is none', () => {
  const worse = (levers, baseline = exact) => preview(levers, 36, 36, { baseline }).changes.map((change) => change.worse);
  assert.deepEqual(worse({ blood_pressure: { systolic: 160, diastolic: 92 } }), [true]);
  assert.deepEqual(worse({ blood_pressure: { systolic: 140, diastolic: 92 } }), [false]);
  assert.deepEqual(worse({ glucose: { category: 'well_above_normal' } }), [true]);
  assert.deepEqual(worse({ cholesterol: { category: 'normal' } }), [false]); // from 240 mg/dL
  assert.deepEqual(worse({ cholesterol: { category: 'well_above_normal' } }, category), [true]);
  assert.deepEqual(worse({ weight: { category: 'obese' } }, category), [true]);
  assert.deepEqual(worse({ weight: { kg: 60 } }, { ...exact, weight: 50 }), [false]); // up to a healthy weight
  assert.deepEqual(worse({ cholesterol: { mgdl: 260 } }, { ...exact, cholesterol_input_type: 'unknown', total_cholesterol: undefined }), [false]);
  assert.deepEqual(worse({ blood_pressure: { systolic: 139, diastolic: 89 } }, { ...exact, bp_input_type: 'unknown', systolic_bp: undefined, diastolic_bp: undefined }), [false]);
});

test('a number tried on an answer given as a category is judged by the range it falls in', () => {
  const worse = (lever, spec, saved) => {
    const card = preview({ [lever]: spec }, 36, 36, { baseline: { ...exact, ...saved } });
    assert.equal(worthReaching(card), !card.changes[0].worse); // same estimate, no warning: only this decides
    return card.changes[0].worse;
  };
  const asCategory = (cholesterol_category) => ({ cholesterol_input_type: 'category', total_cholesterol: undefined, cholesterol_category });
  for (const [saved, mgdl, expected] of [
    ['above_normal', 260, true], ['above_normal', 190, false], ['above_normal', 239, false], ['above_normal', 240, true],
    ['normal', 220, true], ['normal', 199, false], ['well_above_normal', 220, false], ['well_above_normal', 300, false],
  ]) assert.equal(worse('cholesterol', { mgdl }, asCategory(saved)), expected, `${saved} -> ${mgdl}`);
  // Both exact: compared as numbers. An exact one against a category: by range. Unknown: never guessed.
  assert.equal(worse('cholesterol', { mgdl: 260 }, { total_cholesterol: 240 }), true);
  assert.equal(worse('cholesterol', { category: 'well_above_normal' }, { total_cholesterol: 220 }), true);
  assert.equal(worse('cholesterol', { category: 'above_normal' }, { total_cholesterol: 260 }), false);
  assert.equal(worse('cholesterol', { mgdl: 260 }, { cholesterol_input_type: 'unknown', total_cholesterol: undefined }), false);
  // Weight group with a known height (170 cm: BMI 25 is 72.3 kg, BMI 30 is 86.7 kg)
  const group = (weight_category) => ({ weight: undefined, weight_category });
  for (const [saved, kg, expected] of [['healthy', 80, true], ['healthy', 70, false], ['overweight', 90, true], ['overweight', 80, false], ['obese', 110, false], ['unsure', 110, false]]) {
    assert.equal(worse('weight', { kg }, group(saved)), expected, `${saved} -> ${kg} kg`);
  }
});

test('the controls and the chat call the same changes worse (one table for both)', () => {
  const { patient, cases } = JSON.parse(readFileSync(new URL('../../server-api/tests/worse_cases.json', import.meta.url), 'utf8'));
  assert.ok(cases.length > 30);
  for (const { lever, saved, change, worse } of cases) {
    const baseline = { ...patient, ...saved };
    const card = preview(absoluteLevers({ [lever]: change }, baseline), 36, 36, { baseline });
    assert.equal(card.changes[0].worse, worse, `${lever} ${JSON.stringify(saved)} -> ${JSON.stringify(change)}`);
  }
});

test('the simulator offers coaching by the same rule, and nothing on an old result', () => {
  const html = (card, state = {}) => renderToStaticMarkup(createElement(SimulatorActions, { card, changed: card.changes.length > 0, settled: true, busy: false, onShow() {}, onAsk() {}, ...state }));
  const on = (markup, name) => !new RegExp(`disabled=""[^>]*>(?:(?!</button>).)*${name}`).test(markup);
  const ask = (card, state) => html(card, state).includes('How do I get there') && on(html(card, state), 'How do I get there');
  for (const card of [preview({ smoking: { action: 'quit' } }, 36, 24), preview({ weight: { kg: 80 } }, 36, 36)]) {
    assert.equal(worthReaching(card), true);
    assert.equal(ask(card), SHOW_HOW_TO_GET_THERE); // the button can be switched off
  }
  for (const card of [preview({ blood_pressure: { systolic: 150, diastolic: 105 } }, 36, 57), preview({ weight: { kg: 90 } }, 36, 36)]) assert.equal(worthReaching(card), false);
  assert.equal(ask(preview({ blood_pressure: { systolic: 150, diastolic: 105 } }, 36, 57)), false);
  assert.equal(ask(preview({ weight: { kg: 90 } }, 36, 36)), false);
  assert.equal(ask(preview({ blood_pressure: { systolic: 85, diastolic: 50 } }, 36, 36, { warnings: [low] })), false);
  assert.equal(on(html(preview({ blood_pressure: { systolic: 85, diastolic: 50 } }, 36, 36, { warnings: [low] })), 'Show in chat'), true); // looking at it is fine
  for (const state of [{ settled: false }, { changed: false }]) {
    assert.equal(ask(preview({ smoking: { action: 'quit' } }, 36, 24), state), false);
    assert.equal(on(html(preview({ smoking: { action: 'quit' } }, 36, 24), state), 'Show in chat'), false);
  }
});

test('the caveat for higher risks stays while either estimate is high, as on the chat cards', () => {
  const caveat = (now, next) => preview({ smoking: { action: 'quit' } }, now, next).high_band_caveat;
  assert.deepEqual([caveat(36, 24), caveat(36, 15), caveat(36, 5), caveat(15, 36)], [true, true, true, true]);
  assert.deepEqual([caveat(15, 9), caveat(9, 5)], [false, false]);
});

// ---------- each change on its own ----------

const TITLES = { smoking: ['smoker (10 or more a day)', 'non-smoker'], weight: ['82 kg', '80 kg'], cholesterol: ['6.2 mmol/L', '4.9 mmol/L'] };
/** A result with an estimate for each change. */
function compared(now, next, alone, more = {}) {
  const changes = Object.keys(alone).map((lever, index) => ({ lever, label: NAMES[lever], from_value: TITLES[lever][0], to_value: TITLES[lever][1], change_text: '', rank: index + 1, small_crossing: false, effect: Math.sign(alone[lever] - now) }));
  return { ...result(now, next, alone, {}), changes, change_text: `${Math.abs(Math.round(next) - Math.round(now))} percentage points ${next < now ? 'lower' : 'higher'}`, ...more };
}
const rows = (card) => [...renderToStaticMarkup(createElement(ScenarioChanges, { card })).matchAll(/<tr[^>]*data-row[^>]*>(.*?)<\/tr>/g)].map(([, row]) => text(row).trim());

test('each change is told on its own, with the difference from now', () => {
  assert.deepEqual(rows(compared(36.1, 24.2, { smoking: 24.2, weight: 36.1 })), ['Quit smoking 12 percentage points lower 24%', 'Weight 82 → 80 kg No change on this score 36%']);
  const rise = rows(compared(24.2, 36.1, { cholesterol: 36.1, weight: 24.4 }));
  assert.match(rise[0], /12 percentage points higher 36%/);
  assert.match(rise[1], /Less than 1 percentage point higher 24%/); // a change smaller than a point is told as it is
});

test('the parts are never added up, and a missing single estimate is not made up', () => {
  const html = text(renderToStaticMarkup(createElement(ScenarioChanges, { card: compared(60, 30, { smoking: 40, cholesterol: 40 }) })));
  assert.match(html, /don&#x27;t add up/);
  assert.deepEqual(rows(compared(36.1, 24.2, { smoking: 24.2 })), ['Quit smoking 12 percentage points lower 24%']); // one change: the result itself
  for (const row of rows({ ...compared(36.1, 24.2, { smoking: 24.2, weight: 36.1 }), estimates: undefined })) assert.doesNotMatch(row, /%/);
});

test('blood pressure steppers name both numbers with their unit', () => {
  const html = text(controls(['blood_pressure']));
  assert.match(html, /Top \(Systolic\).*150 mmHg.*Bottom \(Diastolic\).*92 mmHg.*Target below 140\/90.*Malaysian Hypertension CPG 2018, p\.45/);
});

// ---------- a closed row in the simulator ----------

test('a closed row shows the saved value, and the change when there is one', () => {
  const row = (factor, levers = {}, baseline = exact) => { const { value: _, ...rest } = factorSummary(factor, baseline, levers); return rest; };
  assert.equal(factorSummary('weight', exact, { weight: { kg: 78 } }).value, '78 kg');
  assert.equal(factorSummary('weight', exact, {}).value, '82 kg');
  assert.match(text(controls(['weight'], exact, { weight: { kg: 78 } })), /Your check-in: 82 kg/); // the saved value stays in reach
  // One reading is never called a diagnosis.
  assert.match(text(controls(['glucose'])), /Normal.*Prediabetes range.*Diabetes range/);
  assert.deepEqual(row('smoking'), { text: 'Smoker', changed: false, editable: true });
  assert.deepEqual(row('smoking', { smoking: { action: 'quit' } }), { text: 'Smoker → quit', changed: true, editable: true });
  assert.deepEqual(row('weight', { weight: { kg: 78 } }), { text: '82 → 78 kg', changed: true, editable: true });
  assert.deepEqual(row('blood_pressure', { blood_pressure: { systolic: 139, diastolic: 89 } }), { text: '150/92 → 139/89 mmHg', changed: true, editable: true });
  assert.deepEqual(row('cholesterol'), { text: '6.2 mmol/L', changed: false, editable: true });
  assert.deepEqual(row('glucose', { glucose: { category: 'above_normal' } }), { text: 'Normal → prediabetes range', changed: true, editable: true });
});

test('a closed row never makes up a value, and says what is with the doctor', () => {
  assert.equal(factorSummary('blood_pressure', category, {}).text, '150 mmHg, bottom number not entered');
  assert.equal(factorSummary('weight', category, {}).text, 'Overweight');
  assert.equal(factorSummary('weight', { ...exact, weight: undefined }, {}).text, 'Not entered');
  assert.equal(factorSummary('weight', { ...exact, weight: undefined }, { weight: { category: 'healthy' } }).text, 'Not entered → healthy weight');
  assert.equal(factorSummary('glucose', { ...exact, glucose_category: 'unknown' }, {}).text, 'Not entered');
  assert.deepEqual(factorSummary('glucose', { ...exact, diabetes_history: 'yes' }, {}), { text: 'Managed with your doctor', value: 'Managed with your doctor', changed: false, editable: false });
  assert.deepEqual(factorSummary('smoking', { ...exact, smoking_status: 'no' }, {}), { text: "You don't smoke", value: "You don't smoke", changed: false, editable: false });
});

// ---------- Scenario A and B ----------

const quitCard = () => compared(36.1, 24.2, { smoking: 24.2 });
const loseCard = () => compared(36.1, 36.1, { weight: 36.1 }, { change_text: 'No change on this score', change_direction: 0 });

test('comparing says which estimate is lower, or that they look the same, and never which to choose', () => {
  assert.equal(compareScenarios(quitCard(), loseCard()), 'Scenario A is lower (24% vs 36%). Choose what you can keep up, not only the lowest number.');
  assert.equal(compareScenarios(loseCard(), quitCard()), 'Scenario B is lower (24% vs 36%). Choose what you can keep up, not only the lowest number.');
  assert.equal(compareScenarios(quitCard(), compared(36.1, 24.2, { cholesterol: 24.2 })), 'Both give the same estimate (24%). They can still differ in what they do for your health.');
  assert.match(compareScenarios(compared(36.1, 24.4, { smoking: 24.4 }), compared(36.1, 23.6, { cholesterol: 23.6 })), /^Both give about the same estimate \(24%\)/); // a difference nobody can see
});

test('an unsafe or less healthy scenario is named, and never called lower', () => {
  const unsafe = { ...quitCard(), warnings: [low] };
  assert.equal(compareScenarios(unsafe, loseCard()), "Scenario A is outside a safe range, so it isn't something to work towards.");
  assert.equal(compareScenarios(loseCard(), unsafe), "Scenario B is outside a safe range, so it isn't something to work towards.");
  assert.equal(compareScenarios(unsafe, unsafe), "Both scenarios are outside a safe range, so they aren't something to work towards.");
  const mixed = preview({ smoking: { action: 'quit' }, cholesterol: { mgdl: 260 } }, 36, 24);
  assert.match(compareScenarios(mixed, loseCard()), /^Scenario A is lower.* Scenario A includes a less healthy change\.$/);
});

test('nothing is compared until both are scored', () => {
  assert.equal(compareScenarios(quitCard(), null), null);
  assert.equal(compareScenarios(null, null), null);
});

test('the breakdown is closed until asked for', () => {
  const html = renderToStaticMarkup(createElement(ScenarioBreakdown, { scenarios: [{ name: 'Scenario A', card: quitCard() }, { name: 'Scenario B', card: loseCard() }] }));
  assert.match(html, /<button[^>]*aria-expanded="false"/);
  assert.match(text(html), /See what changed &amp; per-factor impact/);
  assert.doesNotMatch(text(html), /Scenario A|Quit smoking|\d%/);
});

test('each scenario names its changes; nothing of an outdated result can be read', () => {
  const changes = (more) => renderToStaticMarkup(createElement(ScenarioChanges, { name: 'Scenario A', card: quitCard(), ...more }));
  assert.match(text(changes({})), /Scenario A.*Quit smoking.*12 percentage points lower.*24%/);
  assert.match(text(changes({ card: { ...quitCard(), warnings: [low] } })), /Too low/);
  assert.match(changes({ outdated: true }), /<section[^>]*invisible/);
  assert.match(text(changes({ card: null })), /Scenario A.*Nothing changed yet/);
});

test('comparing from the chat starts with the last two different results of this check-in', () => {
  const message = (id, levers, more = {}) => ({ id, whatIf: { assessment_id: 'new', levers, best_achievable_only: false, ...more } });
  const quit = { smoking: { action: 'quit' } }, lose = { weight: { kg: 80 } };
  const chat = [message('1', quit), { id: 'text' }, message('2', lose)];
  assert.deepEqual(scenariosFrom(chat, '2', lose), { assessmentId: 'new', a: quit, b: lose, active: 'b' });
  assert.deepEqual(scenariosFrom(chat, '1', quit), { assessmentId: 'new', a: quit, b: {}, active: 'b' }); // the first one: B is still to be made
  // The same again, the best possible and another check-in are nothing to compare with.
  assert.deepEqual(scenariosFrom([message('1', lose), message('2', lose)], '2', lose).b, {});
  assert.deepEqual(scenariosFrom([message('1', {}, { best_achievable_only: true }), message('2', lose)], '2', lose).b, {});
  assert.deepEqual(scenariosFrom([message('1', quit, { assessment_id: 'old' }), message('2', lose)], '2', lose).b, {});
  // An adjusted card is compared as it is shown.
  assert.deepEqual(scenariosFrom(chat, '2', { weight: { kg: 74 } }).b, { weight: { kg: 74 } });
});
