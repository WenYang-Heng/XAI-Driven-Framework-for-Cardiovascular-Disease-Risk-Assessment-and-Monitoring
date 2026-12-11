-- Patient-side schema: patient assessments, action plans and reminders.
--
-- Squashed on 2026-12-12 from twelve branch migrations, applied in this order before:
--   004_patient_assessment_outputs, 005_action_plan_ai_support, 006_non_domain_assessment_inputs,
--   007_align_patient_assessment_categories, 008_reminder_management, 009_reminder_email_notifications,
--   010_reminder_repeat_options, 011_schedule_reminder_processor, 012_action_item_checkins,
--   013_action_plan_week_reviews, 014_drop_unused_action_plan_tables, 015_score_card_assessment_inputs.
-- They had numbers that clashed with main's 004-014. The resulting schema is the same as running all twelve.
-- action_item_checkins (012) and action_plan_week_reviews (013) were dropped again by 014, so they are not
-- created here; the drops below remove them from databases that still have them.
--
-- Safe to re-run on a database that already has some or all of the twelve applied.
-- Depends only on 001-003 (assessments, assessments_input, action_plans, action_items, reminders, set_updated_at).


-- ---------------------------------------------------------------------------------------------------------
-- Patient assessments (was 004, 006, 007, 015)
-- ---------------------------------------------------------------------------------------------------------

alter table public.assessments
  add column if not exists risk_score numeric,
  add column if not exists risk_category text
    check (risk_category in ('low', 'moderate', 'high')),
  add column if not exists confidence_level text
    check (confidence_level in ('low', 'medium', 'high')),
  add column if not exists prediction_method text,
  add column if not exists estimated_inputs jsonb,
  add column if not exists missing_inputs jsonb,
  add column if not exists explanation jsonb;

alter table public.assessments_input
  add column if not exists weight_category text
    check (weight_category in ('healthy', 'overweight', 'obese', 'unsure')),
  add column if not exists height_cm numeric,
  add column if not exists diastolic_bp numeric,
  add column if not exists glucose_category text
    check (glucose_category in ('normal', 'above_normal', 'well_above_normal', 'unknown')),
  add column if not exists alcohol_intake text
    check (alcohol_intake in ('yes', 'no')),
  -- Intake answers used by the Framingham FasterRisk score card; nullable because older assessments did not ask them.
  add column if not exists cigarettes_per_day text
    check (cigarettes_per_day in ('under_10', '10_or_more')),
  add column if not exists diagnosed_hypertension text
    check (diagnosed_hypertension in ('yes', 'no', 'unsure'));

-- Blood pressure and cholesterol use the same three categories as the patient form.
alter table public.assessments_input
  drop constraint if exists assessments_input_bp_category_check,
  drop constraint if exists assessments_input_cholesterol_category_check;

update public.assessments_input
set bp_category = case
  when bp_category in ('low', 'normal') then 'normal'
  when bp_category in ('elevated', 'stage_1') then 'above_normal'
  when bp_category in ('stage_2', 'crisis') then 'well_above_normal'
  else bp_category
end
where bp_category is not null;

update public.assessments_input
set cholesterol_category = case
  when cholesterol_category = 'desirable' then 'normal'
  when cholesterol_category = 'borderline' then 'above_normal'
  when cholesterol_category = 'high' then 'well_above_normal'
  else cholesterol_category
end
where cholesterol_category is not null;

alter table public.assessments_input
  add constraint assessments_input_bp_category_check
    check (bp_category in ('normal', 'above_normal', 'well_above_normal')),
  add constraint assessments_input_cholesterol_category_check
    check (cholesterol_category in ('normal', 'above_normal', 'well_above_normal'));

create index if not exists idx_assessments_risk_category
on public.assessments(risk_category);

create index if not exists idx_assessments_prediction_method
on public.assessments(prediction_method);


-- ---------------------------------------------------------------------------------------------------------
-- Action plans (was 005; 012-014 cancel out)
-- ---------------------------------------------------------------------------------------------------------

alter table public.action_plans
  add column if not exists assessment_id uuid references public.assessments(assessment_id) on delete set null,
  add column if not exists risk_score numeric,
  add column if not exists risk_category text
    check (risk_category in ('low', 'moderate', 'high')),
  add column if not exists generated_by text default 'ai_assisted',
  add column if not exists ai_model text,
  add column if not exists generation_metadata jsonb;

alter table public.action_items
  add column if not exists specific_examples text[],
  add column if not exists next_step text,
  add column if not exists barrier_plan text,
  add column if not exists measure text,
  add column if not exists status text default 'not_started';

do $$
begin
  if exists (
    select 1
    from information_schema.columns
    where table_schema = 'public'
      and table_name = 'action_items'
      and column_name = 'timeframe'
      and data_type <> 'text'
  ) then
    alter table public.action_items
      alter column timeframe type text
      using timeframe::text;
  end if;
end $$;

create index if not exists idx_action_plans_assessment_id
on public.action_plans(assessment_id);

create index if not exists idx_action_plans_risk_category
on public.action_plans(risk_category);

-- Daily tick-offs and weekly reviews were removed; step-ups live in action_plans.generation_metadata.
drop table if exists public.action_plan_week_reviews;
drop table if exists public.action_item_checkins;


-- ---------------------------------------------------------------------------------------------------------
-- Reminders (was 008, 009, 010)
-- ---------------------------------------------------------------------------------------------------------

alter table public.reminders
  add column if not exists linked_item text,
  add column if not exists repeat_interval text not null default 'once',
  add column if not exists status text not null default 'scheduled'
    check (status in ('scheduled', 'completed')),
  add column if not exists completed_at timestamptz,
  add column if not exists updated_at timestamptz not null default now(),
  add column if not exists notified_at timestamptz,
  add column if not exists email_enabled boolean not null default true,
  add column if not exists notification_channel text not null default 'email'
    check (notification_channel in ('email', 'in_app', 'none')),
  add column if not exists notification_error text,
  add column if not exists custom_mode text
    check (custom_mode in ('interval', 'selected_days')),
  add column if not exists custom_interval integer
    check (custom_interval is null or custom_interval > 0),
  add column if not exists custom_unit text
    check (custom_unit in ('minutes', 'hours', 'days', 'weeks')),
  add column if not exists selected_days jsonb not null default '[]'::jsonb;

-- Older values: 'none' became 'once' and 'twice_weekly' became 'custom'.
alter table public.reminders
  drop constraint if exists reminders_repeat_interval_check;

update public.reminders
set repeat_interval = case
  when repeat_interval = 'none' then 'once'
  when repeat_interval = 'twice_weekly' then 'custom'
  else repeat_interval
end
where repeat_interval in ('none', 'twice_weekly');

alter table public.reminders
  alter column repeat_interval set default 'once',
  add constraint reminders_repeat_interval_check
    check (repeat_interval in (
      'once',
      'daily',
      'weekly',
      'custom',
      'monday',
      'tuesday',
      'wednesday',
      'thursday',
      'friday',
      'saturday',
      'sunday'
    ));

drop trigger if exists set_reminders_updated_at on public.reminders;
create trigger set_reminders_updated_at
before update on public.reminders
for each row
execute function public.set_updated_at();

create index if not exists idx_reminders_user_status_time
on public.reminders(user_id, status, reminder_time);

create index if not exists idx_reminders_due_email
on public.reminders(status, reminder_time, notified_at)
where email_enabled = true;


-- ---------------------------------------------------------------------------------------------------------
-- Scheduled reminder emails through Supabase Cron (was 011, unchanged)
-- ---------------------------------------------------------------------------------------------------------

create extension if not exists pg_cron with schema extensions;
create extension if not exists pg_net with schema extensions;
create extension if not exists supabase_vault with schema vault;

create or replace function public.schedule_reminder_email_processor(
  cron_expression text default '*/5 * * * *',
  batch_limit integer default 25
)
returns void
language plpgsql
security definer
set search_path = public, extensions, vault
as $$
declare
  project_url text;
  function_invoke_key text;
  processor_token text;
begin
  select decrypted_secret
  into project_url
  from vault.decrypted_secrets
  where name = 'project_url';

  select decrypted_secret
  into function_invoke_key
  from vault.decrypted_secrets
  where name in ('function_invoke_key', 'publishable_key')
  order by case when name = 'function_invoke_key' then 0 else 1 end
  limit 1;

  select decrypted_secret
  into processor_token
  from vault.decrypted_secrets
  where name = 'reminder_processor_token';

  if project_url is null or function_invoke_key is null then
    raise exception 'Missing Vault secrets. Add project_url and function_invoke_key before scheduling reminder emails.';
  end if;

  if batch_limit < 1 or batch_limit > 100 then
    raise exception 'batch_limit must be between 1 and 100.';
  end if;

  if exists (select 1 from cron.job where jobname = 'process-reminder-emails') then
    perform cron.unschedule('process-reminder-emails');
  end if;

  perform cron.schedule(
    'process-reminder-emails',
    cron_expression,
    format(
      $job$
      select net.http_post(
        url := %L,
        headers := jsonb_build_object(
          'Content-Type', 'application/json',
          'Authorization', 'Bearer ' || %L,
          'X-Reminder-Processor-Token', %L
        ),
        body := jsonb_build_object(
          'source', 'supabase_cron',
          'time', now()::text
        )
      ) as request_id;
      $job$,
      rtrim(project_url, '/') || '/functions/v1/process-reminders?limit=' || batch_limit,
      function_invoke_key,
      coalesce(processor_token, '')
    )
  );
end;
$$;

create or replace function public.unschedule_reminder_email_processor()
returns void
language plpgsql
security definer
set search_path = public, extensions
as $$
begin
  if exists (select 1 from cron.job where jobname = 'process-reminder-emails') then
    perform cron.unschedule('process-reminder-emails');
  end if;
end;
$$;
