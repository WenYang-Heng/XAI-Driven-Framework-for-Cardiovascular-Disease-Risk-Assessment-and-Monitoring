-- FasterRisk: add the points-based score card as a model and make it the default
-- model clinicians are given. The four ML models stay active for model agreement.

begin;

-- Widen the model-name checks from 005 to allow 'fasterrisk'.
alter table public.ml_models drop constraint if exists ml_models_model_name_check;
alter table public.ml_models
  add constraint ml_models_model_name_check
  check (model_name in ('xgboost', 'random_forest', 'neural_network', 'logistic_regression', 'fasterrisk'))
  not valid;

alter table public.prediction_requests drop constraint if exists prediction_requests_model_name_check;
alter table public.prediction_requests
  add constraint prediction_requests_model_name_check
  check (model_name in ('xgboost', 'random_forest', 'neural_network', 'logistic_regression', 'fasterrisk'))
  not valid;

alter table public.prediction_results drop constraint if exists prediction_results_model_name_check;
alter table public.prediction_results
  add constraint prediction_results_model_name_check
  check (model_name in ('xgboost', 'random_forest', 'neural_network', 'logistic_regression', 'fasterrisk'))
  not valid;

alter table public.uploaded_files drop constraint if exists uploaded_files_model_name_check;
alter table public.uploaded_files
  add constraint uploaded_files_model_name_check
  check (model_name in ('xgboost', 'random_forest', 'neural_network', 'logistic_regression', 'fasterrisk'))
  not valid;

alter table public.model_metric_snapshots drop constraint if exists model_metric_snapshots_model_name_check;
alter table public.model_metric_snapshots
  add constraint model_metric_snapshots_model_name_check
  check (model_name in ('xgboost', 'random_forest', 'neural_network', 'logistic_regression', 'fasterrisk'))
  not valid;

insert into public.ml_models (model_name, display_name, description, model_version, dataset_name, is_active)
values (
  'fasterrisk',
  'FasterRisk Score Card',
  'Points-based score card for 10-year CHD risk (Framingham), learned with FasterRisk.',
  'framingham-chd10-fasterrisk',
  'Framingham Heart Study',
  true
)
on conflict (model_name) do update
set display_name = excluded.display_name,
    description = excluded.description,
    model_version = excluded.model_version,
    dataset_name = excluded.dataset_name,
    is_active = true;

-- Only one default is allowed (idx_ml_models_single_default), so clear it first.
update public.ml_models set is_default = false where is_default and model_name <> 'fasterrisk';
update public.ml_models set is_default = true where model_name = 'fasterrisk';

commit;
