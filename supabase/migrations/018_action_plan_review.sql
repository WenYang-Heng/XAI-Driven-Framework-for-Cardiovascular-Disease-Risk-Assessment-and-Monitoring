-- Clinician review of action plans and per-patient standing instructions (docs/action-plan-clinician-review.md).
--
-- The patient's doctor is the one in public.doctor_patient_assignments (017). Only server-api reads and writes these
-- tables (direct connection), so row level security is on with no policies.
-- Safe to re-run. Depends on 001-003 (action_plans, action_items, set_updated_at), 015 and 017 (doctor_profiles).

begin;

-- ---------------------------------------------------------------------------------------------------------
-- Standing instructions: one row per patient, set by their doctor; every new plan follows them
-- ---------------------------------------------------------------------------------------------------------

create table if not exists public.patient_care_directives (
  patient_id uuid primary key references auth.users(id) on delete cascade,
  doctor_id uuid not null references public.doctor_profiles(user_id) on delete restrict,
  -- null = no clearance given; the rules decide (light activity at a high estimate or a "yes" safety answer).
  exercise_clearance text check (exercise_clearance in ('moderate', 'light', 'none')),
  -- Safety-question keys (action_plan_rules.yaml exercise.screening.questions) the doctor already knew about when
  -- giving the clearance. A "yes" answer not in this list suspends the clearance.
  acknowledged_safety_flags jsonb not null default '[]'::jsonb check (jsonb_typeof(acknowledged_safety_flags) = 'array'),
  max_minutes integer check (max_minutes between 5 and 60),
  max_sessions integer check (max_sessions between 1 and 7),
  -- Keys of action_plan_rules.yaml clinical_diet_tags, e.g. ["high_potassium"].
  clinical_diet_tags jsonb not null default '[]'::jsonb check (jsonb_typeof(clinical_diet_tags) = 'array'),
  foods_to_avoid jsonb not null default '[]'::jsonb check (jsonb_typeof(foods_to_avoid) = 'array'),
  diet_focus jsonb not null default '[]'::jsonb check (jsonb_typeof(diet_focus) = 'array'),
  topics_include jsonb not null default '[]'::jsonb check (jsonb_typeof(topics_include) = 'array'),
  topics_exclude jsonb not null default '[]'::jsonb check (jsonb_typeof(topics_exclude) = 'array'),
  follow_up_timing text check (follow_up_timing in (
    'within one week', 'within two weeks', 'within one month', 'within two months', 'within 3 to 6 months', 'within 12 months'
  )),
  doctor_note text check (char_length(doctor_note) <= 1000),
  created_at timestamp with time zone not null default now(),
  updated_at timestamp with time zone not null default now()
);

create index if not exists idx_patient_care_directives_doctor
on public.patient_care_directives(doctor_id);


-- ---------------------------------------------------------------------------------------------------------
-- Plan review state (current) on action_plans; history in action_plan_reviews
-- ---------------------------------------------------------------------------------------------------------

alter table public.action_plans
  add column if not exists review_status text not null default 'not_reviewed',
  add column if not exists modified_since_review boolean not null default false,
  -- Set when the plan enters the doctor's queue ("Ask my doctor to review", or a suspended clearance).
  add column if not exists review_requested_at timestamp with time zone,
  -- Why it is in the queue, e.g. ["very_high_blood_pressure", "new_safety_answer"].
  add column if not exists review_flags jsonb not null default '[]'::jsonb;

do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'action_plans_review_status_check') then
    alter table public.action_plans add constraint action_plans_review_status_check
      check (review_status in ('not_reviewed', 'reviewed', 'reviewed_with_changes', 'please_book_visit'));
  end if;
  if not exists (select 1 from pg_constraint where conname = 'action_plans_review_flags_check') then
    alter table public.action_plans add constraint action_plans_review_flags_check
      check (jsonb_typeof(review_flags) = 'array');
  end if;
end $$;

create index if not exists idx_action_plans_review_queue
on public.action_plans(review_requested_at)
where review_requested_at is not null and review_status = 'not_reviewed';

create table if not exists public.action_plan_reviews (
  review_id uuid primary key default gen_random_uuid(),
  action_plan_id uuid not null references public.action_plans(action_plan_id) on delete cascade,
  doctor_id uuid not null references public.doctor_profiles(user_id) on delete restrict,
  status text not null check (status in ('reviewed', 'reviewed_with_changes', 'please_book_visit')),
  note_to_patient text check (char_length(note_to_patient) <= 1000),
  -- The items exactly as the doctor approved them (patients can still swap or remove unlocked items afterwards).
  reviewed_items_snapshot jsonb not null default '[]'::jsonb check (jsonb_typeof(reviewed_items_snapshot) = 'array'),
  reviewed_at timestamp with time zone not null default now()
);

create index if not exists idx_action_plan_reviews_plan
on public.action_plan_reviews(action_plan_id, reviewed_at desc);


-- ---------------------------------------------------------------------------------------------------------
-- Per-item doctor decisions: the accuracy dataset
-- ---------------------------------------------------------------------------------------------------------

create table if not exists public.action_item_feedback (
  feedback_id uuid primary key default gen_random_uuid(),
  -- No foreign key: the record must survive the item being removed.
  action_item_id uuid,
  action_plan_id uuid not null references public.action_plans(action_plan_id) on delete cascade,
  doctor_id uuid not null references public.doctor_profiles(user_id) on delete restrict,
  verdict text not null check (verdict in ('ok', 'edited', 'removed', 'added')),
  reason_codes jsonb not null default '[]'::jsonb check (
    jsonb_typeof(reason_codes) = 'array'
    and reason_codes <@ '["wrong_factor", "wrong_number", "unsafe", "doesnt_fit", "too_generic"]'::jsonb
  ),
  comment text check (char_length(comment) <= 1000),
  before_json jsonb,
  after_json jsonb,
  created_at timestamp with time zone not null default now()
);

create index if not exists idx_action_item_feedback_plan
on public.action_item_feedback(action_plan_id);


-- ---------------------------------------------------------------------------------------------------------
-- Item provenance and locking
-- ---------------------------------------------------------------------------------------------------------

alter table public.action_items
  add column if not exists source text not null default 'ai',
  add column if not exists locked boolean not null default false;

do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'action_items_source_check') then
    alter table public.action_items add constraint action_items_source_check
      check (source in ('ai', 'template', 'doctor'));
  end if;
end $$;

-- Items of plans written entirely from templates (no AI) were templates, not AI text.
update public.action_items item
set source = 'template'
from public.action_plans plan
where plan.action_plan_id = item.action_plan_id
  and plan.generated_by = 'rule_based'
  and item.source = 'ai';


-- ---------------------------------------------------------------------------------------------------------
-- updated_at trigger and row level security
-- ---------------------------------------------------------------------------------------------------------

drop trigger if exists set_patient_care_directives_updated_at on public.patient_care_directives;
create trigger set_patient_care_directives_updated_at
before update on public.patient_care_directives
for each row
execute function public.set_updated_at();

alter table public.patient_care_directives enable row level security;
alter table public.action_plan_reviews enable row level security;
alter table public.action_item_feedback enable row level security;

commit;
