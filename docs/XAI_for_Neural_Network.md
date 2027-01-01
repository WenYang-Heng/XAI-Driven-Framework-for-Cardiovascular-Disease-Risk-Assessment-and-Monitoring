# Explaining the neural network

Which explanation (XAI) methods suit the neural network trained on the Tehran study, which papers support them, and how each did when tested on it.

- **The model in the app** (since 28 December 2026) is covered first, in "The Tehran model in the app".
- **Everything after that** is about an earlier experiment: 13 inputs, one hidden layer of 16 neurons, adults 40+ with raised blood sugar. It is described in [CVD_Dataset_Options.md](CVD_Dataset_Options.md) and is not in the app.

**Every method here explains the model. None of them shows what causes disease.**

## The Tehran model in the app

Checked on 28 December 2026. **The model was trained again in Keras on 2 January 2027: same design, new weights.** What was measured again is marked "2 January" (`server-ml/scripts/check_tehran_model.py`). The rest was measured on the earlier weights and not repeated, so quote it with that date.

**It is a neural network:** the average of five small networks. Each has 10 inputs, one hidden layer of 4 neurons and a direct path from the inputs to the output. Every input can only act in its known direction: HDL lowers the estimate and the rest raise it. Two facts decide which XAI methods suit it: the directions are fixed, and there are five networks to compare.

### Do SHAP and LIME work on it?

120 held-out people were explained (2 January).

| Method | Result | Use it for |
|---|---|---|
| **SHAP** | Same as exact SHAP: no measurable error, same top 3 for everyone. Adds up to the estimate within 0.005 points, the rounding of the estimate | Main explanation |
| **LIME** | Same direction as exact SHAP in 99.8% of cases, but only 35% of the top 3 inputs in common, and the same three for 2% of people | Direction only, never ranking |

**Correction (2 January):** this table used to say "the same top 3 inputs for only 36% of people". The 36% was the share of the top 3 in common. With the earlier weights, too, only 2% of people had the same three.

**Average size of each input, in points of risk** (2 January)**:** age 5.2, earlier disease 3.9, sex 3.5, diabetes 3.3, blood pressure medicine 2.9, glucose 2.4, total cholesterol 2.4, systolic pressure 2.2, smoking 1.8, HDL 1.2.

**Fixed on 28 December 2026: the LIME column on the result page was misleading.** It said "differs" at least once for 49 of 151 held-out people (52 of 583 rows), but input by input, against the same reference group, none of the 52 was a real conflict. The points compared the patient with people of the same age and sex, while LIME used the whole study, and LIME weights were added up inside a group. One sentence now replaces the column. It compares SHAP and LIME input by input against the same people.

### What makes an explanation meaningful

The closest study asked 15 heart clinicians to compare three methods for one patient ([Haas et al. 2026](https://doi.org/10.3389/frai.2026.1830201), peer reviewed; heart failure, not 10-year risk):

- **SHAP bars came first** (average rank 1.26), what-if second (2.20) and rule-style reasons last (2.53, "too superficial").
- They asked for normal ranges and cut-offs, factors they can influence, and a short overview with detail on request.
- What-if needs limits: some suggestions were impossible or could be read as treatment advice.

[Ter-Minassian et al. 2023](https://arxiv.org/abs/2306.14698) add that SHAP's reference group should match the clinical question. So a method is judged here on four things: is it true to the model, does it point the right way, does it answer a question clinicians ask, and is it short?

**The result page fails the second one.** Its points start from people of the same age and sex. Many of them also have high readings, so a raised reading can be shown as *lowering* the risk. Among 200 held-out people this happened to 83 with limits of 140 mmHg, 5.2 and 5.6 mmol/L (glucose 55, total cholesterol 31, systolic pressure 9). With 7.0 for glucose it was 36. The bars are correct for the question "why is this different from a typical person?", but a clinician can read them as "this cholesterol is fine".

### Best method found: SHAP measured from the patient's own targets

**Question it answers:** how much of this estimate comes from readings above their target?

The reference is the same patient with smoking stopped and with systolic pressure, total cholesterol and glucose brought down to their limits. Readings already within the limits stay as they are. Age, sex, HDL, medicine, diabetes and earlier disease do not change. SHAP then shares out the difference.

A made-up man of 58 (smoker, 148 mmHg, total cholesterol 6.0, HDL 1.1, glucose 5.8 mmol/L), with limits of 140 mmHg, 5.2 and 5.6 mmol/L (2 January; 34.5% with the earlier weights):

| | Points |
|---|---|
| Estimate with all four at their limits | 15.9% |
| Smoking | +10.0 |
| Total cholesterol 6.0 (limit 5.2) | +3.4 |
| Systolic pressure 148 (limit 140) | +2.3 |
| Glucose 5.8 (limit 5.6) | +0.3 |
| **This patient's estimate** | **31.8%** |

| Check on 465 held-out people without earlier disease, aged 30 to 79 | Result |
|---|---|
| Points the right way | Always. No reading above its limit can lower the estimate, because every direction in the model is fixed. The smallest effect found was 0 |
| Adds up to the estimate | Exactly |
| Short | At 20% or more (175 people), 1 or 2 readings matter for 125 of them (a point or more) |
| Useful | Their estimate is 33.8% on average, and 15.3 points of it come from the four readings. At the limits, 109 of the 175 fall below 20% |
| Steady | The top reading is the same in all five networks for 81%. Other sensible limits keep it for 92% to 95% |
| Fast | 0.1 ms |

**Why it suits this model in particular.** [Chen 2023](https://arxiv.org/abs/2309.13246) proves that SHAP from one fixed reference keeps the direction of an input the model can only use one way. That does not hold for a model without fixed directions. [Albini et al. 2022](https://arxiv.org/abs/2110.14270) also argue for choosing the reference to match the action a person could take.

**Limits:**

- It describes the model, not the effect of treatment. Use "linked to", not "caused by" or "would fall to".
- The limits must be confirmed by a clinician. 140 mmHg is in the Malaysian Hypertension CPG 2018 and 5.2 mmol/L is already used in the app. 5.6 mmol/L is the study's line for raised blood sugar. Lower targets for diabetes are not included.
- HDL is left out, because raising it is not a treatment goal in this app.

### Newer methods tried on it

100 held-out people without earlier disease, 37 of them at 20% or more, unless stated.

| Method | What it adds | Result on this model | Verdict |
|---|---|---|---|
| Guaranteed reasons (abductive explanation) | The few readings that keep the estimate at 20% or more, whatever the others are within the study's usual range | 3 to 5 of 10 inputs were enough for 35 of the 37. 4,000 random tries per person never broke one. 0.5 ms | **Report only.** Correct and new for this kind of model, but clinicians ranked this style last. Below 20% it needs 6 to 9 inputs |
| **What-if with a margin** (robust counterfactual) | The change that brings the estimate below 20% in all five networks | 177 people at 20% or more: one realistic target was enough for 86, and for 68 in all five networks. A change found exactly at the line held in all five for only 1 of 69 | **Add second**, on request and shown as a range |
| **Spread of the five networks** | How sure the model is of this estimate | 2 January, 465 people: average range 1.8 points, largest 15.8; for 3% the networks fall on both sides of 20%. Earlier weights, 100 people: 2.8, 12.3 and 5%. The top input is the same in all five for 78% | **Add third**, as one line. The page shows no range for this model now |
| Larger reference group | Steadier SHAP values | 1,500 people instead of 100 moves a value by 1.2 points at most; top 3 the same for 96% | Optional |
| Risk age ("your risk is that of an 80-year-old") | One easy number | No answer for all 175 people at 20% or more: the matching age is above 79, where the study has little data | Rejected |
| Ten curves in place of the network | The whole model on one page | Wrong by 5.5 points on average and 31 at most | Rejected |
| Pairs of inputs | Inputs that act together | The strongest pair adds 2.2 points on average, 5.5 at most | Not needed |
| Explanations written by AI | Easier reading | Not tried. Papers report many unfaithful texts without checks | Not advised |

**Example, a made-up man of 58:** smoker, 148 mmHg systolic, total cholesterol 6.0, HDL 1.1 and glucose 5.8 mmol/L. With the earlier weights the estimate is 34.5%, and 33.2% to 36.2% across the five networks. Since 2 January: 31.8%, and 30.7% to 33.6%.

- **Guaranteed reasons:** sex, age, smoking, total cholesterol and systolic pressure alone keep it at 23.3% or more.
- **What-if:** the model gives 28.5% with 130 mmHg, 23.1% as a non-smoker and 18.6% with both (17.6% to 19.8% across the five). Since 2 January: 26.2%, 22.0% and 17.2%.

Rules if these are built:

- Write "the model's estimate would be", never "treatment would lower the risk to".
- Never suggest stopping blood pressure medicine, although the model gives a lower estimate without it.
- The range used for guaranteed reasons is the study's 1st to 99th percentile. Say so, because the guarantee does not hold outside it.
- The spread of the five networks shows training differences only. It is not a confidence interval.

### Papers for these methods

| Use it to support | Paper | What it says | Read |
|---|---|---|---|
| **What clinicians find meaningful** | Haas, Högemann, Thomas. *Frontiers in Artificial Intelligence* 2026;9. [doi](https://doi.org/10.3389/frai.2026.1830201) | 15 heart clinicians: SHAP first, what-if second, rules last. They wanted normal ranges and factors they can influence | Part |
| **SHAP from targets: right direction** | Chen. 2023, **preprint**. [arXiv 2309.13246](https://arxiv.org/abs/2309.13246) | For models with fixed directions, SHAP from one fixed reference keeps those directions. Integrated Gradients does not for each person | Part |
| **SHAP from targets: choice of reference** | Albini, Long, Dervovic, Magazzeni, CF-SHAP. *FAccT* 2022. [arXiv 2110.14270](https://arxiv.org/abs/2110.14270) | The reference needs care when people will act on the result; uses what-if examples as the reference | Abstract |
| Same, in clinical work | Ter-Minassian et al. 2023, **preprint**. [arXiv 2306.14698](https://arxiv.org/abs/2306.14698) | The reference group should be tailored to the clinical question | Full |
| Words beside the chart | Rago et al. 2025, listed for *PAIS* 2025. [arXiv 2408.17401](https://arxiv.org/abs/2408.17401) | Format mattered more than method: people understood text better than a SHAP chart | Abstract |
| **Guaranteed reasons, method** | Marques-Silva et al. *ICML* 2021. [arXiv 2106.00154](https://arxiv.org/abs/2106.00154) | When directions are fixed, a guaranteed reason needs only about 2 model calls per input | Part |
| Same, for neural networks | El Harzli, Cuenca Grau, Horrocks. *IJCAI* 2023. [arXiv 2205.09901](https://arxiv.org/abs/2205.09901) | The smallest such reasons can be found quickly for monotonic networks with smooth activations | Abstract |
| **Same, for Framingham** | Bezerra et al. 2026, **preprint**. [arXiv 2602.22149](https://arxiv.org/abs/2602.22149) | Guaranteed reasons for the published Framingham score on 22,000 made-up cases. Nearly 77% needed five or more inputs. No neural network, real patients or clinicians | Part |
| Same, heart disease data | Sonna, Grastien. February 2026. [arXiv 2602.13985](https://arxiv.org/abs/2602.13985) | Uses guaranteed reasons to check whether models rely on what clinicians call critical. Includes a one-layer network | Summary |
| Newest work on guarantees | Refaeli et al. November 2026, listed as accepted at *NeurIPS* 2026. [arXiv 2611.11224](https://arxiv.org/abs/2611.11224) | Proven explanations for neural additive models | Part |
| **What-if that holds across models** | Turbal, Voitsitska, Semenova, ElliCE. *NeurIPS* 2025. [arXiv 2602.07674](https://arxiv.org/abs/2602.07674) | What-if changes that stay valid across many nearly equal models | Part |
| What-if shown as a range | Röber et al. 2026, **preprint**. [arXiv 2604.09573](https://arxiv.org/abs/2604.09573) | 236 online participants pricing houses. Ranges cut errors; single values and SHAP-style lists did not. Not medical | Part |
| **Spread of the networks** | Mikriukov, Montavon, Höhne. 2026, **preprint**. [arXiv 2603.29915](https://arxiv.org/abs/2603.29915) | Where a model is unsure, its explanation is less stable too | Part |
| Why exact SHAP | Hwang et al. *NeurIPS* 2026 (datasets track). [arXiv 2601.12654](https://arxiv.org/abs/2601.12654) | Repeating sampled SHAP can change even the top input. Exact SHAP has no sampling | Abstract |
| Keep SHAP as the main view | Brown et al. 2026, **preprint** (also listed below). [medRxiv](https://www.medrxiv.org/content/10.64898/2026.06.30.26356761v1.full) | 39 clinicians: feature effects had the most influence (0.59, against 0.21 for what-if and 0.23 for rules). 46% wanted several types | Part |
| Closest heart risk tool | Atique et al., pCARE-CV. *AI* 2026;7(12):530. [doi](https://doi.org/10.3390/ai7120530) | SHAP plus what-if for heart risk. CatBoost, mostly synthetic patients, no clinicians | Summary |
| No AI-written text without checks | He, Martens. 2026, **preprint**. [arXiv 2603.20003](https://arxiv.org/abs/2603.20003) | About 31 of 100 AI-written explanations were unfaithful before checking | Part |

**Possible contribution:** to our knowledge, no paper explains a cardiovascular neural network by SHAP measured from the patient's own treatment limits, with a guaranteed direction. None was found for guaranteed reasons on such a network either; the closest uses the Framingham score itself. This was not a systematic search.

These were one-off checks and are not part of a script in the project.

# Earlier experiment: the 13-input network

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
