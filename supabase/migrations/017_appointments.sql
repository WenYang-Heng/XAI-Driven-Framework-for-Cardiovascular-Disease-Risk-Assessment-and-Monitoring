-- Doctor-patient appointments: doctor profiles, booking rules, weekly hours, one-off exceptions,
-- the permanent patient-to-doctor assignment, and the appointments themselves.
--
-- Times: appointments are absolute instants (timestamptz, stored as UTC). Weekly rules and exceptions are wall-clock
-- times (time / date) in the doctor's IANA timezone (doctor_profiles.timezone), turned into instants by server-api
-- (app/services/appointment_slots.py, ported from frontend/src/lib/appointments/slots.ts).
-- Weekdays use 0 = Sunday ... 6 = Saturday, matching JavaScript Date#getDay and the frontend types.
--
-- Only server-api reads and writes these tables (direct connection), so row level security is on with no policies.
-- Safe to re-run. Depends on 001-003 (public.set_updated_at) and Supabase's auth.users.

begin;

-- Needed so the exclusion constraint on appointments can compare doctor_id (uuid) with = inside a GiST index.
create extension if not exists btree_gist with schema extensions;


-- ---------------------------------------------------------------------------------------------------------
-- Doctor profiles (one per clinician account that takes bookings)
-- ---------------------------------------------------------------------------------------------------------

create table if not exists public.doctor_profiles (
  user_id uuid primary key references auth.users(id) on delete cascade,
  specialty text not null default '' check (length(specialty) <= 120),
  clinic text not null default '' check (length(clinic) <= 200),
  address text not null default '' check (length(address) <= 400),
  timezone text not null default 'Asia/Kuala_Lumpur' check (length(timezone) between 1 and 64),
  accepting_new_patients boolean not null default true,
  created_at timestamp with time zone not null default now(),
  updated_at timestamp with time zone not null default now()
);

comment on table public.doctor_profiles is
  'Clinician details shown to patients when they choose a doctor. Name comes from user_profiles.full_name.';
comment on column public.doctor_profiles.timezone is
  'IANA timezone; weekly rules and exceptions are wall-clock times in this zone.';


-- ---------------------------------------------------------------------------------------------------------
-- Booking rules (one row per doctor). Ranges match the frontend's validateSettings.
-- ---------------------------------------------------------------------------------------------------------

create table if not exists public.doctor_schedule_settings (
  doctor_id uuid primary key references public.doctor_profiles(user_id) on delete cascade,
  slot_minutes integer not null default 30 check (slot_minutes between 10 and 120),
  buffer_minutes integer not null default 0 check (buffer_minutes between 0 and 60),
  min_notice_minutes integer not null default 120 check (min_notice_minutes between 0 and 10080),
  booking_window_days integer not null default 60 check (booking_window_days between 1 and 365),
  cancel_cutoff_hours integer not null default 24 check (cancel_cutoff_hours between 0 and 168),
  created_at timestamp with time zone not null default now(),
  updated_at timestamp with time zone not null default now()
);


-- ---------------------------------------------------------------------------------------------------------
-- Weekly working hours (several ranges per weekday allowed, e.g. morning and afternoon)
-- ---------------------------------------------------------------------------------------------------------

create table if not exists public.availability_rules (
  id uuid primary key default gen_random_uuid(),
  doctor_id uuid not null references public.doctor_profiles(user_id) on delete cascade,
  day_of_week smallint not null check (day_of_week between 0 and 6),
  start_time time not null,
  -- Same day only (no overnight ranges); latest end is 23:59 like the frontend's HH:mm check.
  end_time time not null check (end_time <= time '23:59'),
  created_at timestamp with time zone not null default now(),
  check (start_time < end_time)
);

create index if not exists idx_availability_rules_doctor
on public.availability_rules(doctor_id, day_of_week);


-- ---------------------------------------------------------------------------------------------------------
-- One-off changes on a date in the doctor's timezone.
-- 'unavailable' with no times blocks the whole day (extra hours that date still count);
-- 'unavailable' with times removes that range; 'extra' always has times and adds a range.
-- ---------------------------------------------------------------------------------------------------------

create table if not exists public.availability_exceptions (
  id uuid primary key default gen_random_uuid(),
  doctor_id uuid not null references public.doctor_profiles(user_id) on delete cascade,
  exception_date date not null,
  kind text not null check (kind in ('unavailable', 'extra')),
  start_time time,
  end_time time check (end_time is null or end_time <= time '23:59'),
  reason text check (reason is null or length(reason) <= 300),
  created_at timestamp with time zone not null default now(),
  check ((start_time is null) = (end_time is null)),
  check (start_time is null or start_time < end_time),
  check (kind = 'unavailable' or start_time is not null)
);

create index if not exists idx_availability_exceptions_doctor_date
on public.availability_exceptions(doctor_id, exception_date);


-- ---------------------------------------------------------------------------------------------------------
-- Patient -> doctor assignment: one doctor per patient (primary key), chosen once by the patient.
-- The trigger below makes it permanent: doctor_id cannot be changed by an update. To move a patient,
-- an administrator deletes the row in SQL; the patient then chooses again.
-- ---------------------------------------------------------------------------------------------------------

create table if not exists public.doctor_patient_assignments (
  patient_id uuid primary key references auth.users(id) on delete cascade,
  doctor_id uuid not null references public.doctor_profiles(user_id) on delete cascade,
  assigned_at timestamp with time zone not null default now(),
  check (patient_id <> doctor_id)
);

create index if not exists idx_doctor_patient_assignments_doctor
on public.doctor_patient_assignments(doctor_id);

create or replace function public.prevent_doctor_reassignment()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if new.doctor_id is distinct from old.doctor_id or new.patient_id is distinct from old.patient_id then
    raise exception 'A patient''s doctor assignment is permanent; delete the row to reassign.'
      using errcode = 'check_violation';
  end if;
  return new;
end;
$$;

drop trigger if exists prevent_doctor_reassignment on public.doctor_patient_assignments;
create trigger prevent_doctor_reassignment
before update on public.doctor_patient_assignments
for each row
execute function public.prevent_doctor_reassignment();


-- ---------------------------------------------------------------------------------------------------------
-- Appointments
-- ---------------------------------------------------------------------------------------------------------

create table if not exists public.appointments (
  id uuid primary key default gen_random_uuid(),
  -- restrict: a doctor account with appointment history cannot be deleted by accident.
  doctor_id uuid not null references public.doctor_profiles(user_id) on delete restrict,
  patient_id uuid not null references auth.users(id) on delete cascade,
  start_time timestamp with time zone not null,
  end_time timestamp with time zone not null,
  status text not null default 'scheduled' check (status in ('scheduled', 'completed', 'cancelled', 'no_show')),
  reason text not null check (length(btrim(reason)) between 1 and 500),
  patient_notes text check (patient_notes is null or length(patient_notes) <= 2000),
  doctor_notes text check (doctor_notes is null or length(doctor_notes) <= 2000),
  cancel_reason text check (cancel_reason is null or length(cancel_reason) <= 300),
  rescheduled_from uuid references public.appointments(id) on delete set null,
  created_at timestamp with time zone not null default now(),
  updated_at timestamp with time zone not null default now(),
  check (end_time > start_time),
  check (patient_id <> doctor_id)
);

create index if not exists idx_appointments_doctor_start
on public.appointments(doctor_id, start_time);

create index if not exists idx_appointments_patient_start
on public.appointments(patient_id, start_time);

create index if not exists idx_appointments_rescheduled_from
on public.appointments(rescheduled_from)
where rescheduled_from is not null;

-- Last line of defence against double booking: two scheduled appointments for the same doctor may not overlap.
-- server-api also re-checks the slot (including buffer) before inserting; a violation (SQLSTATE 23P01) maps to
-- 409 SLOT_TAKEN. Back-to-back appointments are allowed because the ranges are half-open [start, end).
do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'appointments_no_overlap' and conrelid = 'public.appointments'::regclass
  ) then
    alter table public.appointments
      add constraint appointments_no_overlap
      exclude using gist (doctor_id with =, tstzrange(start_time, end_time, '[)') with &&)
      where (status = 'scheduled');
  end if;
end;
$$;


-- ---------------------------------------------------------------------------------------------------------
-- updated_at triggers and row level security
-- ---------------------------------------------------------------------------------------------------------

drop trigger if exists set_doctor_profiles_updated_at on public.doctor_profiles;
create trigger set_doctor_profiles_updated_at
before update on public.doctor_profiles
for each row
execute function public.set_updated_at();

drop trigger if exists set_doctor_schedule_settings_updated_at on public.doctor_schedule_settings;
create trigger set_doctor_schedule_settings_updated_at
before update on public.doctor_schedule_settings
for each row
execute function public.set_updated_at();

drop trigger if exists set_appointments_updated_at on public.appointments;
create trigger set_appointments_updated_at
before update on public.appointments
for each row
execute function public.set_updated_at();

alter table public.doctor_profiles enable row level security;
alter table public.doctor_schedule_settings enable row level security;
alter table public.availability_rules enable row level security;
alter table public.availability_exceptions enable row level security;
alter table public.doctor_patient_assignments enable row level security;
alter table public.appointments enable row level security;

commit;
