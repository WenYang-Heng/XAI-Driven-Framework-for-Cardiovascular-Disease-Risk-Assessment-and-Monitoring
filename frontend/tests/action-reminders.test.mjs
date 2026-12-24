import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { createServer } from 'vite';

const vite = await createServer({
  configFile: false,
  server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  optimizeDeps: { noDiscovery: true },
});
after(() => vite.close());
const { actionsWithoutReminder, outdatedActionReminders } = await vite.ssrLoadModule('/src/pages/patient/action-plan/actionReminders.ts');

const reminder = (reminder_id, linked_item, status = 'scheduled') => ({ reminder_id, linked_item, status });
const ids = (list) => list.map((entry) => entry.reminder_id ?? entry.id);

test('a new plan drops only scheduled reminders for actions it no longer has', () => {
  const reminders = [
    reminder('old', 'action_item:1'),
    reminder('older-plan', 'action_item:0'),
    reminder('kept', 'action_item:2'),
    reminder('done', 'action_item:1', 'completed'),
    reminder('visit', 'appointment:1'),
    reminder('recheck', 'reassessment:1'),
    reminder('own', null),
    reminder('own-text', 'Blood pressure'),
  ];
  assert.deepEqual(ids(outdatedActionReminders(reminders, [{ id: '2' }, { id: '3' }])), ['old', 'older-plan']);
});

test('reminders are offered only for actions with a goal and no reminder', () => {
  const items = [{ id: '1', goal: {} }, { id: '2', goal: null }, { id: '3', goal: {} }];
  assert.deepEqual(ids(actionsWithoutReminder([reminder('r', 'action_item:3')], items)), ['1']);
});
