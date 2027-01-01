# Is the Tehran model's risk percentage valid?

Checked on 28 December 2026, and again on 2 January 2027 after the model was trained again in Keras (`server-ml/scripts/check_tehran_model.py`).

**Short answer:** papers support the *method*. Only a comparison with what really happened can support *this model's* percentages. On people from the same study that the model had not seen, they match well. They have not been checked on Malaysian patients.

## 1. Predicted risk against what happened

This check is called calibration. "20%" is right if about 20 in 100 such people have an event within 10 years.

**2,425 people** aged 30 or over with high blood pressure or raised blood sugar and no earlier heart disease or stroke (410 events). Each estimate comes from a network of the same design that had not seen that person's family.

| Estimated risk | People | Average estimate | Had an event (95% interval) |
|---|---:|---:|---:|
| Under 5% | 698 | 2.4% | 2.7% (1.7–4.2) |
| 5–10% | 259 | 7.4% | 7.3% (4.7–11.2) |
| 10–20% | 592 | 15.1% | 14.7% (12.1–17.8) |
| 20–30% | 415 | 24.5% | 26.0% (22.0–30.5) |
| 30% or more | 461 | 40.4% | 38.4% (34.1–42.9) |
| **All** | **2,425** | **17.1%** | **16.9%** |

| Measure | Target | These 2,425 | Saved model, 468 held-out people (87 events) |
|---|---|---|---|
| Average estimate / had an event | equal | 17.1% / 16.9% | 17.5% / 18.6% |
| Calibration intercept | 0 | −0.01 (−0.13 to 0.10) | 0.09 (−0.17 to 0.34) |
| Calibration slope | 1 | 0.94 (0.81 to 1.06) | 1.04 (0.75 to 1.32) |
| Average gap between estimate and smoothed outcome (earlier weights, not measured again) | 0 | 1.2 points | 3.0 points |
| AUC | higher is better | 0.767 (0.744 to 0.788) | 0.785 (0.739 to 0.829) |

- **By group, estimate / had an event:** women 14.3 / 14.0%, men 20.7 / 20.8%, under 50 7.0 / 6.9%, 50–59 19.4 / 19.2%, 60 or over 27.5 / 27.4%, diabetes 31.4 / 30.5%, no diabetes 12.8 / 12.8%.
- **People who left early** (earlier weights, not measured again)**:** 199 people were lost before 10 years and are not in the tables. Counting the time they were followed, the event rate is 16.3% instead of 16.9%, and the saved model's average is 16.6%. In the held-out families alone it is 17.6% estimated and 17.9% happened.

**Weak points to report:**

- In the held-out people, the 20–30% band was too low: 25.2% estimated, 35.7% happened (26.3–46.4; 84 people). The larger check above does not show this.
- Estimates of 30% or more are a little too high (40.4% against 38.4%).
- This is an internal check: other families, but the same study and city.

## 2. Papers that use neural networks for a risk percentage

| Paper | What the network estimates | Result | Read |
|---|---|---|---|
| **Voss et al. 2002**, *Int J Epidemiol* 31:1253–62. [doi](https://doi.org/10.1093/ije/31.6.1253) | 10-year risk of a heart attack or coronary death, 5,159 men in Germany, 325 events | AUC 0.897, logistic regression 0.840 | Abstract |
| **Weng et al. 2017**, *PLoS ONE* 12:e0174944. [doi](https://doi.org/10.1371/journal.pone.0174944) | 10-year risk of a first CVD event, 378,256 UK patients | Best of four methods: AUC 0.764, logistic regression 0.760, US guideline score 0.728. **Calibration not reported** | Full |
| **Steinfeldt et al. 2022** (NeuralCVD), *Lancet Digital Health* 4:e84–e94. [doi](https://doi.org/10.1016/S2589-7500(21)00249-1) | 10-year risk of a major cardiac event, 395,713 people, UK Biobank | "Well calibrated"; C-index 0.01 above QRISK3 | Abstract |
| **Deng et al. 2023**, *BMC Med Res Methodol* 23:22. [doi](https://doi.org/10.1186/s12874-022-01829-w) | 10-year risk of heart attack or stroke with the 7 inputs of the US guideline score; 23,216 people | Good calibration inside the data, similar to or better than the US score. **All models read too high in a new group** | Part |
| **Barbieri et al. 2022**, *Int J Epidemiol* 51:931–44. [doi](https://doi.org/10.1093/ije/dyab258) | 5-year CVD risk, 2.16 million New Zealanders | Good calibration, slightly better than Cox models | Part |
| Orr 1997, *Med Decis Making*. [doi](https://doi.org/10.1177/0272989X9701700208) | Risk of death after heart surgery | Well calibrated, AUC 0.81 in the validation set | Abstract |

Voss is the closest in size and purpose. None of these uses our exact design (five small networks with fixed directions).

## 3. Papers that support each step

| Step in our method | Paper | What it supports | Read |
|---|---|---|---|
| The output can be read as a probability | Richard & Lippmann 1991, *Neural Computation* 3:461–83. [Page](https://www.ll.mit.edu/r-d/publications/neural-network-classifiers-estimate-bayesian-posteriori-probabilities) | Proves that a network trained with squared error or cross-entropy estimates the probability of the outcome. Needs enough data, a suitable size, and training data with the real event rate | Abstract |
| Same, tested | Niculescu-Mizil & Caruana 2005, *ICML*. [doi](https://doi.org/10.1145/1102351.1102430) | Neural networks were among the best calibrated of the methods tested, without correction | Abstract |
| Average of five networks | Lakshminarayanan et al. 2017, *NIPS*. [arXiv 1612.01474](https://arxiv.org/abs/1612.01474) | Several networks together give well-calibrated uncertainty | Abstract |
| How to check a percentage | Van Calster et al. 2019, *BMC Medicine* 17:230. [doi](https://doi.org/10.1186/s12916-019-1466-7) | Intercept target 0, slope target 1, and a curve with at least 200 people with and 200 without the event. We have 410 and 2,015 | Part |
| What to report | Collins et al. 2024, TRIPOD+AI, *BMJ* 385:e078378. [doi](https://doi.org/10.1136/bmj-2023-078378) | Report calibration as well as discrimination, also for machine learning | Part |
| Source of the data | Sardarinia et al. 2016, *PLoS ONE* 11:e0167623. [doi](https://doi.org/10.1371/journal.pone.0167623) | The Tehran study: follow-up over 10 years and the CVD outcome | Part |

Our network meets the training conditions: cross-entropy loss, sigmoid output, and no re-weighting of events. Its weights are also held back slightly to avoid overfitting.

## 4. Papers that limit the claim

| Paper | Limit |
|---|---|
| Li et al. 2020, *BMJ* 371:m3919. [doi](https://doi.org/10.1136/bmj.m3919) (part read) | Models that are equally good for a population can give one person very different risks: 9.5–10.5% with QRISK3 was 2.4–7.2% with a neural network. Counting people who left early as "no event" makes risks too low; we leave them out and checked the effect above |
| Kasim et al. 2023, *Lancet Reg Health West Pac* 35:100742. [doi](https://doi.org/10.1016/j.lanwpc.2023.100742) (part read) | 12,573 Malaysians: Framingham ranks people well (AUC 0.750) but is poorly calibrated. A foreign model must be checked here first |
| Nomali et al. 2025, *J Clin Epidemiol* 182:111736. [doi](https://doi.org/10.1016/j.jclinepi.2025.111736) (abstract) | The WHO model read too low in the same Tehran study (observed / expected 1.20 men, 1.40 women). Its outcome and age range differ from ours |

## Wording for the report

> The model is an average of five small feed-forward networks trained with cross-entropy loss, whose outputs estimate the probability of the outcome (Richard and Lippmann, 1991). Neural networks have been used before to estimate 10-year cardiovascular risk (Voss et al., 2002; Weng et al., 2017; Steinfeldt et al., 2022). Following Van Calster et al. (2019), we checked calibration. In 2,425 people from the Tehran Lipid and Glucose Study without earlier disease, using networks that had not seen their families, the average estimated risk was 17.1% and 16.9% had an event (intercept −0.01, slope 0.94). This is internal validation. The model has not been validated or recalibrated for Malaysians.

Do not write "proven valid" or "accurate for Malaysian patients".
