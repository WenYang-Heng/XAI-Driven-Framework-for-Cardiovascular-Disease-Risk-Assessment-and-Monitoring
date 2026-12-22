import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { createServer } from 'vite';

const vite = await createServer({
  configFile: false,
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
});
after(() => vite.close());
const { LEARN_TOPICS, hasResult, pageKey, pageQuestions, resultStarters } = await vite.ssrLoadModule('/src/pages/patient/chatbot/guidedQuestions.ts');

const patient = {
  assessment_status: 'current', risk_score: 36.2, risk_category: 'High Risk', assigned_doctor: 'Dr Lim',
  top_factors: ['Being male', 'Smoking'], modifiable_factors: ['Smoking'],
};
const pages = {
  result: { ...patient, page: 'assessment_result' }, plan: { ...patient, page: 'action_plan' }, reminders: { page: 'reminders', reminders: [] },
  appointments: { ...patient, page: 'unknown', active_page: 'appointments' }, form: { page: 'assessment_form' },
};

test('the two questions in view are different on every page', () => {
  const inView = Object.values(pages).flatMap((context) => pageQuestions(context).slice(0, 2));
  assert.equal(new Set(inView).size, 10);
  assert.equal(new Set(Object.values(pages).map(pageKey)).size, 5);
});

test('they use what the page knows', () => {
  assert.deepEqual(pageQuestions(pages.result).slice(0, 2), ['What does my 36% risk score mean?', 'How does smoking damage my heart?']);
  assert.equal(pageQuestions(pages.appointments)[0], 'What should I ask Dr Lim at my next visit?');
  assert.equal(pageQuestions({ page: 'reminders', reminders: [{}] })[0], 'What reminders are due soon?');
  assert.equal(pageQuestions({ ...pages.result, assessment_status: 'past' })[0], 'What does my risk score mean?');
});

test('the plan page asks about the factor that raises their own estimate', () => {
  assert.equal(pageQuestions(pages.plan)[0], 'Which action helps me quit smoking?');
  assert.equal(pageQuestions({ ...pages.plan, modifiable_factors: ['Body weight (BMI 25 or higher)'] })[0], 'Which action helps my weight most?');
});

test('no result: nothing refers to a score or a plan the patient does not have', () => {
  for (const page of ['assessment_result', 'action_plan']) assert.ok(!pageQuestions({ page, assessment_status: 'none' }).some((text) => /\bmy\b|this/.test(text)), page);
});

test('what was asked already is left out', () => {
  assert.ok(!pageQuestions(pages.result, ['what does my risk score mean?']).some((text) => /score mean/.test(text)));
});

test('the start list about results only refers to a result that is there', () => {
  const saved = { page: 'reminders', latest_assessment_id: 'a1' }; // this page does not know the status
  assert.equal(hasResult(saved), true);
  assert.ok(resultStarters(saved).includes('Why is my risk at this level?'));
  for (const context of [{ page: 'reminders', latest_assessment_id: null }, { ...saved, assessment_status: 'none' }, { ...saved, assessment_status: 'unavailable' }]) {
    assert.equal(hasResult(context), false);
    assert.ok(resultStarters(context).every((question) => !/\bmy\b/.test(question)));
  }
});

test('the topics to learn about are different questions, and none is about the patient', () => {
  assert.equal(new Set(LEARN_TOPICS.map((topic) => topic.question)).size, LEARN_TOPICS.length);
  assert.ok(LEARN_TOPICS.every((topic) => !/\bmy (?!heart|arteries)/.test(topic.question)));
});
