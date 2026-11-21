-- Two intake answers needed by the Framingham FasterRisk score card, which now scores patient assessments.
-- Both are nullable: older assessments did not ask them.

alter table public.assessments_input
  add column if not exists cigarettes_per_day text
    check (cigarettes_per_day in ('under_10', '10_or_more')),
  add column if not exists diagnosed_hypertension text
    check (diagnosed_hypertension in ('yes', 'no', 'unsure'));
