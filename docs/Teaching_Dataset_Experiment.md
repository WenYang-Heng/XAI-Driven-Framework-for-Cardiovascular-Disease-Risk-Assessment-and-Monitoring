# Teaching Dataset Experiment: a better outcome, not a better algorithm

**Project:** XAI-Driven Cardiovascular Disease Risk Assessment Framework
**Date:** 12 November 2026
**Status:** applied to `server-ml` on 12 November 2026 (uncommitted). The service now trains on the CVD outcome; see Section 6. Frontend wording and the Supabase model metrics still describe the old outcome.
**Script:** `server-ml/scripts/teaching_dataset_experiment.py`
**Data (git-ignored):** `server-ml/data/raw/framingham_teaching.csv`, `server-ml/data/raw/framingham_exam1_outcomes.csv`

---

## 1. Summary

The Kaggle file is exam 1 of the NHLBI Framingham teaching dataset, row for row. Its inputs are fine. Its outcome column is not what the name says: **265 of the 644 `TenYearCHD` positives had no CHD event.** Rebuilding the outcome from the event dates raises accuracy with the same rows, the same inputs and the same logistic regression.

| | Kaggle label (current) | Any CHD within 10 years | **CVD within 10 years** |
|---|---|---|---|
| What counts as a case | CHD follow-up ended within 10 years, for any reason | Angina, MI, coronary insufficiency, fatal CHD | MI, fatal CHD, stroke |
| Rows / cases | 3,751 / 572 (15.2%) | 3,751 / 341 (9.1%) | 3,730 / 334 (9.0%) |
| AUC, repeated 5×5 cross-validation | 0.732 ± 0.019 | 0.744 ± 0.023 | **0.777 ± 0.020** |
| AUC, the service's 80/20 split (95% CI) | 0.700 (0.65–0.75) | 0.733 (0.67–0.79) | 0.744 (0.69–0.80) |
| Published Framingham score, same rows | 0.725 | 0.733 | 0.766 |

The CVD outcome clears Dr. Nor Ashikin's 0.71 minimum on both measures and her 0.75 target on cross-validation.

## 2. What is wrong with the Kaggle label

- The Kaggle file matches the teaching dataset's exam 1 after removing the 194 people who already had CHD: 4,240 rows, every input identical in the same order.
- `TenYearCHD` equals "`TIMECHD` is 3,650 days or less" for all 4,240 rows. `TIMECHD` is the day of the first CHD event **or the day follow-up for CHD stopped**.
- So the 644 positives are 379 people with a recorded CHD event, 249 who died without one, and 16 who left follow-up alive.
- The model has therefore been learning "CHD, or death from anything else, within 10 years". The 15.2% case rate overstates CHD risk; the recorded 10-year CHD rate is 8.9%.

The Kaggle uploader did not document how the label was made. This is what the matched rows show.

## 3. Risk bands hold in the check group

Bands are Dr. Nor Ashikin's: low under 10%, moderate 10–20%, high above 20%. Figures are the share of people in each predicted band who had the outcome (service's 80/20 split).

| Band | Kaggle label: training → check | CVD outcome: training → check |
|---|---|---|
| Low | 5.4% → 6.5% | 3.6% → 4.5% |
| Moderate | 14.4% → 17.4% | 16.3% → 14.7% |
| High | 32.5% → 27.7% | 29.9% → 24.0% |

Every band's observed rate stays inside its own range in both groups. The score card's moderate band went from 14.1% to 20.9% on the Kaggle label.

## 4. What did not help

| Idea | Result |
|---|---|
| Adding HDL cholesterol (exam 3 only, 2,261 people) | AUC 0.743 with HDL, 0.742 without |
| Pooling all three exams (9,708 records, grouped by participant) | AUC 0.760, below exam 1 alone |
| Dropping glucose to keep more rows (4,069) | AUC 0.775, no real change |
| Keeping only people followed for the full 10 years | AUC 0.786, but it excludes people who died early, so it is a sensitivity check only |

## 5. What changes if the system adopts the CVD outcome

- **Fewer people are flagged high.** The case rate falls from 15% to 9%, so about 13% of the check group is above 20% instead of 25%.
- **Sensitivity at the 20% cut-off is 0.36** (specificity 0.89). At 10% it is 0.66 (specificity 0.72). Dr. Nor Ashikin should say which trade-off is acceptable.
- **People with a previous stroke leave the model.** They already have CVD, so a first-event risk does not apply. They are left out of training, so the previous-stroke input stays on the form but no longer changes the score; the result now carries a message saying the estimate does not apply.
- **The claim becomes "10-year CVD risk"**, which is what Dr. Nor Ashikin's thresholds refer to. Requirements, report wording and the score card all need updating.

## 6. Retrained service (12 November 2026)

All five models were retrained with the service's own code and library versions (scikit-learn 1.6.0, XGBoost 2.1.4, FasterRisk 0.1.10). Test figures use the service's 80/20 split; cross-validation is its 5-fold on the training split.

| Model | Test AUC: before → after | 5-fold CV AUC: before → after | Sens / spec at 20% | Sens / spec at 10% |
|---|---|---|---|---|
| FasterRisk score card | 0.687 → **0.722** | 0.721 → **0.748 ± 0.030** | 0.24 / 0.92 | 0.73 / 0.63 |
| Logistic regression | 0.700 → **0.744** | 0.739 → **0.783 ± 0.006** | 0.36 / 0.89 | 0.66 / 0.72 |
| Random forest | 0.683 → **0.749** | 0.733 → **0.772 ± 0.010** | 0.27 / 0.92 | 0.69 / 0.68 |
| XGBoost | 0.667 → **0.759** | 0.722 → **0.761 ± 0.014** | 0.34 / 0.89 | 0.67 / 0.73 |
| Neural network | 0.688 → 0.645 | 0.669 → 0.656 ± 0.063 | 0.43 / 0.80 | 0.70 / 0.48 |

The published Framingham General CVD score reaches 0.739 on the same test split (0.682 before).

**The new score card** (0–16 points):

| Rule | Points |
|---|---|
| Male | +3 |
| Age 50 or older | +3 |
| Diagnosed with hypertension | +2 |
| Total cholesterol 200 mg/dL or higher | +2 |
| Diastolic BP 100 mmHg or higher | +2 |
| Glucose 126 mg/dL or higher | +4 |

Points convert to risk as 6 → 7.8%, 7 → 10.8%, 9 → 19.6%, 10 → 25.8%, so the bands are **low 0–6, moderate 7–9, high 10+**.

| Points | Band | Training patients who had a CVD event | Check-group patients |
|---|---|---|---|
| 0–4 | Low | 1.8% of 984 | 1.7% of 242 |
| 5–6 | Low | 5.4% of 905 | 6.8% of 206 |
| 7–9 | Moderate | 14.6% of 870 | 14.4% of 229 |
| 10+ | High | 32.4% of 225 | 23.2% of 69 |

Every band stays inside its own range in both groups. The high band rests on 69 check-group patients (95% CI 15–34%), so its rate is the least certain.

**Points to raise with Dr. Nor Ashikin**

- The card has no smoking rule. A 7-rule card adds "smokes 10+ cigarettes a day" (+1) and an 8-rule card also adds "BMI 25 or higher"; cross-validated AUC is 0.755 and 0.757, the same as 6 rules within noise. `CARD_SIZE` in `score_card.py` sets this.
- At the 20% cut-off the card flags 9% of the check group and catches 24% of those who went on to have an event. At 10% it catches 73%.
- The neural network got worse and is unstable across folds. It needs retuning or dropping. *Retuned 2026-12-23: test AUC 0.741, cross-validation 0.784 ± 0.007 (see `server-ml/README.md`).*

**What changed in `server-ml`**

- `app/resources/framingham_cvd.csv` (new): the Kaggle rows plus the rebuilt outcome columns.
- `app/services/dataset.py`: reads the new file; target is `ten_year_cvd`.
- `app/services/score_card.py`: bands and score-table rows for the new card.
- `app/services/risk_model.py`: new training-strategy tag (old `.pkl` files are ignored and retrained on first use), CVD wording, and a message that the estimate does not apply after a stroke.
- `app/schemas.py`, `README.md`, `tests/test_api.py`: wording, figures and three test updates. All 22 tests pass.
- Originals and a reversible patch are in `server-ml/data/backups/`.

## 7. Still to do

- Run `python scripts/train_models.py` and `python scripts/save_global_shap.py` in your own environment so the saved models and the Supabase metrics match.
- Frontend text still says "CHD" in about a dozen places, and `ModelEvidence.tsx` still says "3,751 adults".
- `model_version` is still `framingham-chd10-…` because the API and database refer to it.
- Decide whether previous-stroke patients should be blocked in the form rather than warned.

## 8. Limitations

- NHLBI anonymised the teaching dataset and states it is not suitable for publication. It is acceptable for coursework; say so in the report.
- The copy used here came from the `riskCommunicator` R package, which distributes it with NHLBI permission. Register your own request at biolincc.nhlbi.nih.gov/teaching so the report can cite an official source.
- People who died of other causes within 10 years count as "no CVD event". This is the usual simplification for a yes/no outcome and it slightly understates risk in older patients.
- It is still a mid-20th-century US cohort with no Malaysian patients.

## 9. Reproduce

```bash
cd server-ml
python scripts/teaching_dataset_experiment.py \
    --teaching data/raw/framingham_teaching.csv \
    --kaggle app/resources/framingham.csv \
    --export data/raw/framingham_exam1_outcomes.csv
```

Needs pandas, numpy and scikit-learn only. Sections 1–4 were produced with scikit-learn 1.9; expect differences in the third decimal on the pinned 1.6.
