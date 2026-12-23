-- Neural network retrained with new settings (one layer of 16 units, alpha 3, no early stopping).
--
-- Early stopping used to end training before the risk estimates were calibrated (test AUC 0.645, average
-- risk 13.6% against 9.0% observed). See server-ml/README.md. Metrics use the test split of 746 patients,
-- threshold 0.20, and 5-fold CV on the training split. Logistic regression stays the default model.
--
-- Apply this together with the server-ml release that contains the new settings. Safe to run again.

begin;

update public.ml_models
set accuracy = 0.8445, precision = 0.2525, sensitivity_recall = 0.3731,
    specificity = 0.891, f1_score = 0.3012, auc_roc = 0.741,
    brier_score = 0.0772, decision_threshold = 0.2,
    cross_validation = '{"folds": 5, "auc_roc_mean": 0.7838, "auc_roc_std": 0.0069, "brier_score_mean": 0.0729, "brier_score_std": 0.0018}'::jsonb,
    confusion_matrix = '{"true_negative": 605, "false_positive": 74, "false_negative": 42, "true_positive": 25}'::jsonb,
    metrics_updated_at = '2026-12-23T04:03:31.451999+00:00'
where model_name = 'neural_network';

-- The old chart describes the old network. A database without a saved chart is left without one.
update public.model_global_explanations
set dataset_name = 'Framingham Heart Study',
    samples_explained = 300,
    explainer_type = 'KernelExplainer',
    feature_importance = '[
     {"feature": "sex", "display_name": "Sex", "mean_abs_shap": 0.032278, "rank": 1},
     {"feature": "age", "display_name": "Age", "mean_abs_shap": 0.025374, "rank": 2},
     {"feature": "tot_chol", "display_name": "Total Cholesterol", "mean_abs_shap": 0.017367, "rank": 3},
     {"feature": "sys_bp", "display_name": "Systolic Blood Pressure", "mean_abs_shap": 0.015043, "rank": 4},
     {"feature": "dia_bp", "display_name": "Diastolic Blood Pressure", "mean_abs_shap": 0.011773, "rank": 5},
     {"feature": "cigs_per_day", "display_name": "Cigarettes per Day", "mean_abs_shap": 0.011504, "rank": 6},
     {"feature": "prevalent_hyp", "display_name": "Hypertension", "mean_abs_shap": 0.008963, "rank": 7},
     {"feature": "bmi", "display_name": "BMI", "mean_abs_shap": 0.008572, "rank": 8},
     {"feature": "bp_meds", "display_name": "On BP Medication", "mean_abs_shap": 0.006157, "rank": 9},
     {"feature": "glucose", "display_name": "Glucose", "mean_abs_shap": 0.005983, "rank": 10},
     {"feature": "diabetes", "display_name": "Diabetes", "mean_abs_shap": 0.004072, "rank": 11},
     {"feature": "current_smoker", "display_name": "Current Smoker", "mean_abs_shap": 0.003562, "rank": 12},
     {"feature": "heart_rate", "display_name": "Resting Heart Rate", "mean_abs_shap": 0.002657, "rank": 13},
     {"feature": "prevalent_stroke", "display_name": "Previous Stroke", "mean_abs_shap": 0.0, "rank": 14}
    ]'::jsonb,
    summary_text = 'The model is most influenced by Sex, Age, Total Cholesterol, Systolic Blood Pressure, and Diastolic Blood Pressure. These features have the strongest average impact on the model''s 10-year CVD risk prediction across the dataset.',
    generation_status = 'completed',
    error_message = null,
    generated_at = '2026-12-23T04:03:31.451999+00:00',
    updated_at = '2026-12-23T04:03:31.451999+00:00'
where explanation_scope = 'global'
  and model_id = (select model_id from public.ml_models where model_name = 'neural_network');

commit;
