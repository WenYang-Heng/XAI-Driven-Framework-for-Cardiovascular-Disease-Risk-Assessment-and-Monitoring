-- The Tehran model: two more clinician answers, the new model name, and its row with results and global chart.
--
-- Apply this BEFORE releasing the version that uses it: that version reads and writes the two new columns. It is safe
-- while the older version is live, because the default model does not change here. The next file changes it.
--
-- Data: Tehran Lipid and Glucose Study, Sardarinia et al. 2016 (doi 10.1371/journal.pone.0167623), CC BY 4.0.
-- Results are for the 549 held-out adults aged 30 or over with high blood pressure, raised blood sugar or earlier heart
-- disease or stroke, at the 20% line. See server-ml/README.md. Safe to run again.

begin;

-- Coronary heart disease diagnosed before the visit.
alter table public.patient_cases
  add column if not exists prevalent_chd smallint check (prevalent_chd in (0, 1));

-- HDL cholesterol in mg/dL, like the other saved lab values.
alter table public.patient_measurements
  add column if not exists hdl numeric check (hdl between 10 and 200);

alter table public.ml_models drop constraint if exists ml_models_model_name_check;
alter table public.ml_models
  add constraint ml_models_model_name_check
  check (model_name in ('tehran_network', 'xgboost', 'random_forest', 'neural_network', 'logistic_regression', 'fasterrisk'))
  not valid;

alter table public.prediction_requests drop constraint if exists prediction_requests_model_name_check;
alter table public.prediction_requests
  add constraint prediction_requests_model_name_check
  check (model_name in ('tehran_network', 'xgboost', 'random_forest', 'neural_network', 'logistic_regression', 'fasterrisk'))
  not valid;

alter table public.prediction_results drop constraint if exists prediction_results_model_name_check;
alter table public.prediction_results
  add constraint prediction_results_model_name_check
  check (model_name in ('tehran_network', 'xgboost', 'random_forest', 'neural_network', 'logistic_regression', 'fasterrisk'))
  not valid;

alter table public.uploaded_files drop constraint if exists uploaded_files_model_name_check;
alter table public.uploaded_files
  add constraint uploaded_files_model_name_check
  check (model_name in ('tehran_network', 'xgboost', 'random_forest', 'neural_network', 'logistic_regression', 'fasterrisk'))
  not valid;

alter table public.model_metric_snapshots drop constraint if exists model_metric_snapshots_model_name_check;
alter table public.model_metric_snapshots
  add constraint model_metric_snapshots_model_name_check
  check (model_name in ('tehran_network', 'xgboost', 'random_forest', 'neural_network', 'logistic_regression', 'fasterrisk'))
  not valid;

insert into public.ml_models (
  model_name, display_name, description, model_version, dataset_name, is_active,
  accuracy, precision, sensitivity_recall, specificity, f1_score, auc_roc, brier_score, decision_threshold,
  cross_validation, confusion_matrix, metrics_updated_at
)
values (
  'tehran_network',
  'Tehran Model',
  'Average of five small networks for 10-year risk of coronary heart disease, stroke or cardiovascular death (Tehran Lipid and Glucose Study). Each input can only move the estimate in its known direction.',
  'tehran-cvd10-tehran_network',
  'Tehran Lipid and Glucose Study',
  true,
  0.6903, 0.428, 0.8271, 0.6466, 0.5641, 0.8055, 0.1441, 0.2,
  '{"folds": 5, "auc_roc_mean": 0.7871, "auc_roc_std": 0.0331, "brier_score_mean": 0.1369, "brier_score_std": 0.0035}'::jsonb,
  '{"true_negative": 269, "false_positive": 147, "false_negative": 23, "true_positive": 110}'::jsonb,
  '2026-12-27T16:09:41.509322+00:00'
)
on conflict (model_name) do update
set display_name = excluded.display_name,
    description = excluded.description,
    model_version = excluded.model_version,
    dataset_name = excluded.dataset_name,
    is_active = true,
    accuracy = excluded.accuracy,
    precision = excluded.precision,
    sensitivity_recall = excluded.sensitivity_recall,
    specificity = excluded.specificity,
    f1_score = excluded.f1_score,
    auc_roc = excluded.auc_roc,
    brier_score = excluded.brier_score,
    decision_threshold = excluded.decision_threshold,
    cross_validation = excluded.cross_validation,
    confusion_matrix = excluded.confusion_matrix,
    metrics_updated_at = excluded.metrics_updated_at;

-- Replaces only this model's own chart, so the file can run again.
delete from public.model_global_explanations
where explanation_scope = 'global'
  and model_id = (select model_id from public.ml_models where model_name = 'tehran_network');

insert into public.model_global_explanations (
  model_id, dataset_name, samples_explained, explainer_type, explanation_scope, feature_importance,
  summary_text, generation_status, generated_at, updated_at
)
select
  model_id,
  'Tehran Lipid and Glucose Study',
  300,
  'KernelExplainer',
  'global',
  '[
     {"feature": "age", "display_name": "Age", "mean_abs_shap": 0.048182, "rank": 1},
     {"feature": "sex", "display_name": "Sex", "mean_abs_shap": 0.026343, "rank": 2},
     {"feature": "earlier_disease", "display_name": "Earlier Heart Disease or Stroke", "mean_abs_shap": 0.024151, "rank": 3},
     {"feature": "diabetes", "display_name": "Diabetes", "mean_abs_shap": 0.021131, "rank": 4},
     {"feature": "tot_chol", "display_name": "Total Cholesterol", "mean_abs_shap": 0.020965, "rank": 5},
     {"feature": "bp_meds", "display_name": "On BP Medication", "mean_abs_shap": 0.019382, "rank": 6},
     {"feature": "sys_bp", "display_name": "Systolic Blood Pressure", "mean_abs_shap": 0.016968, "rank": 7},
     {"feature": "current_smoker", "display_name": "Current Smoker", "mean_abs_shap": 0.015293, "rank": 8},
     {"feature": "glucose", "display_name": "Glucose", "mean_abs_shap": 0.013509, "rank": 9},
     {"feature": "hdl", "display_name": "HDL Cholesterol", "mean_abs_shap": 0.010516, "rank": 10}
    ]'::jsonb,
  'The model is most influenced by Age, Sex, Earlier Heart Disease or Stroke, Diabetes, and Total Cholesterol. These features have the strongest average impact on the model''s 10-year CVD risk prediction across the dataset.',
  'completed',
  '2026-12-27T16:09:41.509322+00:00',
  '2026-12-27T16:09:41.509322+00:00'
from public.ml_models
where model_name = 'tehran_network';

commit;
