import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { createServer } from 'vite';

const vite = await createServer({
  configFile: false,
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
  plugins: [{
    name: 'react-for-tests',
    resolveId: (id) => (id === '/virtual-react.js' ? id : undefined),
    load: (id) => (id === '/virtual-react.js' ? "export { createElement } from 'react'; export { renderToStaticMarkup } from 'react-dom/server';" : undefined),
  }],
});
after(() => vite.close());
// React from the same loader as the card: a copy loaded here can be a second one (c:\ and C:\ on Windows), and hooks would fail.
const { createElement, renderToStaticMarkup } = await vite.ssrLoadModule('/virtual-react.js');
const FOLDER = '/src/pages/patient/chatbot/what-if';
const { WhatIfCard } = await vite.ssrLoadModule(`${FOLDER}/WhatIfCard.tsx`);
const { RiskComparison } = await vite.ssrLoadModule(`${FOLDER}/RiskComparison.tsx`);
const { adviceText, triedText } = await vite.ssrLoadModule(`${FOLDER}/replyText.ts`);
const { SHOW_HOW_TO_GET_THERE, scenarioTitle } = await vite.ssrLoadModule(`${FOLDER}/whatIfText.ts`);
const { worthReaching } = await vite.ssrLoadModule(`${FOLDER}/simulationInsights.ts`);
/** "How do I get there?" can be switched off; the rule for when it may be offered holds either way. */
const HOW = Number(SHOW_HOW_TO_GET_THERE);

const change = (lever, label, from_value, to_value, effect, more = {}) => ({ lever, label, from_value, to_value, change_text: 'x', rank: 1, small_crossing: false, effect, ...more });
const quit = change('smoking', 'Smoking', 'smoker (10 or more a day)', 'non-smoker', -1);
const lose = change('weight', 'Body weight', '82 kg', '80 kg', 0);
const WEIGHT_REASON = 'For weight, this score only changes when your BMI goes below 25 (under 72.2 kg at your height), so this doesn\'t move the number.';
/** A card as the chat sends it: 36% -> 24% by quitting and losing 2 kg. */
const base = {
  assessment_id: 'a-1', card_version: 'v8', levers: { smoking: { action: 'quit' }, weight: { kg: 80 } }, best_achievable_only: false,
  baseline_percentage: 36, scenario_percentage: 24, best_percentage: 9, baseline_label: '36%', scenario_label: '24%', best_label: '9%',
  baseline_band: 'high', scenario_band: 'high', best_band: 'low', change_text: '12 percentage points lower', change_direction: -1,
  natural_frequency: 'About 24 out of 100 people', changes: [quit, lose], with_your_doctor: [], small_crossings: [], warnings: [], high_band_caveat: true,
  notes: [], disclaimer: 'Estimates only.', unchanged: [WEIGHT_REASON], moved: ['Quitting smoking lowers your estimate.'], assessed_at: '2026-12-23T01:00:00',
};
const chips = [
  { label: '+ Cholesterol below 200', message: 'What if my cholesterol drops below 200?', from_chip: true },
  { label: 'Which change should I start with?', message: 'Which change should I start with?', from_chip: false },
  { label: 'How do I get there?', message: 'How do I get there?', from_chip: false },
];
const turn = { status: 'card', assessment_id: 'a-1', chips, unscored: [], salt_substitute: false, notes: [] };
const noop = () => {};
const html = (whatIf = base, props = {}) => renderToStaticMarkup(createElement(WhatIfCard, {
  whatIf, turn, isLatest: true, isCurrent: true, cleared: false, busy: false, pendingChip: null,
  onChip: noop, onReset: noop, onCompare: noop, onAdjust: noop, onOpenSimulator: noop, ...props,
}));
const text = (markup) => markup.replace(/<[^>]+>/g, ' ').replace(/&#x27;/g, "'").replace(/\s+/g, ' ').trim();
const count = (whole, part) => whole.split(part).length - 1;

// ---------- the card with everything closed ----------

test('closed, the card says what was tried, both estimates and the difference, each once', () => {
  const shown = text(html());
  assert.match(shown, /Quit smoking · Weight 82 → 80 kg/);
  assert.match(shown, /10-year chance of a heart attack or stroke/);
  assert.match(shown, /check-in 23 Dec 2026/);
  for (const once of ['36%', '24%', '12 percentage points lower', '10-year chance']) assert.equal(count(shown, once), 1, once);
});

test('nothing from the Risk Explorer is repeated', () => {
  const markup = html();
  assert.doesNotMatch(text(markup), /High risk|\bHigh\b|out of 100|100-people|Where to start|Details & safety|\bBest\b/);
  assert.doesNotMatch(markup, /data-people-grid|<details/);
});

test('one insight is shown; the other reasons wait behind "Why this changed"', () => {
  const shown = text(html());
  assert.match(shown, /Quitting smoking accounts for the reduction in this estimate\. Changing your weight doesn't move it, but can still matter for your health\./);
  assert.doesNotMatch(shown, /For weight, this score/);
  assert.match(html(), /<button[^>]*aria-expanded="false"[^>]*>(?:(?!<\/button>).)*Why(?:(?!<\/button>).)* this changed/);
});

test('one main action; the other suggestions wait behind "More"', () => {
  const shown = text(html());
  assert.equal(count(shown, 'How do I get there?'), HOW);
  assert.doesNotMatch(shown, /Cholesterol below 200|Which change should I start with|Start over|Reset|Fine-tune/);
  for (const name of ['Why', 'More', 'Compare']) assert.match(shown, new RegExp(name));
});

test('an earlier result keeps its figures and has no live controls', () => {
  for (const props of [{ isLatest: false }, { isCurrent: false }, { cleared: true }]) {
    const shown = text(html(base, props));
    assert.match(shown, /36%.*24%.*12 percentage points lower/);
    assert.doesNotMatch(shown, /How do I get there|More\b|Adjust/);
    assert.doesNotMatch(html(base, props), /data-inline-controls/);
  }
});

test('any result on the newest check-in can be compared; one from an older check-in, or without changes, cannot', () => {
  assert.match(text(html(base, { isLatest: false })), /Compare/);
  assert.match(text(html(base, { cleared: true })), /Compare/);
  assert.doesNotMatch(text(html(base, { isCurrent: false })), /Compare/);
  assert.doesNotMatch(text(html({ ...base, best_achievable_only: true, levers: {}, changes: [] })), /Compare/);
  assert.doesNotMatch(html(), /\bPin/);
});

// ---------- adjusting on the card ----------

test('one or two changes are adjusted on the card; more, or every factor at once, in the full editor', () => {
  const factors = (whatIf) => html(whatIf).match(/data-inline-controls="([^"]*)"/)?.[1];
  assert.equal(factors(base), 'smoking weight');
  assert.equal(factors({ ...base, levers: { cholesterol: { mgdl: 190 } }, changes: [change('cholesterol', 'Cholesterol level', '6.2 mmol/L', '4.9 mmol/L', -1)] }), 'cholesterol');
  const three = { ...base, levers: { ...base.levers, cholesterol: { mgdl: 190 } }, changes: [...base.changes, change('cholesterol', 'Cholesterol level', '6.2 mmol/L', '4.9 mmol/L', -1)] };
  assert.equal(factors(three), undefined);
  assert.match(text(html(three)), /Quit smoking · Weight 82 → 80 kg · Cholesterol 6.2 → 4.9 mmol\/L/); // the third is not dropped in silence
  assert.match(text(html(three)), /Adjust these changes/);
  assert.doesNotMatch(text(html(base)), /Adjust these changes/);
  const best = { ...base, best_achievable_only: true, levers: {}, changes: [] };
  assert.equal(factors(best), undefined);
});

test('the main question is not offered twice, nor towards an unsafe scenario', () => {
  assert.doesNotMatch(text(html(base, { howOffered: true })), /How do I get there/);
  assert.equal(count(text(html(base)), 'How do I get there'), HOW);
  assert.equal(worthReaching(base), true);
  assert.equal(worthReaching({ ...base, warnings: [danger] }), false);
});

// ---------- never hidden ----------

const danger = { code: 'low_bp', lever: 'blood_pressure', severity: 'danger', title: 'Below a safe range', message: 'It can cause dizziness. This is not a target to aim for.' };

test('an unsafe scenario starts with its warning, is not praised, and is nothing to work towards', () => {
  const markup = html({ ...base, warnings: [danger] });
  const shown = text(markup);
  assert.ok(shown.startsWith('Below a safe range.'), shown.slice(0, 80));
  assert.equal(count(shown, 'not a target to aim for'), 1);
  assert.doesNotMatch(shown, /How do I get there|lowers your estimate/);
  assert.match(markup, /data-tone="neutral"/);
  assert.doesNotMatch(markup, /emerald/);
});

test('caveats needed to read the estimate are in view with everything closed', () => {
  assert.match(text(html()), /This estimate may be less accurate at higher risk levels\./);
  assert.doesNotMatch(text(html({ ...base, high_band_caveat: false })), /less accurate/);
  const crossing = { lever: 'weight', field: 'BMI', label: 'BMI', threshold: 25, from_value: 25.1, to_value: 24.9 };
  assert.match(text(html({ ...base, small_crossings: [crossing] })), /overstates the difference/);
  assert.match(text(html({ ...base, notes: ['bp_with_doctor'] })), /lowered with your doctor/);
  assert.match(text(html({ ...base, best_achievable_only: true, changes: [], levers: {}, with_your_doctor: ['glucose'] })), /blood sugar targets worked on with your doctor/);
  assert.match(text(html(base, { turn: { ...turn, salt_substitute: true, unscored: ['salt'] } })), /Salt substitutes are not recommended.*|part of this score/);
});

test('a change for the worse that the score ignores says it is not harmless without a tap', () => {
  const reason = "Your bottom number is already below 100, so this doesn't move the number. That doesn't make the change harmless: the score is simpler than real life.";
  const worse = change('blood_pressure', 'Blood pressure', '120/78 mmHg', '120/90 mmHg', 0, { worse: true });
  assert.match(text(html({ ...base, changes: [quit, worse], unchanged: [reason] })), /doesn't make the change harmless/);
});

test('a warning that does not say it itself gets "not a target"', () => {
  assert.equal(count(text(html({ ...base, warnings: [{ ...danger, message: 'Talk to your doctor.' }] })), 'not a target to aim for'), 1);
});

test('a change for the worse is not offered as something to reach, even when the score ignores it', () => {
  const gain = change('weight', 'Body weight', '82 kg', '90 kg', 0, { worse: true });
  const same = { scenario_percentage: 36, scenario_label: '36%', change_text: 'No change on this score', change_direction: 0, moved: [], unchanged: [] };
  assert.doesNotMatch(text(html({ ...base, ...same, changes: [gain] })), /How do I get there/);
  assert.equal(worthReaching({ ...base, ...same, changes: [gain] }), false);
  assert.equal(worthReaching({ ...base, ...same, changes: [lose] }), true); // healthy, but no cut-off crossed
  assert.equal(count(text(html({ ...base, ...same, changes: [lose] })), 'How do I get there'), HOW);
});

// ---------- directions ----------

test('unchanged and increased estimates read as what they are', () => {
  const same = html({ ...base, scenario_percentage: 36, scenario_label: '36%', change_text: 'No change on this score', change_direction: 0, changes: [lose], moved: [] });
  assert.match(text(same), /No change on this score/);
  assert.match(text(same), /For weight, this score only changes/);
  assert.match(same, /data-tone="neutral"/);
  const more = html({ ...base, scenario_percentage: 57, scenario_label: '57%', change_text: '21 percentage points higher', change_direction: 1, changes: [change('glucose', 'Blood glucose', 'normal', 'above normal', 1, { worse: true })], moved: [], unchanged: [] });
  assert.match(text(more), /21 percentage points higher/);
  assert.match(more, /data-tone="higher"/);
  assert.doesNotMatch(text(more), /How do I get there/);
});

const scenario = (percentage, more = {}) => ({ name: 'With changes', estimate: percentage === null ? null : { percentage, label: `${percentage}%` }, changeText: 'c', direction: 0, neutral: false, ...more });
const comparison = (now, scenarios, active = 0) => renderToStaticMarkup(createElement(RiskComparison, { now: { percentage: now, label: `${now}%` }, scenarios, active }));
const bars = (now, next, direction = Math.sign(next - now)) => comparison(now, [scenario(next, { direction })]);
const widths = (markup) => [...markup.matchAll(/data-bar="(\w+)"[^>]*style="width:([\d.]+)%/g)].map(([, name, width]) => [name, Number(width)]);

test('bars are the percentage itself, so the same estimate is always the same length', () => {
  assert.deepEqual(widths(bars(36, 24)), [['now', 36], ['next', 24]]);
  assert.deepEqual(widths(bars(36, 57)), [['now', 36], ['next', 57]]);
  assert.deepEqual(widths(bars(3, 1)), [['now', 3], ['next', 1]]);
  assert.doesNotMatch(text(bars(36, 24)), /Bars|scale/i);
});

test('a higher estimate never gets a shorter bar', () => {
  let last = -1;
  for (let percentage = 0; percentage <= 100; percentage += 1) { // 10, 25 and 50 used to change the scale
    const [, [, width]] = widths(bars(36, percentage));
    assert.ok(width > last, `${percentage}%`);
    last = width;
  }
});

test('each estimate is one plain bar', () => {
  assert.equal(count(bars(36, 24), 'data-bar='), 2);
  assert.doesNotMatch(bars(36, 24), /emerald-200/);
});

test('without a new estimate no second figure, bar or difference is left over', () => {
  const waiting = comparison(36, [scenario(null, { status: 'Calculating…' })]);
  assert.match(text(waiting), /36%.*Calculating…/);
  assert.deepEqual(widths(waiting).map(([name]) => name), ['now']);
  assert.doesNotMatch(waiting, /data-scenario-label|data-change-text/);
});

test('two scenarios share one estimate now; the difference shown is of the one being edited', () => {
  const two = [scenario(24, { name: 'Scenario A', direction: -1, changeText: '12 points lower' }), scenario(57, { name: 'Scenario B', direction: 1, changeText: '21 points higher' })];
  assert.deepEqual(widths(comparison(36, two)), [['now', 36], ['next', 24], ['next', 57]]);
  assert.match(text(comparison(36, two, 0)), /Now 36%.*Scenario A.*24%.*Scenario B.*57%.*12 points lower$/);
  assert.match(text(comparison(36, two, 1)), /21 points higher$/);
  assert.match(comparison(36, two, 0), /data-tone="lower"/);
  assert.match(comparison(36, two, 1), /data-tone="higher"/);
  assert.match(text(/<p data-active-row.*?<\/p>/.exec(comparison(36, two, 1))[0]), /Scenario B/); // the one being edited is marked
  assert.doesNotMatch(bars(36, 24), /data-active-row/);
  assert.match(text(comparison(36, [{ ...two[0], warning: 'Large weight change' }, two[1]], 1)), /Scenario A.*warning: Large weight change.*24%/); // also when the other one is edited
});

// ---------- the title ----------

test('the title names each change with its values, and is honest when there is none', () => {
  assert.equal(scenarioTitle(base), 'Quit smoking · Weight 82 → 80 kg');
  assert.equal(scenarioTitle({ ...base, changes: [change('blood_pressure', 'Blood pressure', '150/92 mmHg', '139/89 mmHg', 0), change('cholesterol', 'Cholesterol level', 'above normal', 'normal', -1)] }), 'Blood pressure 150/92 → 139/89 mmHg · Cholesterol borderline → normal');
  assert.equal(scenarioTitle({ ...base, best_achievable_only: true, changes: [] }), 'Every factor you can change');
  assert.equal(scenarioTitle({ ...base, changes: [] }), 'Same values as your check-in');
});

// ---------- the text next to it ----------

const RESULT = 'With these changes, your estimated 10-year chance of a heart attack or stroke would be about 24%, compared with 36% from your check-in on 23 Dec 2026 (12 percentage points lower).';
const NOT_A_DIAGNOSIS = 'This is an estimate from a points-based score, not a diagnosis.';

test('the reply next to a card keeps the advice and drops what the card says', () => {
  const reply = `${RESULT}\n\n**What moves your score**\n- Quitting smoking lowers your estimate.\n- ${WEIGHT_REASON}\n\n${NOT_A_DIAGNOSIS} Your HDL is not part of this score.\n\nPick a quit date.\n- Ask about mQuit.`;
  assert.equal(adviceText(reply, base), 'Your HDL is not part of this score.\n\nPick a quit date.\n- Ask about mQuit.');
});

test('a reply that does not match the card is shown in full', () => {
  for (const reply of ['Hello.', RESULT.replace('24%', '25%'), RESULT.replace('12 percentage', '11 percentage')]) assert.equal(adviceText(reply, base), reply);
});

test('a caution is only dropped from the text when the card shows it', () => {
  const caution = 'Some numbers in this scenario are outside a safe range, so it is not a target to aim for.';
  assert.equal(adviceText(`${RESULT} ${caution}`, { ...base, warnings: [danger] }), '');
  assert.equal(adviceText(`${RESULT} ${caution}`, base), caution);
  const doctor = 'A bottom blood pressure number of 100 or more is lowered with your doctor.';
  assert.equal(adviceText(`${RESULT} ${doctor}`, { ...base, notes: ['bp_with_doctor'] }), '');
  assert.equal(adviceText(`${RESULT} ${doctor}`, base), doctor);
});

test('a result made in the simulator needs no text of its own', () => {
  assert.match(triedText(base), /36% now and 24%/); // kept in the conversation for follow-up questions
  assert.equal(adviceText(triedText(base), base), '');
});
