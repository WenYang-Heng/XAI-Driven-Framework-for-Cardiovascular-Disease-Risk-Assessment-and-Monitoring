# server-ml

FastAPI machine learning service that estimates **10-year cardiovascular disease (CVD) risk**. The clinician side uses the [Tehran model](#tehran-model-the-clinician-default). Four models trained on the Framingham Heart Study teaching dataset are kept for older assessments and as a fallback, and the patient side has its own score card.

The Framingham dataset ships with the service at `app/resources/framingham_cvd.csv` (4,240 rows; 3,730 are used after dropping rows with a missing value and people who had already had a stroke), so no download is needed. Its models are trained on demand and cached as `.pkl` artifacts.

## Requirements

- Python 3.10–3.12 (the pinned dependencies do not build on 3.14)
- macOS: `brew install libomp` (required by XGBoost)

## Setup

```powershell
cd server-ml
python -m venv .venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -r requirements-fasterrisk.txt
pip install --no-deps fasterrisk==0.1.10
```

`fasterrisk` is installed without its dependencies because it pins old pandas and scikit-learn versions (see `requirements-fasterrisk.txt`).

If you already installed the dependencies before the XGBoost compatibility fix, run:

```powershell
pip install --upgrade xgboost==2.1.4
```

## Run

```powershell
uvicorn app.main:app --reload --host 0.0.0.0 --port 8001
```

Open:

- API root: http://localhost:8001
- Health check: http://localhost:8001/health
- Dataset summary: http://localhost:8001/dataset/summary
- Available models: http://localhost:8001/models
- Model metrics: http://localhost:8001/models/xgboost/metrics
- Interactive docs: http://localhost:8001/docs

The legacy `/api/v1` routes are still registered for compatibility.

## Dataset

Source: Framingham Heart Study teaching extract (Kaggle copy), with the outcome rebuilt from the event dates in the NHLBI teaching dataset. The target is `ten_year_cvd` (source column `TenYearCVD`): whether the participant had a first cardiovascular event (myocardial infarction, fatal coronary heart disease or stroke) within 10 years of the exam.

The Kaggle file's own `TenYearCHD` column is kept in the CSV but not used. It is 1 whenever follow-up for CHD ended within 10 years, so 265 of its 644 positives are people who died or left the study without a CHD event. See `docs/Teaching_Dataset_Experiment.md`.

| Binary class | Meaning | Rows | Percentage |
| --- | --- | ---: | ---: |
| `0` | No CVD event within 10 years | 3,846 | 91.2% |
| `1` | CVD event within 10 years | 369 | 8.8% |

The other 25 rows are people who had already had a stroke at the exam. Their outcome is blank, so they are not used. Of the 3,730 rows the models use, 334 (9.0%) are positive.

The Framingham models use 14 input features (API name ← source column):

| Feature | Source | Meaning |
| --- | --- | --- |
| `sex` | `male` | 1 = male, 0 = female |
| `age` | `age` | Years (training range 32–70) |
| `current_smoker` | `currentSmoker` | 1 = currently smokes |
| `cigs_per_day` | `cigsPerDay` | Cigarettes per day |
| `bp_meds` | `BPMeds` | 1 = on blood pressure medication |
| `prevalent_stroke` | `prevalentStroke` | 1 = previous stroke |
| `prevalent_hyp` | `prevalentHyp` | 1 = diagnosed hypertension |
| `diabetes` | `diabetes` | 1 = diabetic |
| `tot_chol` | `totChol` | Total cholesterol, mg/dL (people type and read mmol/L; see below) |
| `sys_bp` | `sysBP` | Systolic BP, mmHg |
| `dia_bp` | `diaBP` | Diastolic BP, mmHg |
| `bmi` | `BMI` | kg/m² |
| `heart_rate` | `heartRate` | Resting heart rate, bpm |
| `glucose` | `glucose` | mg/dL (people type and read mmol/L) |

The API and the models use mg/dL, the unit of the data. The app shows and accepts only mmol/L, the unit Malaysian labs report, and converts at the screen (cholesterol ×38.67, glucose ×18.016), so the unit changes no risk. Rule labels and comments are in mmol/L.

`education` is dropped: it is not a clinical risk factor and should not be collected by a clinical tool.

Rows with any missing value (glucose 388, BPMeds 53, totChol 50, cigsPerDay 29, BMI 19, heartRate 1; 489 rows in total) are dropped, as are people with a previous stroke, so every model trains and is tested on the same 3,730 records. The pipelines' median imputers are kept but have nothing to fill in.

Known limitations: a mid-20th-century US cohort that is predominantly white, ages 32–70, and no HDL cholesterol. NHLBI anonymised the teaching dataset and states it is not suitable for publication. People who died of other causes within 10 years count as no CVD event.

## Models

The prediction endpoint supports six model names:

- `tehran_network`: the clinician default (next section)
- `fasterrisk`: points-based score card (FasterRisk, Liu et al., NeurIPS 2022)
- `xgboost`
- `random_forest`
- `neural_network`
- `logistic_regression`

Use `model_name` in the prediction request body to choose the model. If omitted, the service uses `logistic_regression`. The app always sends a name: the default chosen by the admin.

Each request runs one model and needs only that model's inputs. `hdl` and `prevalent_chd` are required for the Tehran model; `cigs_per_day`, `prevalent_hyp`, `bmi` and `heart_rate` for the Framingham ones. A missing input is an error, never a guess.

### Tehran model (the clinician default)

`tehran_network` is the average of five small neural networks, written and trained in Keras (`scripts/tehran_keras.py`). The service reads the saved weights (`app/services/tehran_model.py`) and does not need Keras. Each input can only move the estimate in its known direction: for example, a higher blood pressure never lowers the risk.

| | |
| --- | --- |
| Data | Tehran Lipid and Glucose Study, shared by [Sardarinia et al. 2016](https://doi.org/10.1371/journal.pone.0167623) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). `app/resources/tehran_people.csv` keeps 10 inputs, the outcome and the split, without participant numbers or dates |
| Learned from | 2,793 adults aged 30+ with high blood pressure, raised blood sugar, or earlier heart disease or stroke: 2,244 for training, 549 held out, relatives kept together |
| Outcome | Heart attack, unstable angina, coronary disease on an angiogram, stroke or cardiovascular death within 10 years. Wider than the Framingham outcome, so percentages often read higher |
| 10 inputs | `sex`, `age`, `current_smoker`, `bp_meds`, `diabetes`, `tot_chol`, `hdl`, `sys_bp`, `glucose`, and `earlier_disease` (either `prevalent_chd` or `prevalent_stroke`) |

Results at the 20% line:

| People | Sensitivity | Specificity | AUC |
| --- | ---: | ---: | ---: |
| Held-out, at raised risk (549, 133 events) | 83.5% | 65.1% | 0.809 |
| Cross-checked, at raised risk, 10 repeats | 77.0% | 65.5% | 0.784 |
| Same group without earlier heart disease or stroke (2,425, 410 events) | 69.5% | 70.7% | 0.767 |
| Everyone aged 30+ (6,147, 743 events) | 64.2% | 84.2% | 0.838 |

The app shows a percentage only to people without earlier heart disease or stroke, so the third row describes the percentages clinicians see. It is just below the 70% sensitivity target. Not tested on Malaysian patients. Nobody in the study was under 30.

The service never trains this model. To train it again from the study's own data (about 2 minutes), make the environment in `requirements-keras.txt` and run `scripts/save_tehran_model.py`. Then run `scripts/check_tehran_model.py` in the service's environment for the accuracy, calibration, SHAP and LIME results, and the training tests with `.venv-keras/bin/python -m pytest tests/test_tehran_keras.py` (skipped where TensorFlow is missing, also in CI).

The weights changed on 2 January 2027, from SciPy to Keras training with the same design. The model version now ends in `-keras`; assessments saved before that keep the old version and their saved results. [Comparison](../docs/CVD_Dataset_Options.md#the-same-network-written-in-keras-2-january-2027).

### FasterRisk score card

`app/services/score_card.py` turns each input into readable yes/no rules (28 candidates such as "Systolic BP ≥ 140") and lets FasterRisk pick 6 of them, each worth −5 to +5 points. Risk = `1 / (1 + exp(-(intercept + points) / multiplier))`. A `fasterrisk` prediction also returns `xai.score_card`: every rule, its points and whether the patient meets it. That is the exact explanation, so SHAP and LIME on the card can be checked against it. `GET /models/fasterrisk/score-card` returns the whole card and its points-to-risk table.

## Pretrained Model Artifacts

The service can use saved `.pkl` model artifacts so the model does not need to retrain after every server restart.

Generate the four Framingham artifacts with:

```powershell
cd server-ml
.\venv\Scripts\python.exe scripts\train_models.py
```

This creates one artifact per model:

```text
data/models/xgboost.pkl
data/models/random_forest.pkl
data/models/neural_network.pkl
data/models/logistic_regression.pkl
```

When a prediction is requested, the service first checks whether the selected model artifact exists. If the `.pkl` file exists, the model is loaded from disk. If it does not exist, the service trains the model, saves the artifact, and then uses it for prediction.

## How the ML Model Works

For the Framingham models, the service trains a supervised binary classifier on the 14 features above:

1. Load `app/resources/framingham_cvd.csv` and rename columns to API names.
2. Split 80/20 train/test, stratified on the target (`random_state=42`).
3. Train the selected model on the training split (complete rows only).
4. Evaluate on the untouched test split, and run 5-fold stratified cross-validation on the training split.
5. Save the model as a `.pkl` artifact.

| Model | How it learns |
| --- | --- |
| `logistic_regression` | Learns feature weights and converts the weighted score into a probability. |
| `random_forest` | Builds many decision trees and averages their class probabilities. |
| `xgboost` | Builds boosted decision trees, where each tree improves on previous errors. |
| `neural_network` | Learns non-linear patterns through hidden layers and outputs class probabilities. |

No model uses class re-weighting. Re-weighting would inflate the probabilities, and a clinician must be able to read `risk_score = 0.18` as "about an 18% 10-year risk". Calibration is reported with the Brier score (lower is better).

Current results (test split, threshold 0.20):

| Model | AUC | Brier | Sensitivity | Specificity | 5-fold CV AUC |
| --- | ---: | ---: | ---: | ---: | ---: |
| `logistic_regression` | 0.744 | 0.079 | 0.36 | 0.89 | 0.783 ± 0.006 |
| `random_forest` | 0.749 | 0.076 | 0.27 | 0.92 | 0.772 ± 0.010 |
| `xgboost` | 0.759 | 0.077 | 0.34 | 0.89 | 0.761 ± 0.014 |
| `neural_network` | 0.741 | 0.077 | 0.37 | 0.89 | 0.784 ± 0.007 |
| `fasterrisk` | 0.722 | 0.080 | 0.24 | 0.92 | 0.748 ± 0.030 |

**Neural network settings (2026-12-23).** The first version (32 and 16 units, `alpha=0.01`, early stopping) stopped after about 20 rounds, before its risk estimates were calibrated: AUC 0.645, and average risk 13.6% against 9.0% observed. Sixteen settings were compared by 5-fold cross-validation repeated 3 times on the training split only, using log loss. The best, now in use, is one layer of 16 units with `alpha=3` and no early stopping. On the test split its average risk is 9.8%. `MODEL_SETTINGS_REVISION` in `risk_model.py` makes the service retrain an older saved network without touching the other models.

**Why logistic regression was the first default** (until 2026-12-28, and still the one to go back to). Accuracy does not separate the four Framingham models. Over 50 random 80/20 splits, mean AUC is 0.778 for the neural network, 0.777 for logistic regression, 0.773 for random forest and 0.765 for XGBoost, and each varies by about 0.025 between splits. The network's settings were chosen on data that overlaps those splits, so its figure may be slightly high. Logistic regression is preferred because it is the simplest, its average risk matches the observed rate, and its weights can be read directly.

The published Framingham General CVD score (BMI model) reaches 0.739 on the same test split. Only about 9% of people have an event, so few patients reach the 20% cut-off and sensitivity there is low; at a 10% cut-off the score card's sensitivity is 0.73 and specificity 0.63. The much higher AUCs seen on the UCI Cleveland dataset come from diagnostic inputs (angiography, stress tests), not from better risk prediction.

## How the Explanations Are Computed

The **SHAP baseline plus the signed contributions** reconstructs the model's predicted probability, within rounding error. A contribution of `0.042` adds 4.2 percentage points relative to the reference population. These values describe the model's output and do not establish clinical causation.

| Model | Per-patient SHAP | Global SHAP |
| --- | --- | --- |
| `random_forest`, `xgboost` | `TreeExplainer` (interventional, probability output) | `TreeExplainer` |
| `tehran_network`, `logistic_regression`, `neural_network` | `KernelExplainer`, `nsamples="auto"`, `l1_reg=False` | `KernelExplainer`, same settings |

Each assessment gets fresh explainers. The trained models and a fixed sample of 100 complete rows are shared. Kernel SHAP estimates contributions by sampling combinations of inputs. Using seed 42 for an individual prediction makes repeated explanations comparable with the same model and inputs. For a global chart, each sampled row has a separate, repeatable seed. SHAP 0.46 uses NumPy's shared random state, so the service protects it for one row at a time and restores it even when a calculation fails. Disabling L1 feature selection preserves smaller contributions. A previous stroke excludes a record from the first-event training data, so the stroke input is constant in this reference sample.

**LIME** fits a local approximation using the same reference sample, a fresh random generator seeded with 42, and categorical treatment for binary inputs. LIME weights describe the local approximation. They should not be summed with the SHAP baseline. LIME measures how the estimate responds when an input is not the patient's value, while SHAP compares the patient with the reference group. LIME can therefore rank an absent, uncommon condition highly: for logistic regression in a check of 200 test patients it put diabetes in the top five for all 195 who did not have it, and it shared about 3 of the top 5 factors with the model's own weights. The clinician result page uses SHAP for the main result, with a tick where LIME points the same way; LIME weights appear only in the technical comparison. The comparison table counts direction only when both absolute values are at least 0.005. This is a display convention.

The service checks every weight from each method (10 for the Tehran model, 14 for the others) and verifies the SHAP total against the score. If verification fails, `/predict` returns HTTP 503. Run `python -m pytest tests/test_xai.py` to check these safeguards, including concurrent assessments.

### Global SHAP for a local demo

Run `python scripts/save_global_shap.py --local` from `server-ml` to calculate the five model charts without a database. Each chart contains aggregate feature rankings from 300 samples. The API reads these files from the Git-ignored `server-api/data/global-shap/` directory only in in-memory mode. Regenerate them after changing the dataset or models. Run `npm run test:xai` from `frontend` to check validation of saved results and agreement counts.

## How the Risk Score Is Calculated

The risk score is the model's predicted probability for class `1`.

In this project:

```text
class 1 = CVD event within 10 years
```

So:

```text
risk_score = P(class 1 | patient clinical features)
```

The prediction function builds a one-row dataframe from the patient input, sends it to the selected trained model, and asks the model for class probabilities:

```python
def predict_risk(request: RiskPredictionRequest) -> RiskPredictionResponse:
    model = get_model(request.model_name)
    input_frame = pd.DataFrame([_feature_payload(request)], columns=FEATURE_COLUMNS)

    risk_score = round(float(model.predict_proba(input_frame)[0][1]), 4)
    predicted_class = 1 if risk_score >= HIGH_RISK_THRESHOLD else 0
    risk_level = _risk_level(risk_score)
```

The important line is:

```python
model.predict_proba(input_frame)[0][1]
```

It can be read like this:

| Code part | Meaning |
| --- | --- |
| `predict_proba(input_frame)` | Return probability values for each class. |
| `[0]` | Select the first patient row in the prediction batch. |
| `[1]` | Select the probability for class `1`, a CVD event within 10 years. |

The `predict_proba` output gives probabilities for both classes. For example, the model may return:

```text
model.predict_proba(input_frame) = [[0.32, 0.68]]
```

This means:

| Value | Meaning |
| --- | --- |
| `0.32` | Probability of class `0`, no CVD event within 10 years |
| `0.68` | Probability of class `1`, a CVD event within 10 years |

Therefore:

```text
risk_score = 0.68
```

This can be interpreted as:

```text
The model estimates a 68% probability that the patient has a CVD event within 10 years.
```

Different model types produce this probability in different ways:

| Model | How class `1` probability is produced |
| --- | --- |
| `logistic_regression` | Calculates a weighted sum of the patient features, then converts it to probability using a sigmoid function. |
| `random_forest` | Gets probability estimates from many decision trees and averages them. |
| `xgboost` | Combines boosted tree outputs and converts the final score into a probability. |
| `neural_network` | Passes the feature values through learned hidden layers and outputs class probabilities. |

For logistic regression, the simplified formula is:

```text
weighted_score = b0 + b1(sex) + b2(age) + b3(current_smoker) + ... + b14(glucose)
risk_score = 1 / (1 + e^(-weighted_score))
```

The other models do not use this exact formula, but they still return the same type of value:

```text
probability of class 1
```

## How the Risk Category Is Assigned

`risk_score` is the estimated probability of a CVD event within 10 years. It is banded using common 10-year-risk cut-offs:

| Risk score | Risk level |
| --- | --- |
| `< 0.10` | Low |
| `0.10` to `< 0.20` | Moderate |
| `>= 0.20` | High |

`predicted_class` is `1` when the patient is in the high band (`risk_score >= 0.20`). Accuracy, precision, sensitivity, specificity, F1 and the confusion matrix are all computed at this threshold, so "positive" means "flag for clinical action".

The rule-based `explanation` list names the modifiable risk factors that are out of range (smoking, BP ≥ 140/90, total cholesterol ≥ 240, diabetes or glucose ≥ 126, BMI ≥ 30, previous stroke). It also warns when age is outside the model's training range (32–70 for Framingham, 30–79 for Tehran), because that estimate is an extrapolation.

## Example Prediction

```powershell
$body = @{
  model_name = "logistic_regression"
  sex = 1
  age = 58
  current_smoker = 1
  cigs_per_day = 20
  bp_meds = 0
  prevalent_stroke = 0
  prevalent_hyp = 1
  diabetes = 0
  tot_chol = 260
  sys_bp = 150
  dia_bp = 95
  bmi = 29
  heart_rate = 80
  glucose = 90
} | ConvertTo-Json

Invoke-RestMethod http://localhost:8001/api/v1/predict -Method Post -ContentType "application/json" -Body $body
```

The first prediction for each model may take longer if its artifact has not been trained yet.

## Example Metrics Request

```powershell
Invoke-RestMethod http://localhost:8001/api/v1/models/random_forest/metrics
```

Metrics include accuracy, precision, sensitivity/recall, specificity, F1 score, AUC-ROC, Brier score, the decision threshold, 5-fold cross-validation (mean ± SD AUC and Brier), and confusion matrix values.

## Framingham Risk Score Card (FasterRisk)

Patient (general-user) assessments and the Lifestyle Simulator are scored by an **interpretable points-based score** for 10-year cardiovascular disease (first MI, fatal CHD or stroke), trained on the Framingham Heart Study with [FasterRisk](https://github.com/jiachangliu/FasterRisk) (Liu et al., NeurIPS 2022). It uses the same outcome and 80/20 split as the clinician models, with 8 rules (the clinician card has 6; see `docs/fasterrisk-card-size-comparison.md`).

```text
 1. Male                                          +3 points
 2. Age 50 or older                               +4 points
 3. Smokes 10+ cigarettes a day                   +2 points
 4. Diagnosed with hypertension                   +3 points
 5. Total cholesterol 5.2 mmol/L or higher        +2 points
 6. Diastolic BP 100 mmHg or higher               +3 points
 7. BMI 25 or higher (overweight)                 +2 points
 8. Glucose 7.0 mmol/L or higher                  +5 points

risk = 1 / (1 + exp(-(intercept + total_points) / multiplier))
```

The card is the whole model, so the explanation is exact. Test AUC 0.735 (logistic regression on 14 raw inputs: 0.744); 3,730 complete rows. Bands: low 0-10 points (< 10%), moderate 11-13, high 14+ (>= 20%).

| File | Purpose |
| --- | --- |
| `app/score_cards/framingham.json` | The trained card (committed, human-readable) |
| `app/services/framingham_score.py` | Scores a patient from the JSON card (no FasterRisk needed at runtime) |
| `app/services/framingham_dataset.py` | Candidate rules (training data comes from `app/services/dataset.py`, the clinician split) |
| `scripts/train_framingham_score.py` | Retrains the card (`--sweep` compares 3-10 lines, `--k N` picks a size) |
| `app/routers/framingham.py` | API endpoints |

- `GET /monitoring/fairness/{model_name}`: results by sex and age group for the admin page, from 5-fold predictions on the training study
- `POST /monitoring/drift`: compares recent clinician inputs with the training patients (PSI, values outside the training range). Assessments without one of the model's inputs are left out and counted
- `GET /framingham/score-card`: lines and points, a total-points-to-risk table, metrics
- `POST /predict/context`: puts one estimate in context: a typical person of the same age and sex, what each group of inputs adds or takes off, the range from 300 refits (logistic regression only) and how similar estimates turned out. Methods: `docs/clinician-result-page.md`
- `POST /framingham/predict`: total points, risk, risk level (low < 10%, moderate 10-20%, high >= 20%) and a line-by-line breakdown. Each line that applies also has `risk_if_not_applied`, the exact estimate without that line (used for "what if" messages).
- `POST /framingham/simulate`: scores up to 20 named input sets in one call (baseline, scenario, best achievable, single changes, pathway steps), each with the same fields as `/predict`. Used by the server-api Lifestyle Simulator.

To retrain, install FasterRisk **without** its dependencies (it pins old pandas/scikit-learn):

```powershell
pip install -r requirements-training.txt
pip install --no-deps fasterrisk==0.1.10
.venv\Scripts\python scripts\train_framingham_score.py
```

server-api maps intake answers to the card's inputs and turns the breakdown into patient-facing factors (no points shown); see `server-api/app/services/score_card.py`.
