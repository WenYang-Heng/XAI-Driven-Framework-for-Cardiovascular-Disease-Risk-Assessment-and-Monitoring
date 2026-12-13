# FasterRisk clinician card: 6 vs 8 rules

Run 2026-12-13, locally (no API calls). Same split as the app (`get_evaluation_split`: 80/20, stratified, seed 42; train 2,984 / 67 events of 746 test), same `ScoreCardModel`, same candidate rules, points -5..5. The 6-rule refit is identical to the saved `data/models/fasterrisk.pkl`.

## Cards

| Rule | 6 rules | 8 rules | Test prevalence |
|---|---|---|---|
| Male | +3 | +3 | 45.7% |
| Age 50 or older | +3 | +4 | 49.7% |
| Smokes 10+ cigarettes a day | – | +2 | 38.1% |
| Diagnosed with hypertension | +2 | +3 | 33.0% |
| Total cholesterol ≥ 200 mg/dL | +2 | +2 | 79.6% |
| Diastolic BP ≥ 100 mmHg | +2 | +3 | 7.6% |
| BMI ≥ 25 | – | +2 | 52.4% |
| Glucose ≥ 126 mg/dL | +4 | +5 | 2.1% |
| Intercept / multiplier | -13 / 2.835 | -18 / 3.511 | |
| Score range | 0–16 | 0–24 | |
| Bands (<10%, 10–20%, ≥20%) | low 0–6, moderate 7–9, high 10+ | low 0–10, moderate 11–13, high 14+ | |

## Results

| Metric | 6 rules | 8 rules |
|---|---|---|
| CV AUC, training split (5-fold) | 0.748 ± 0.030 | 0.757 ± 0.016 |
| Test AUC | 0.722 | 0.735 |
| Test AUC difference (paired bootstrap, 2,000) | | +0.014, 95% CI −0.010 to +0.036 |
| Brier | 0.0803 | 0.0798 |
| Expected / observed events | 1.05 | 1.04 |
| Calibration slope | 0.73 | 0.69 |
| Sensitivity / specificity at 20% | 0.239 / 0.922 | 0.299 / 0.906 |
| Flagged high | 9.2% | 11.3% |
| Distinct scores on test | 14 | 20 |
| High band: predicted vs observed | 33.1% vs 23.2% | 33.6% vs 23.8% |

Framingham General CVD (BMI) reference on the same test set: AUC 0.739.

Reclassification (test): 20 patients move from moderate to high, 53 from moderate to low, 5 from high to moderate, 1 from low to moderate.

## Reading

- The 8-rule card scores at least as well as the 6-rule card, with a more stable CV, but the test AUC gain is not significant (CI crosses 0). The case for 8 rules is clinical: it adds the two most common modifiable risk factors (smoking, BMI) with no loss in accuracy.
- Both cards over-predict in the high band (~34% predicted vs ~24% observed) and have calibration slopes below 1. This needs a caveat in the UI and the report.
- The smoking rule is "10+ a day", not "current smoker". On the card, cutting down from 15 to 9 a day looks the same as quitting.
- The app's `SCORE_GROUPS` were set for the 6-rule card. With 8 rules they are not monotonic (5–6: 6.7%, 7–9: 5.9%) and must be re-derived.

Script: run from `server-ml` with the venv (`compare_cards.py`, kept outside the repo; it reuses `get_evaluation_split`, `ScoreCardModel` and `framingham_reference`).
