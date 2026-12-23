// Run with: node --test supabase/functions/process-reminders/schedule.test.ts (Node 22.18+ / 23.6+)
// Mirrors server-api/tests/test_reminder_schedule.py.
import assert from "node:assert/strict";
import { test } from "node:test";

import { formatLocalTime, nextReminderTime, type ReminderSchedule } from "./schedule.ts";

// Monday 7 Dec 2026, 07:00 in Malaysia (UTC+8) is Sunday 6 Dec, 23:00 UTC.
const MONDAY_7AM_MYT = "2026-12-06T23:00:00.000Z";

function reminder(overrides: Partial<ReminderSchedule> = {}): ReminderSchedule {
  return { reminder_time: MONDAY_7AM_MYT, timezone: "Asia/Kuala_Lumpur", repeat_interval: "once", ...overrides };
}

const minutes = (n: number) => ({ repeat_interval: "custom", custom_mode: "interval", custom_interval: n, custom_unit: "minutes" });

test("repeats follow the patient's local days", () => {
  const cases: [Partial<ReminderSchedule>, string | null][] = [
    [{ repeat_interval: "once" }, null],
    [{ repeat_interval: "daily" }, "2026-12-07T23:00:00.000Z"],
    [{ repeat_interval: "weekly" }, "2026-12-13T23:00:00.000Z"],
    [{ repeat_interval: "monday" }, "2026-12-13T23:00:00.000Z"],
    [{ repeat_interval: "wednesday" }, "2026-12-08T23:00:00.000Z"],
    [{ repeat_interval: "custom", custom_mode: "selected_days", selected_days: ["monday", "wednesday", "friday"] }, "2026-12-08T23:00:00.000Z"],
    [{ repeat_interval: "custom", custom_mode: "selected_days", selected_days: '["monday", "friday"]' }, "2026-12-10T23:00:00.000Z"],
    [minutes(30), "2026-12-06T23:30:00.000Z"],
    [{ repeat_interval: "custom", custom_mode: "interval", custom_interval: 8, custom_unit: "hours" }, "2026-12-07T07:00:00.000Z"],
    [{ repeat_interval: "custom", custom_mode: "interval", custom_interval: 3, custom_unit: "days" }, "2026-12-09T23:00:00.000Z"],
    [{ repeat_interval: "custom", custom_mode: "interval", custom_interval: 2, custom_unit: "weeks" }, "2026-12-20T23:00:00.000Z"],
    [{ timezone: null, repeat_interval: "monday" }, "2026-12-13T23:00:00.000Z"],
  ];
  for (const [overrides, expected] of cases) {
    assert.equal(nextReminderTime(reminder(overrides)), expected, JSON.stringify(overrides));
  }
});

test("daily keeps local time across a DST change", () => {
  const value = nextReminderTime({ reminder_time: "2026-10-24T07:00:00Z", timezone: "Europe/London", repeat_interval: "daily" });
  assert.equal(value, "2026-10-25T08:00:00.000Z");
});

test("fast repeat jumps past now instead of falling behind", () => {
  assert.equal(nextReminderTime(reminder(minutes(1)), undefined, new Date("2026-12-06T23:05:00Z")), "2026-12-06T23:06:00.000Z");
  // An occurrence exactly at `now` counts as already sent.
  assert.equal(nextReminderTime(reminder(minutes(5)), undefined, new Date("2026-12-06T23:05:00Z")), "2026-12-06T23:10:00.000Z");
});

test("paused reminders skip to the next future occurrence", () => {
  // Daily, processed Thu 10 Dec 07:30 MYT: next is Fri 11 Dec 07:00 MYT.
  assert.equal(nextReminderTime(reminder({ repeat_interval: "daily" }), undefined, new Date("2026-12-09T23:30:00Z")), "2026-12-10T23:00:00.000Z");
  // Every Monday, processed Sun 20 Dec: next is Mon 21 Dec 07:00 MYT.
  assert.equal(nextReminderTime(reminder({ repeat_interval: "monday" }), undefined, new Date("2026-12-20T00:00:00Z")), "2026-12-20T23:00:00.000Z");
  // Monday and Friday, processed Sat 12 Dec MYT: next is Mon 14 Dec 07:00 MYT.
  const days = reminder({ repeat_interval: "custom", custom_mode: "selected_days", selected_days: ["monday", "friday"] });
  assert.equal(nextReminderTime(days, undefined, new Date("2026-12-12T04:00:00Z")), "2026-12-13T23:00:00.000Z");
  // Every minute, overdue for most of a year: one jump, still in the future.
  const now = new Date("2026-12-12T10:00:30Z");
  assert.equal(nextReminderTime(reminder({ reminder_time: "2026-01-01T00:00:00Z", ...minutes(1) }), undefined, now), "2026-12-12T10:01:00.000Z");
});

test("on-time run is unchanged", () => {
  assert.equal(nextReminderTime(reminder({ repeat_interval: "daily" }), undefined, new Date("2026-12-06T23:02:00Z")), "2026-12-07T23:00:00.000Z");
  assert.equal(nextReminderTime(reminder(), undefined, new Date("2026-12-06T23:02:00Z")), null);
});

test("email shows local time", () => {
  assert.equal(formatLocalTime(reminder()), "Monday, 7 December 2026, 7:00 AM");
});
