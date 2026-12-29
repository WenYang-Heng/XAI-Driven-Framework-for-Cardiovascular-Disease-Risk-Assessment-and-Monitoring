import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { createServer } from 'vite';

const vite = await createServer({
  configFile: false,
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
});
after(() => vite.close());
const { buildWorklist, reviewedButRising } = await vite.ssrLoadModule('/src/pages/domain-expert/worklist.ts');
const { formatDate, patientFacts } = await vite.ssrLoadModule('/src/pages/domain-expert/utils.ts');

const safety = (changes = {}) => ({ score_applies: true, risk_category: 'moderate', alerts: [], ...changes });
const row = (id, changes = {}) => ({
  outcome: 'cvd_10y', result_id: id, model_name: 'tehran_network', risk_score: 0.15, risk_level: 'moderate', safety: safety(),
  assessed_at: '2026-12-20T03:00:00Z', patient_case_id: `case-${id}`, display_name: `Patient ${id}`, review_status: 'unreviewed', ...changes,
});
const list = (changes = {}) => buildWorklist({ needs_review: [], rising_risk: [], follow_ups: [], ...changes });
const texts = (item) => item.reasons.map((reason) => reason.text);

test('one assessment with several reasons is one row', () => {
  const same = row('a', { safety: safety({ risk_category: 'high' }) });
  const items = list({
    needs_review: [same],
    rising_risk: [{ ...same, previous_risk_score: 0.09, previous_risk_level: 'moderate', change: 0.058 }],
    follow_ups: [{ ...same, days_until: -4, overdue: true }],
  });
  assert.equal(items.length, 1);
  assert.deepEqual(texts(items[0]), ['Follow-up 4 days overdue', 'Risk up 5.8 points, from moderate to high', 'Result not reviewed']);
});

test('the action says what is left to do', () => {
  const [fresh, started, due] = ['a', 'b', 'c'].map((id) => row(id));
  const items = list({
    needs_review: [fresh, { ...started, review_status: 'draft' }],
    follow_ups: [{ ...due, review_status: 'signed_off', days_until: 5, overdue: false }],
  });
  assert.deepEqual(items.map((item) => [item.action, item.to]), [
    ['Review', '/assessments/a'],
    ['Finish review', '/assessments/b'],
    ['Reassess', '/assessments/new?patient=case-c'],
  ]);
  assert.deepEqual(texts(items[1]), ['Review started, not signed off']);
});

test('urgent readings come first, then overdue follow-ups, then high risk', () => {
  const alert = { code: 'very_high_blood_pressure', severity: 'urgent', title: 'Very high blood pressure: 190/110 mmHg', message: '' };
  const items = list({
    needs_review: [
      row('moderate'),
      row('high', { safety: safety({ risk_category: 'high' }) }),
      row('urgent', { safety: safety({ alerts: [alert] }) }),
    ],
    follow_ups: [
      { ...row('soon', { review_status: 'signed_off' }), days_until: 6, overdue: false },
      { ...row('late', { review_status: 'signed_off' }), days_until: -1, overdue: true },
    ],
  });
  assert.deepEqual(items.map((item) => item.row.result_id), ['urgent', 'late', 'high', 'moderate', 'soon']);
  assert.deepEqual(texts(items[0]), ['Very high blood pressure: 190/110 mmHg', 'Result not reviewed']);
  assert.deepEqual(items[0].reasons.map((reason) => reason.urgent), [true, false]);
});

test('a follow-up date reads as a sentence', () => {
  const due = (days_until) => texts(list({ follow_ups: [{ ...row('a', { review_status: 'signed_off' }), days_until, overdue: days_until < 0 }] })[0])[0];
  assert.deepEqual([-1, 0, 1, 9].map(due), ['Follow-up 1 day overdue', 'Follow-up due today', 'Follow-up due tomorrow', 'Follow-up due in 9 days']);
});

test('a rise without comparable scores names the category only', () => {
  const same = row('a', { safety: safety({ risk_category: 'high', score_applies: false }) });
  const [item] = list({ needs_review: [same], rising_risk: [{ ...same, previous_risk_score: 0.12, previous_risk_level: 'moderate', change: 0 }] });
  assert.deepEqual(texts(item), ['Risk went from moderate to high', 'Result not reviewed']);
});

test('a rise that was already signed off is shown apart, because nothing is left to do', () => {
  const rise = (id, review_status) => ({ ...row(id, { review_status }), previous_risk_score: 0.09, previous_risk_level: 'low', change: 0.06 });
  const overview = { needs_review: [row('open')], rising_risk: [rise('open', 'unreviewed'), rise('done', 'signed_off'), rise('due', 'signed_off')],
    follow_ups: [{ ...row('due', { review_status: 'signed_off' }), days_until: 2, overdue: false }] };
  assert.deepEqual(buildWorklist(overview).map((item) => item.row.result_id), ['open', 'due']);
  assert.deepEqual(reviewedButRising(overview).map((item) => item.result_id), ['done']);
});

test('an assessment without a patient can still be reviewed', () => {
  const [item] = list({ needs_review: [row('a', { patient_case_id: null })] });
  assert.equal(item.to, '/assessments/a');
});

test('dates are day first for everyone, whatever the browser language', () => {
  assert.equal(formatDate('2026-12-07T03:00:00Z'), '7 Dec 2026');
  assert.equal(formatDate(null), '–');
});

test('a patient is introduced by age, sex and reference', () => {
  const patient = { patient_reference_id: 'P-1', display_name: 'A', date_of_birth: '1968-12-29', sex: 0 };
  assert.equal(patientFacts(patient, new Date('2026-12-28T12:00:00')), '57 years old, female, reference P-1');
  assert.equal(patientFacts({ ...patient, date_of_birth: null, sex: null }), 'Reference P-1');
  // The reference is the title when there is no name, so it is not repeated.
  assert.equal(patientFacts({ ...patient, display_name: null }, new Date('2026-12-29T12:00:00')), '58 years old, female');
});
