-- Weekly reviews for action plans.
--
-- After each completed plan week, the app reviews ticked-off sessions (action_item_checkins) and decides per
-- action whether to progress to the next week's step, hold, or ease off. One review per plan per week.
--
-- adherence:        {action_item_id: {done, planned, decision}}
-- pillar_adherence: {exercise|diet|habits: {done, planned}}
-- decision:         overall outcome for the week; 'skipped' marks an earlier week the user did not review
--                   (only the latest completed week is reviewed, so a break does not cause several ease-offs).
-- symptoms_flagged: the user reported chest pain, fainting or unusual breathlessness; no action progresses.
--
-- No row-level security, consistent with the other patient tables (server-api uses the service connection).

create table if not exists public.action_plan_week_reviews (
  review_id uuid primary key default gen_random_uuid(),

  action_plan_id uuid not null
    references public.action_plans(action_plan_id)
    on delete cascade,

  user_id uuid not null
    references auth.users(id)
    on delete cascade,

  week_number integer not null check (week_number >= 1),
  adherence jsonb not null default '{}'::jsonb,
  pillar_adherence jsonb not null default '{}'::jsonb,
  decision text not null check (decision in ('progress', 'hold', 'ease_off', 'skipped')),
  symptoms_flagged boolean not null default false,

  created_at timestamptz not null default now(),

  unique (action_plan_id, week_number)
);

create index if not exists idx_action_plan_week_reviews_plan
on public.action_plan_week_reviews(action_plan_id);
