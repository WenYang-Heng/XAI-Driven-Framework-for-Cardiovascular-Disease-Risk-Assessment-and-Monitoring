# Explaining the neural network

Which explanation (XAI) methods suit the neural network trained on the Tehran study, which papers support them, and how each did when tested on it. The model is described in [CVD_Dataset_Options.md](CVD_Dataset_Options.md): 13 inputs, one hidden layer of 16 neurons, adults 40+ with raised blood sugar. It is an experiment and is not in the app. A newer 9-input Tehran model has the directions built in; see "Built" below.

**Every method here explains the model. None of them shows what causes disease.**

## Answer

1. **Main method: exact SHAP.** SHAP normally estimates its values by sampling because the number of input combinations is too large. With 13 inputs there are only 8,192, so all of them can be calculated. There is no sampling error, and it is faster than the KernelSHAP the app uses.
2. **For the clinician: group related inputs and add a plain sentence.** The clinician result page already uses exact SHAP on 6 groups of inputs.
3. **For "what would change it?": ask the model directly (what-if).** SHAP does not answer this question. The app already has what-if questions in the chat.
4. **Cross-check: Expected Gradients**, a method made for neural networks. It works in a different way and agrees closely with exact SHAP.
5. **LIME: direction only.** Its ranking of the inputs is not reliable enough to show as numbers.

## Test on this network

100 held-out people were explained (their outcomes were not used). Errors are in percentage points of risk.

| Method | Average error | Largest error | Same top 3 inputs as exact SHAP | Same direction* | Time per person |
|---|---|---|---|---|---|
| **Exact SHAP** | **0** | **0** | **100%** | **100%** | 62 ms |
| KernelSHAP (the app now) | 0.008 | 0.06 | 100% | 100% | 306 ms |
| DeepSHAP | 0.15 | 1.8 | 95% | 100% | 0.1 ms |
| Expected Gradients | 0.18 | 2.0 | 95% | 100% | 0.8 ms |
| Integrated Gradients from the average person | 0.54 | 5.5 | 89% | 99.9% | 0.1 ms |
| LIME (the app now) | not comparable | not comparable | 62% | 99.2% | 12 ms |

\* Inputs worth at least 1 percentage point.

- **Do the top 3 inputs matter?** Replacing them with other people's values moved the risk by 11.3 points on average for exact SHAP and 8.5 for LIME. Replacing any 3 inputs moved it by 4.5.
- **On the app's current neural network** (14 inputs, 20 people), exact SHAP from the installed SHAP library took 229 ms against 302 ms for KernelSHAP. KernelSHAP was at most 0.04 points off, so the app's present values are sound.
- **What the model relies on most** (50 people)**:** blood sugar (glucose and diabetes together, 7.9 points), age (5.0), blood pressure (4.2), cholesterol (3.5), sex (2.5).
- **Inputs act mostly on their own.** The strongest pair, glucose and diabetes, adds 0.7 points on average, so one bar per input or group is a fair picture.

### Limits the test found

- **SHAP's sign is not advice.** It compares the patient with an average person. Raising systolic blood pressure by 21 mmHg raised the risk for all 100 people, including the 56 whose blood pressure had a *negative* SHAP value.
- **Heart rate goes the wrong way.** A higher resting heart rate lowered the estimate for 91 of 100 people. Its effect is small (0.8 points). The cause and the fixes are below. BMI and diastolic pressure also had no consistent direction.
- **Explanations change when the model is retrained** (20 times each, 50 people). With another random start, 91% of the top 3 stayed the same and 4% of people crossed the 20% line. With other families, 78% and 7%. Grouping related inputs raised these to 93% and 84%, partly because there are fewer items to rank.

Run: `scripts/xai_comparison.py`, about 2 minutes. `tests/test_xai_comparison.py` checks the exact values against the SHAP library.

## Fixing the heart rate direction

**Cause: the data shows no link between heart rate and events in this group, so the network learned noise.** Per 12 bpm, after allowing for the other inputs, the odds ratio is 0.93 (95% interval 0.77–1.07; 1,076 training people). Blood pressure medicine does not explain it: people not taking any show the same (0.85, 0.67–1.06). Larger studies point the other way: 8% more cardiovascular deaths per 10 bpm across 46 studies ([Zhang et al., *CMAJ* 2016](https://doi.org/10.1503/cmaj.150535)). In the Tehran study, a pulse of 90 or more went with more sudden cardiac deaths ([Toreyhi et al., *Scientific Reports* 2021](https://doi.org/10.1038/s41598-021-95210-4)).

| Heart rate | Training families, 20 repeats: AUC, sensitivity / specificity | 100 other family splits | Both targets met in those 100 | Risk falls when heart rate rises |
|---|---|---|---|---|
| As it is | 0.737, 72.2% / 64.0% | 0.746, 74.6% / 63.4% | 64 | 91 of 100 people |
| **Can only raise the risk** | 0.735, 70.5% / 64.4% | 0.746, 74.3% / 63.7% | 62 | **0** |
| Removed | 0.740, 69.6% / 65.6% | 0.748, 72.6% / 65.1% | 60 | not used |

- **Preferred: heart rate can only raise the risk** (a monotonic constraint). Both targets still hold on average in both checks. Its effect shrinks to 0.1 points, so it can no longer mislead.
- **Removing it** is simpler and leaves accuracy unchanged, and the published Framingham score does not use heart rate. Sensitivity falls to the limit on the training families.
- **Cost of either fix:** the rule set in advance (both targets in all 5 repeats) is no longer met: 1 of 5 when constrained, 2 of 5 when removed, against 5 of 5 before. The held-out families were not used to compare the fixes.
- **Heart rate removed, scored later on unseen people** (20% line, 12 inputs left): held-out families AUC 0.763, 80.4% / 61.8%, both targets met (their third use); 182 later joiners AUC 0.675, 64.3% / 63.0%, sensitivity missed (28 events, 7 years). With heart rate: 0.761, 83.9% / 62.3% and 0.668, 64.3% / 62.3%. Some directions are still not guaranteed: a higher glucose lowered the estimate for 6% of the held-out people, and a higher BMI for 28%.
- **Support:** [Abbas et al., arXiv 2610.00858](https://arxiv.org/abs/2610.00858) (October 2026, not peer reviewed) found an XGBoost model that treated worse cancer as lower risk. SHAP and accuracy checks missed it; raising each input and watching the risk found it. Constraints fixed it at no cost (AUC 0.718 to 0.723). They advise this direction check before any clinical use.
- **The app's current models have the same problem:** raising heart rate lowers the estimate for everyone, by 0.45 points (logistic regression) and 0.35 points (neural network). Leaving heart rate out costs no accuracy on their training people (AUC 0.784 to 0.785, and 0.787 both ways). They have not been changed.

These were separate checks and are not part of the script.

### Built: every input can only act in its known direction

`scripts/tlgs_risk_model.py` leaves heart rate out and fixes the direction of the other nine inputs before training. The weights cannot take the wrong sign, so this holds for every patient and not only for those tested. Raising age, cholesterol, blood pressure or glucose raised the estimate for all 1,114 held-out people, and raising HDL lowered it for all of them. Results are in [CVD_Dataset_Options.md](CVD_Dataset_Options.md).

### Who else found a wrong direction, and what they did

No paper was found with this exact heart rate problem in a cardiovascular risk model.

| Paper | What went wrong | Fix | Accuracy | Read |
|---|---|---|---|---|
| Caruana et al., *KDD* 2015. [doi](https://doi.org/10.1145/2783258.2788613) | Asthma lowered the risk of dying from pneumonia, because those patients went straight to intensive care | A model whose rules can be seen, then removed or edited. They also list removing the input or changing the training data | Not compared for this fix | Part |
| Wang et al., GAM Changer, *KDD* 2022. [arXiv 2206.15465](https://arxiv.org/abs/2206.15465) | Pneumonia risk suddenly dropped after age 100; sepsis risk dropped at very low blood pressure | Doctors edited the curves: flattened them or made them only rise | Fell by 0.0004 (pneumonia) | Part |
| Chen, Ye, *ICML* 2023. [arXiv 2305.00799](https://arxiv.org/abs/2305.00799) | High blood pressure and diabetes looked good for survival (299 heart failure patients) | Direction built into the network | AUC 0.898 to 0.906 | Summary |
| Abbas et al., 2026, **not peer reviewed**. [arXiv 2610.00858](https://arxiv.org/abs/2610.00858) | Worse cancer looked like lower risk; SHAP and accuracy checks missed it | Direction constraints | AUC 0.718 to 0.723 | Part |
| Wang et al., *KDD* 2018. [arXiv 1711.03190](https://arxiv.org/abs/1711.03190) | Models rely on inputs that experts do not recognise | A training penalty that favours known risk factors | AUC 0.753, against 0.760 for LASSO | Summary |

**Is it safe to leave heart rate out?** Yes for prediction, on this evidence. It is linked to risk, but adds almost nothing once blood pressure and cholesterol are known:

- [Cooney et al., *European Heart Journal* 2010](https://doi.org/10.1093/eurheartj/ehq164): 30,858 Finnish adults. AUC 0.838 to 0.840 in men and 0.865 to 0.870 in women, neither significant.
- [Leistner et al., *European Journal of Preventive Cardiology* 2012](https://doi.org/10.1177/1741826710394304): 5,320 patients. AUC change 0.001 (p = 0.979).
- [Ho et al., *Journal of the American Heart Association* 2014](https://doi.org/10.1161/JAHA.113.000668): in Framingham, 11 bpm more went with 15% more cardiovascular disease. This shows a link, not better prediction.

Only the abstracts of these three were read. "Summary" in the table means the details came from an automatic summary of the page, so check them in the paper before citing.

## Papers

| Use it to support | Paper | What it says | Read |
|---|---|---|---|
| SHAP, marginal version | Chen, Covert, Lundberg, Lee. *Nature Machine Intelligence* 2023;5:590–601. [doi](https://doi.org/10.1038/s42256-023-00657-x) | Marginal SHAP describes how the model itself works. Exact cost grows exponentially with the number of inputs. | Part |
| Why exact beats sampling | Musco, Witter. *ICLR* 2025. [arXiv 2410.01917](https://arxiv.org/abs/2410.01917) | Exact values need 2ⁿ evaluations, so sampling is used; KernelSHAP is improved on. Tested on tree models. | Part |
| Same | Fumagalli, Witter, Musco. *ICLR* 2026. [arXiv 2601.18608](https://arxiv.org/abs/2601.18608) | Newest KernelSHAP improvement. Uses exhaustive calculation as the true answer for its smaller non-tree tests. | Part |
| Pairs of inputs | Muschalik et al., shapiq. *NeurIPS* 2024. [paper](https://proceedings.neurips.cc/paper_files/paper/2024/hash/eb3a9313405e2d4175a5a3cfcd49999b-Abstract.html) | Extends SHAP to inputs acting together. | Abstract |
| **Expected Gradients** | Erion et al. *Nature Machine Intelligence* 2021;3:620–631. [doi](https://doi.org/10.1038/s42256-021-00343-w) | Removes the need to pick one starting point. **Tested on a neural network predicting 10-year survival from health survey data.** | Part |
| **SHAP plus a plain explanation** | Hur et al. *npj Digital Medicine* 2025;8:578. [doi](https://doi.org/10.1038/s41746-025-01958-8) | 63 physicians. Weight given to the AI's advice: 0.50 with the result only, 0.61 with SHAP, **0.73 with SHAP and a clinical explanation**. Trust, satisfaction and usability rose too. The model was XGBoost for blood orders before surgery. | Part |
| Feature effects for clinicians | Brown et al. *medRxiv* 2026, **not peer reviewed**. [doi](https://doi.org/10.64898/2026.06.30.26356761) | 39 nurses and physicians. SHAP-style explanations did best; nearly half wanted more than one type. | Abstract |
| What-if explanations | Lee, Chew. *ACM CSCW* 2023. [arXiv 2308.04375](https://arxiv.org/abs/2308.04375) | 7 therapists and 10 laypeople. What-if explanations cut reliance on wrong AI answers by 21%. | Abstract |
| **SHAP is not enough alone** | Bilodeau et al. *PNAS* 2024;121(2). [doi](https://doi.org/10.1073/pnas.2304406120) | SHAP and Integrated Gradients can fail to show what happens when an input changes. Asking the model repeatedly works better. | Part |
| SHAP and LIME limits | Salih et al. *Advanced Intelligent Systems* 2025;7(1). [doi](https://doi.org/10.1002/aisy.202400304) | Both depend on the model and on related inputs. Shown on heart attack data. | Preprint, full |
| Methods disagree | Krishna et al. *TMLR* 2024. [arXiv 2202.01602](https://arxiv.org/abs/2202.01602) | Explanation methods often disagree, and practitioners lack a sound way to choose. | Abstract |
| Retraining changes results | Miller, Blume. arXiv 2026, **not peer reviewed**. [arXiv 2603.00192](https://arxiv.org/abs/2603.00192) | Random starts alone can change a person's risk from a neural network about as much as new training data. | Part |
| **Closest study** | Ghafari et al. *Scientific Reports* 2026;16:27209. [doi](https://doi.org/10.1038/s41598-026-57311-w) | 9,769 Iranian adults, 5-year cardiovascular events, SHAP, fasting blood sugar among the risk factors. **The neural network did only modestly; XGBoost was best (AUC 0.84).** | Abstract |
| Future work | De Palma, Dolcetti, Urban. *ECOOP* 2026. [arXiv 2512.00164](https://arxiv.org/abs/2512.00164) | Explanations with a mathematical proof. Practical for small networks; not tried here. | Part |

"Part" means the abstract and some of the text were read. Read a paper in full before citing it for more than is written here.

**Gap this project could claim, carefully:** none of the studies found compares explanation methods with exact SHAP values for a neural network predicting 10-year cardiovascular risk. The search was not a systematic review, so write "to our knowledge".
