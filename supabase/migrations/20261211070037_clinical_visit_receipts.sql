begin;

-- Each form submission may be retried after a lost response.
create table public.clinical_visit_receipts (
  patient_case_id uuid not null references public.patient_cases(patient_case_id),
  clinician_id uuid not null references public.user_profiles(user_id),
  submission_id uuid not null,
  payload_hash text not null,
  response jsonb not null,
  primary key (patient_case_id, clinician_id, submission_id)
);
alter table public.clinical_visit_receipts enable row level security;

-- The historical Framingham version prefix was shared by two different outcomes.
-- Keep those records explicitly ambiguous unless a model version identifies the target.
alter table public.prediction_results add column outcome text not null default 'unknown'
  check (outcome in ('cvd_10y', 'cleveland_disease', 'unknown'));
update public.prediction_results pr set outcome = 'cleveland_disease'
from public.prediction_requests req
where req.request_id = pr.request_id and req.feature_set = 'uci_cleveland';

update public.ml_models
set model_version = 'framingham-cvd10-' || model_name
where model_version = 'framingham-chd10-' || model_name;

commit;
