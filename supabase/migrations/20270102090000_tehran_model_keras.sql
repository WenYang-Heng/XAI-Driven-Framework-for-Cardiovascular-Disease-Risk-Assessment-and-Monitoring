-- The Tehran model trained again, now with Keras: same people, inputs and design, new weights.
--
-- Its version ends in "-keras", so assessments saved before this keep the version they were made with.
-- Results are for the same 549 held-out adults as before, at the 20% line. See server-ml/README.md.
--
-- Apply this together with the release that contains the new weights: the global chart shows only when the version here
-- and in the release are the same. Safe to run again.

begin;

update public.ml_models
set model_version = 'tehran-cvd10-tehran_network-keras',
    accuracy = 0.6958, precision = 0.4336, sensitivity_recall = 0.8346,
    specificity = 0.6514, f1_score = 0.5707, auc_roc = 0.809,
    brier_score = 0.1423, decision_threshold = 0.2,
    cross_validation = '{"folds": 5, "auc_roc_mean": 0.7856, "auc_roc_std": 0.0324, "brier_score_mean": 0.137, "brier_score_std": 0.0032}'::jsonb,
    confusion_matrix = '{"true_negative": 271, "false_positive": 145, "false_negative": 22, "true_positive": 111}'::jsonb,
    metrics_updated_at = '2027-01-02T00:00:00+00:00'
where model_name = 'tehran_network';

-- The old chart describes the old weights. A database without a saved chart is left without one.
update public.model_global_explanations
set dataset_name = 'Tehran Lipid and Glucose Study',
    samples_explained = 300,
    explainer_type = 'KernelExplainer',
    feature_importance = '[
     {"feature": "age", "display_name": "Age", "mean_abs_shap": 0.047343, "rank": 1},
     {"feature": "sex", "display_name": "Sex", "mean_abs_shap": 0.02542, "rank": 2},
     {"feature": "earlier_disease", "display_name": "Earlier Heart Disease or Stroke", "mean_abs_shap": 0.024502, "rank": 3},
     {"feature": "bp_meds", "display_name": "On BP Medication", "mean_abs_shap": 0.020159, "rank": 4},
     {"feature": "diabetes", "display_name": "Diabetes", "mean_abs_shap": 0.019943, "rank": 5},
     {"feature": "sys_bp", "display_name": "Systolic Blood Pressure", "mean_abs_shap": 0.017699, "rank": 6},
     {"feature": "tot_chol", "display_name": "Total Cholesterol", "mean_abs_shap": 0.017193, "rank": 7},
     {"feature": "current_smoker", "display_name": "Current Smoker", "mean_abs_shap": 0.015447, "rank": 8},
     {"feature": "glucose", "display_name": "Glucose", "mean_abs_shap": 0.015078, "rank": 9},
     {"feature": "hdl", "display_name": "HDL Cholesterol", "mean_abs_shap": 0.009864, "rank": 10}
    ]'::jsonb,
    beeswarm_data = null,
    dependence_data = null,
    summary_text = 'The model is most influenced by Age, Sex, Earlier Heart Disease or Stroke, On BP Medication, and Diabetes. These features have the strongest average impact on the model''s 10-year CVD risk prediction across the dataset.',
    generation_status = 'completed',
    error_message = null,
    generated_at = '2027-01-02T00:00:00+00:00',
    updated_at = '2027-01-02T00:00:00+00:00'
where explanation_scope = 'global'
  and model_id = (select model_id from public.ml_models where model_name = 'tehran_network');

commit;
