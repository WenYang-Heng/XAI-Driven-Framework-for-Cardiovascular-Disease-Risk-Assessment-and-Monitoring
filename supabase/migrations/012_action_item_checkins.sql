-- Weekly tick-offs for action plan items.
--
-- Each action has a weekly goal (e.g. "10-minute walk, 3 times a week"), kept with the plan's per-item
-- metadata. A check-in records that the user did one session of that action on a calendar date (their local
-- date), so the app can show "2 of 3 this week" and overall plan progress. One check-in per action per day.

create table if not exists public.action_item_checkins (
  checkin_id uuid primary key default gen_random_uuid(),

  action_item_id uuid not null
    references public.action_items(action_item_id)
    on delete cascade,

  user_id uuid not null
    references auth.users(id)
    on delete cascade,

  check_date date not null,

  created_at timestamptz not null default now(),

  unique (action_item_id, check_date)
);

create index if not exists idx_action_item_checkins_item_date
on public.action_item_checkins(action_item_id, check_date);

create index if not exists idx_action_item_checkins_user
on public.action_item_checkins(user_id);
