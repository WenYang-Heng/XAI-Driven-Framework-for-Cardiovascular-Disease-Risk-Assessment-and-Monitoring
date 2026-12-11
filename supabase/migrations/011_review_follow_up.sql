-- Follow-up date on a clinician's review ("see again in 3 months"), shown on the
-- clinician overview and the patient page so patients are not lost to follow-up.

begin;

alter table public.domain_expert_feedback
  add column if not exists follow_up_on date;

create index if not exists idx_domain_expert_feedback_follow_up
on public.domain_expert_feedback(expert_id, follow_up_on)
where follow_up_on is not null;

commit;
