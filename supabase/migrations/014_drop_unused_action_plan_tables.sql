-- Drop action-plan tables that are no longer used.
--
-- action_item_checkins (012): daily tick-offs. The action plan no longer has tick-offs; step-ups ("This felt
--   easy") are kept with each action's goal history in action_plans.generation_metadata instead.
-- action_plan_week_reviews (013): weekly reviews of a fixed multi-week plan. Plans no longer have weeks.
--
-- Migrations 012 and 013 are left unchanged (already applied); this migration removes their tables.

drop table if exists public.action_plan_week_reviews;
drop table if exists public.action_item_checkins;
