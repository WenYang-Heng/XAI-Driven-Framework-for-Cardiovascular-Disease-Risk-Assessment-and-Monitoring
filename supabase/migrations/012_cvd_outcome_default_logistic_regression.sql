-- 10-year CVD outcome: refresh model metrics and make logistic regression the default model.
--
-- server-ml now trains on app/resources/framingham_cvd.csv, whose outcome (TenYearCVD: first MI,
-- coronary death or stroke within 10 years) was rebuilt from the NHLBI teaching dataset's event dates.
-- See docs/Teaching_Dataset_Experiment.md. Metrics below come from the retrained models
-- (test split of 746 patients, threshold 0.20; 5-fold CV on the training split).
--
-- Logistic regression becomes the default: over 50 random splits its AUC (0.777 +/- 0.026) matches or
-- beats random forest (0.773), XGBoost (0.767) and the score card (0.742), and it overfits least.
-- model_version keeps its 'framingham-chd10-' prefix because the API and stored predictions use it.

begin;

update public.ml_models
set description = 'Gradient boosted tree model for 10-year CVD risk (first MI, coronary death or stroke; Framingham).',
    dataset_name = 'Framingham Heart Study',
    accuracy = 0.8418, precision = 0.2371, sensitivity_recall = 0.3433,
    specificity = 0.891, f1_score = 0.2805, auc_roc = 0.7586,
    brier_score = 0.0772, decision_threshold = 0.2,
    cross_validation = '{"folds": 5, "auc_roc_mean": 0.7606, "auc_roc_std": 0.0136, "brier_score_mean": 0.0749, "brier_score_std": 0.0019}'::jsonb,
    confusion_matrix = '{"true_negative": 605, "false_positive": 74, "false_negative": 44, "true_positive": 23}'::jsonb,
    metrics_updated_at = '2026-11-17T12:35:58+00:00'
where model_name = 'xgboost';
update public.ml_models
set description = 'Tree ensemble model for 10-year CVD risk (first MI, coronary death or stroke; Framingham).',
    dataset_name = 'Framingham Heart Study',
    accuracy = 0.8646, precision = 0.2571, sensitivity_recall = 0.2687,
    specificity = 0.9234, f1_score = 0.2628, auc_roc = 0.7489,
    brier_score = 0.0763, decision_threshold = 0.2,
    cross_validation = '{"folds": 5, "auc_roc_mean": 0.7717, "auc_roc_std": 0.01, "brier_score_mean": 0.0742, "brier_score_std": 0.0011}'::jsonb,
    confusion_matrix = '{"true_negative": 627, "false_positive": 52, "false_negative": 49, "true_positive": 18}'::jsonb,
    metrics_updated_at = '2026-11-17T12:35:58+00:00'
where model_name = 'random_forest';
update public.ml_models
set description = 'Neural network model for 10-year CVD risk (first MI, coronary death or stroke; Framingham).',
    dataset_name = 'Framingham Heart Study',
    accuracy = 0.7627, precision = 0.1726, sensitivity_recall = 0.4328,
    specificity = 0.7953, f1_score = 0.2468, auc_roc = 0.6449,
    brier_score = 0.0855, decision_threshold = 0.2,
    cross_validation = '{"folds": 5, "auc_roc_mean": 0.6564, "auc_roc_std": 0.0632, "brier_score_mean": 0.0862, "brier_score_std": 0.0078}'::jsonb,
    confusion_matrix = '{"true_negative": 540, "false_positive": 139, "false_negative": 38, "true_positive": 29}'::jsonb,
    metrics_updated_at = '2026-11-17T12:35:58+00:00'
where model_name = 'neural_network';
update public.ml_models
set description = 'Linear model for 10-year CVD risk (first MI, coronary death or stroke; Framingham).',
    dataset_name = 'Framingham Heart Study',
    accuracy = 0.8405, precision = 0.24, sensitivity_recall = 0.3582,
    specificity = 0.8881, f1_score = 0.2874, auc_roc = 0.7444,
    brier_score = 0.0787, decision_threshold = 0.2,
    cross_validation = '{"folds": 5, "auc_roc_mean": 0.7831, "auc_roc_std": 0.0064, "brier_score_mean": 0.073, "brier_score_std": 0.002}'::jsonb,
    confusion_matrix = '{"true_negative": 603, "false_positive": 76, "false_negative": 43, "true_positive": 24}'::jsonb,
    metrics_updated_at = '2026-11-17T12:35:58+00:00'
where model_name = 'logistic_regression';
update public.ml_models
set description = 'Points-based score card for 10-year CVD risk (first MI, coronary death or stroke; Framingham), learned with FasterRisk.',
    dataset_name = 'Framingham Heart Study',
    accuracy = 0.8606, precision = 0.2319, sensitivity_recall = 0.2388,
    specificity = 0.9219, f1_score = 0.2353, auc_roc = 0.722,
    brier_score = 0.0803, decision_threshold = 0.2,
    cross_validation = '{"folds": 5, "auc_roc_mean": 0.7478, "auc_roc_std": 0.0304, "brier_score_mean": 0.0748, "brier_score_std": 0.0023}'::jsonb,
    confusion_matrix = '{"true_negative": 626, "false_positive": 53, "false_negative": 51, "true_positive": 16}'::jsonb,
    metrics_updated_at = '2026-11-17T12:35:58+00:00'
where model_name = 'fasterrisk';

-- Only one default is allowed (idx_ml_models_single_default), so clear it first.
update public.ml_models set is_default = false where is_default and model_name <> 'logistic_regression';
update public.ml_models set is_default = true where model_name = 'logistic_regression';

commit;
