-- Makes the Tehran model the one clinicians are given. The four Framingham models stay for the technical comparison.
--
-- Apply this AFTER the release that contains the Tehran model is live. An older version does not know the name, and new
-- assessments would fail. To go back, set is_default on 'logistic_regression' the same way. Safe to run again.

begin;

-- Only one default is allowed (idx_ml_models_single_default), so clear it first.
update public.ml_models set is_default = false where is_default and model_name <> 'tehran_network';
update public.ml_models set is_default = true where model_name = 'tehran_network';

commit;
