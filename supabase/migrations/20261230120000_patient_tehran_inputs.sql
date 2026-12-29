-- Patient check-ins for the Tehran model: the answers it needs that the patient form did not ask or store before.
--
-- Apply this BEFORE switching patients to the model (PATIENT_RISK_MODEL=tehran_network on server-api). It is safe while the
-- score card is in use. Older check-ins keep null here: a reading is never made up from the range they were saved with.
-- assessments.risk_score and risk_category stay null when no percentage applies. Safe to run again.

begin;

alter table public.assessments_input
  -- mg/dL, like total_cholesterol.
  add column if not exists hdl_cholesterol numeric check (hdl_cholesterol between 10 and 200),
  add column if not exists fasting_glucose numeric check (fasting_glucose between 40 and 500),
  add column if not exists bp_medication text check (bp_medication in ('yes', 'no')),
  add column if not exists earlier_heart_disease text check (earlier_heart_disease in ('yes', 'no')),
  add column if not exists earlier_stroke text check (earlier_stroke in ('yes', 'no'));

commit;
