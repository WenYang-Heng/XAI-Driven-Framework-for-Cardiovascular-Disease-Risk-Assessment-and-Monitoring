-- Retire the FasterRisk score card from the app.
--
-- Its points map to a band-level event rate, not an estimate for the individual patient, and every input is a
-- yes/no cut-off. Logistic regression is just as readable and scored higher (AUC 0.777 vs 0.742 over 50 splits),
-- so the score card stays in server-ml only as a benchmark for the report.
--
-- The row is kept, not deleted: older assessments still name it. Inactive models cannot be set as the default.

begin;

update public.ml_models
set is_active = false,
    is_default = false
where model_name = 'fasterrisk';

commit;
