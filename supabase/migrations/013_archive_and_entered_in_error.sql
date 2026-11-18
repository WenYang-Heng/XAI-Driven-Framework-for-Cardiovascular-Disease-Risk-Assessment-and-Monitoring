-- Clinical records are corrected, never deleted (MMC Guideline 002/2006: medical records
-- must be kept). A clinician can archive a patient or mark an assessment as entered in
-- error; both keep the record, store who did it and why, and are written to activity_logs.

begin;

alter table public.patient_cases
  add column if not exists archived_at timestamp with time zone,
  add column if not exists archived_by uuid references public.user_profiles(user_id) on delete set null,
  add column if not exists archive_reason text;

alter table public.prediction_results
  add column if not exists entered_in_error_at timestamp with time zone,
  add column if not exists entered_in_error_by uuid references public.user_profiles(user_id) on delete set null,
  add column if not exists entered_in_error_reason text;

-- Readings saved with an assessment entered in error are flagged too, so pre-fill skips them.
alter table public.patient_measurements
  add column if not exists entered_in_error_at timestamp with time zone,
  add column if not exists entered_in_error_by uuid references public.user_profiles(user_id) on delete set null,
  add column if not exists entered_in_error_reason text;

-- Worklists and overviews only read current results.
create index if not exists idx_prediction_results_current
on public.prediction_results(created_at desc)
where entered_in_error_at is null;

commit;
