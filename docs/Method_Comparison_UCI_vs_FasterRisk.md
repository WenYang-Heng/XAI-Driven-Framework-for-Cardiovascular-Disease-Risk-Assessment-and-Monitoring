# Risk Assessment Method Comparison: UCI ML Models vs Framingham FasterRisk

**Project:** XAI-Driven Cardiovascular Disease Risk Assessment Framework
**Prepared by:** Yen Hua Shen (22086174)
**For:** Supervisor review (Dr. Chiam Yin Kia)
**Date:** 2 November 2026 (dataset status updated 5 November 2026)
**Code:** branch `feature/framingham-fasterrisk`

---

## 1. Summary

We now have two working ways to produce a risk score for the Domain Expert module:

| | **Method A: current (FYP1)** | **Method B: new prototype** |
|---|---|---|
| Approach | Black-box ML models + post-hoc XAI (SHAP, LIME) | Interpretable-by-design points score card (FasterRisk) |
| Dataset | UCI Heart Disease (Cleveland) | Framingham Heart Study |
| Predicts | **Presence** of heart disease *now* (diagnosis) | **10-year risk** of coronary heart disease (prognosis) |
| Accuracy | Test AUC 0.92–0.95 | Test AUC 0.69 (ML models on the same data: 0.66–0.70) |

**Main finding:** On the same Framingham data, a 6-line points card is as accurate as Random Forest and the Neural Network (AUC 0.687 vs 0.683 / 0.688). Its explanation is exact, so it needs no SHAP or LIME.

**Main issue for discussion:** Method B cannot meet **NFR-02** (AUC ≥ 0.85, sensitivity ≥ 0.80, specificity ≥ 0.75). Neither can any ML model on Framingham. This reflects the harder prediction task, not a weaker method (see Section 6).

## 2. Current dataset status (as of 5 November 2026)

**In short:** the **running system still uses UCI Heart Disease**. Framingham exists on two side branches but is **not yet the system's dataset**. The final choice is still open (Section 8).

### Which dataset each part of the system uses

| Part of the system | Branch | Dataset | Status |
|---|---|---|---|
| Domain Expert assessment, SHAP/LIME, history, batch upload | `dev-wy` (and `feature/framingham-fasterrisk`, which is built on it) | **UCI Heart Disease** (13 inputs) | ✅ Live: the version running and demoed |
| Admin monitoring (performance, fairness, drift baseline) | `dev-wy` | **UCI Heart Disease** | ✅ Live; fairness and drift are computed on the 297 UCI patients |
| Patient (General User) risk score | `dev-wy` | **None**: a hand-weighted formula in the browser (`calculateDemoRisk`) | ⚠️ Not ML-based, so not comparable with clinician results |
| FasterRisk score card + 4 ML models with SHAP/LIME (this report) | `feature/framingham-fasterrisk` | **Framingham** | 🧪 Backend prototype only: separate `/framingham/...` endpoints, not connected to the UI |
| Clinician revamp (patient registry, review, what-if, report) | `revamp/framingham-clinician` | **Framingham** | 🟡 Separate branch, not merged with the admin monitoring work |

### Dataset details

| | UCI Heart Disease | Framingham Heart Study |
|---|---|---|
| Source | UCI ML Repository, dataset id 45 (Cleveland), downloaded by the ML service at start-up (`ucimlrepo`) | Public Framingham teaching dataset (Kaggle release, 4,240 rows). The same CSV file is used on both Framingham branches |
| File in repo | None. Fetched online; there is no offline fallback file yet | `revamp`: `server-ml/app/resources/framingham.csv` (committed). `feature`: downloaded to `server-ml/data/raw/framingham.csv` (git-ignored) |
| Rows used | **297** (303 minus rows with missing values) | **3,751** on `feature` (rows with missing values dropped); **4,240** on `revamp` (missing values imputed inside each model) |
| Outcome | `num > 0`: angiographic coronary disease present (diagnosis) | `TenYearCHD`: coronary heart disease within 10 years (prognosis) |
| Outcome rate | 46% | 15% |
| Inputs | 13: age, sex, chest pain type, resting BP, cholesterol, fasting blood sugar > 120, resting ECG, max heart rate, exercise angina, ST depression, ST slope, vessels on fluoroscopy, thallium | 14: sex, age, current smoker, cigarettes/day, BP medication, previous stroke, hypertension, diabetes, total cholesterol, systolic BP, diastolic BP, BMI, heart rate, glucose (`education` excluded) |
| Units | mg/dL (cholesterol), mmHg | mg/dL (cholesterol, glucose), mmHg |
| Sex balance (rows used) | 96 women / 201 men | 2,081 women / 1,670 men (`feature`) |
| Population | US patients referred for angiography (Cleveland Clinic) | US community cohort (Framingham, Massachusetts) |
| Malaysian patients? | No | No |

> **Correction to the FYP2 Progress Tracker** (sheet "Dataset Features"): it lists the Framingham CSV as *1,536 rows (1,373 complete)*. The CSV on both branches actually has **4,240 rows** (3,751 complete). The tracker's figures should be updated.

### What has to happen before FYP2 testing
1. **Choose one dataset** for both clinicians and patients (viva comment V2; tracker task 26).
2. **Merge the branches** so the chosen dataset, the admin monitoring work and the clinician features live on one branch.
3. **Re-baseline admin monitoring** (fairness, drift) on the chosen dataset if it changes from UCI.
4. **Update NFR-02** if the choice is Framingham (Section 6).

---

## 3. Method A: UCI models + SHAP/LIME (current system)

- **Data:** 297 patients (after dropping missing rows), 46% with disease. 13 clinical inputs: age, sex, chest pain type, resting BP, cholesterol, fasting blood sugar, resting ECG, max heart rate, exercise angina, ST depression, ST slope, **number of vessels on fluoroscopy (`ca`)**, **thallium stress test (`thal`)**.
- **Models:** XGBoost, Random Forest, Neural Network, Logistic Regression, on an 80/20 stratified split (60 test patients).
- **Output:** probability of disease. Risk bands: low < 35%, moderate 35–70%, high ≥ 70%. These cut-offs were chosen by us, not from clinical guidelines.
- **Explanation:** SHAP (contribution of each input) and LIME (local surrogate) for every prediction, plus a rule-based text summary.

| Model | Test AUC | Sensitivity | Specificity |
|---|---|---|---|
| XGBoost | 0.922 | 0.79 | 0.91 |
| Random Forest | 0.933 | 0.82 | 0.88 |
| Neural Network | 0.915 | 0.93 | 0.84 |
| Logistic Regression | **0.950** | 0.79 | 0.88 |

Threshold is 0.5. Random Forest and Neural Network meet NFR-02 in full. XGBoost and Logistic Regression fall just short on sensitivity (0.79 vs the 0.80 target).

## 4. Method B: Framingham + FasterRisk score card (new)

- **Data:** 3,751 people (after dropping missing rows), 15.2% developed coronary heart disease within 10 years. 14 inputs a patient or GP can provide: sex, age, smoking, cigarettes per day, BP medication, previous stroke, hypertension, diabetes, total cholesterol, systolic and diastolic BP, BMI, heart rate, glucose.
- **Method:** FasterRisk (Liu et al., NeurIPS 2022) learns a sparse score card with whole-number points from 28 readable yes/no rules (for example "Systolic BP ≥ 140"). The learned card:

| Rule | Points |
|---|---|
| Male | +2 |
| Age 45 or older | +3 |
| Age 55 or older | +3 |
| Smokes 10+ cigarettes a day | +2 |
| Diagnosed with hypertension | +3 |
| Glucose 126 mg/dL or higher | +5 |

  Total points convert to a risk: 0 → 2.7%, 5 → 9.8%, 8 → 20%, 13 → 50%, 18 → 80%.
- **Risk bands:** low < 10%, moderate 10–20%, high ≥ 20%. These are the usual 10-year CVD risk categories.
- **Fair comparison:** we also trained the same four ML models on Framingham (same inputs, same split, 751 test patients), with SHAP and LIME.

| Model | Train AUC | Test AUC | Brier ↓ | Sens / Spec at 20% risk | Sens / Spec at 10% risk |
|---|---|---|---|---|---|
| XGBoost | 0.849 | 0.664 | 0.128 | 0.49 / 0.76 | 0.77 / 0.49 |
| Random Forest | 0.820 | 0.683 | 0.123 | 0.43 / 0.78 | 0.86 / 0.39 |
| Neural Network | 0.750 | 0.688 | 0.123 | 0.50 / 0.75 | 0.82 / 0.46 |
| Logistic Regression | 0.748 | **0.700** | **0.122** | 0.45 / 0.79 | 0.82 / 0.47 |
| **FasterRisk card** | 0.733 | 0.687 | 0.125 | 0.49 / 0.73 | 0.77 / 0.53 |

## 5. Explainability comparison

| | Method A (SHAP / LIME) | Method B (score card) |
|---|---|---|
| Type | Post-hoc: estimates what the model did | Intrinsic: the card *is* the model |
| Faithful to the model? | Approximate. SHAP and LIME agree on only **3.0–3.6 of each patient's top 5 factors** (Framingham test) | Exact by construction |
| Readable by | Users who understand contribution charts | Anyone; can be printed and calculated by hand |
| Overall view | Global SHAP ranking | The card itself |
| What-if | Must re-run the model | Add or remove a line's points |
| Cost | Kernel SHAP and LIME need many model calls | Instant |

**Do the methods agree?** Yes, broadly. Global SHAP for all four Framingham ML models ranks **age, systolic BP, sex and cigarettes per day** in the top 5, and 3–4 of each model's top 5 inputs are on the card. One difference: the card chose *diagnosed hypertension* instead of *systolic BP*. The two carry overlapping information.

## 6. Why the AUCs are so different (0.95 vs 0.70)

This is **not** a fair comparison of the methods. The tasks differ:

1. **Diagnosis vs prognosis.** UCI asks whether this patient has disease now, using test results from a cardiac work-up (`ca` comes from fluoroscopy, `thal` from a thallium stress test). These inputs are almost answers in themselves. Framingham predicts an event up to **10 years ahead** from basic risk factors, which is inherently harder.
2. **Who is in the data.** UCI patients were already referred for angiography (46% positive). Framingham is a general community cohort (15% positive).
3. **Sample size.** UCI's test set is 60 patients, so its AUC is unstable (roughly ±0.05). Framingham's test set is 751.
4. **The literature agrees.** Our own FYP1 report (Section 2.3.2) cites SCORE external-validation AUCs of **0.71–0.84** for 10-year risk. That puts our 0.69–0.70 in the expected range for a prognostic score built on a small public dataset.

So **NFR-02's 0.85 target is realistic for UCI-style diagnosis but not for 10-year risk prediction.**

## 7. Strengths and weaknesses

| | Method A: UCI + SHAP/LIME | Method B: Framingham + FasterRisk |
|---|---|---|
| ✅ | Meets NFR-02 (RF and NN in full; XGBoost and LR within 0.01 on sensitivity); already integrated with UI, database, history and admin monitoring; covers SHAP and LIME as promised in FYP1 | Fully transparent; matches ML accuracy on the same data; inputs are routinely available; clinically standard 10-year risk bands; 13× more data |
| ⚠️ | Needs invasive or specialist test results (`ca`, `thal`), so not usable for routine screening; only 297 patients; risk-band cut-offs are arbitrary; SHAP and LIME explanations only partly agree | Fails NFR-02 as written; Framingham is an old US cohort and may not be calibrated for Malaysian patients; less flexible (only 6 rules) |

## 8. Options and recommendation

| Option | Description | Impact |
|---|---|---|
| **1. Keep A, add B as an evaluation study** *(recommended)* | Domain Expert module stays on UCI + SHAP/LIME (meets NFR-02, no rework). The Framingham comparison (5 models + card) becomes an XAI evaluation section in the FYP2 report. | Low risk; strengthens the report with an "interpretable vs post-hoc" comparison |
| 2. Switch to B | Domain Expert module uses Framingham (ML + SHAP/LIME and/or the card) | Must revise NFR-02; rework the input form, validation, history, batch upload and monitoring |
| 3. Offer both | Domain expert chooses "Screening (10-year risk)" or "Diagnostic work-up" | Most complete; the most work |

## 9. Questions for supervisor

1. Is Option 1 acceptable, or should the system move to 10-year risk prediction (Option 2 or 3)?
2. If we move to Framingham, may NFR-02 be revised (for example AUC ≥ 0.70, with sensitivity and specificity reported at the 10% and 20% risk cut-offs), justified by the literature in Section 6?
3. Should the FasterRisk comparison count as an "additional feature" in the viva (per the FYP2 briefing), and in which chapter should it go?
4. Is the cardiologist interview (3 Nov 2026) an acceptable basis to finalise the dataset and risk-band decision?
