-- Batch prediction is no longer part of the project, so its two tables go.
--
-- This deletes their rows for good. Check that both tables are empty first. Apply it AFTER releasing the version without
-- the batch endpoints: the version before it still reads both tables. Assessments are kept, because they are saved in
-- prediction_requests and prediction_results. Safe to run again.

begin;

-- The rows table points at uploaded_files, so it goes first. No cascade: if anything else uses a table, this stops.
drop table if exists public.batch_prediction_rows;
drop table if exists public.uploaded_files;

commit;
