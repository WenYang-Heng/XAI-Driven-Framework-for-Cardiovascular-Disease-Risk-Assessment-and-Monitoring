-- Reminders repeat on the patient's local days. 07:00 on Monday in Malaysia is Sunday 23:00 UTC, so working out
-- "every Monday" or daily repeats in UTC moved reminders set before 08:00 local time to the wrong day.
-- The browser sends its IANA timezone when a reminder is saved; null (older rows) means the processor's default
-- (REMINDER_DEFAULT_TIMEZONE, Asia/Kuala_Lumpur). Safe to re-run.

alter table public.reminders
  add column if not exists timezone text
    check (timezone is null or length(timezone) between 1 and 64);

comment on column public.reminders.timezone is
  'IANA timezone (e.g. Asia/Kuala_Lumpur) used for daily and weekday repeats; null = processor default.';
