// Run with: node --test "supabase/functions/process-reminders/*.test.ts"
import assert from "node:assert/strict";
import { test } from "node:test";

import { emailConfig } from "./email_config.ts";

const envOf = (values: Record<string, string>) => (name: string) => values[name];

test("nothing configured gives null", () => {
  assert.equal(emailConfig(envOf({})), null);
});

test("Gmail defaults: 465, smtp.gmail.com, spaces removed, sender is the account", () => {
  const config = emailConfig(envOf({ SMTP_USER: "reminders@example.com", SMTP_PASSWORD: "abcd efgh ijkl mnop" }));
  assert.deepEqual(config, {
    host: "smtp.gmail.com",
    port: 465,
    user: "reminders@example.com",
    password: "abcdefghijklmnop",
    from: "CardioXAI <reminders@example.com>",
  });
});

test("a custom sender and port are kept", () => {
  const config = emailConfig(envOf({
    SMTP_USER: "reminders@example.com",
    SMTP_PASSWORD: "pw",
    SMTP_PORT: "587",
    REMINDER_EMAIL_FROM: "CardioXAI Reminders <reminders@example.com>",
  }));
  assert.equal(config?.port, 587);
  assert.equal(config?.from, "CardioXAI Reminders <reminders@example.com>");
});

test("SMTP needs both user and password", () => {
  assert.equal(emailConfig(envOf({ SMTP_USER: "reminders@example.com" })), null);
  assert.equal(emailConfig(envOf({ SMTP_PASSWORD: "pw" })), null);
});
