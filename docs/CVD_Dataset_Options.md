# CVD dataset options for a 20% cut-off

**Date:** 25 December 2026, last updated 27 December 2026
**Question:** is there a dataset on which a model reaches sensitivity 0.70 and specificity 0.60 while keeping the 20% cut-off?
**Answer: yes, for adults aged 30 and over who have high blood pressure, raised blood sugar or earlier heart disease** (45% of adults 30+ in the Tehran study): **80.3% and 60.9%, AUC 0.774**, 10-year risk of a heart attack, stroke or other heart event, fasting glucose as an input, and predicted risk that matches what happened. **It is not met for all adults of every age**, and not reliably for people with no earlier heart disease taken alone. See the next section.
**Also yes for everyone aged 45 and over with no earlier heart disease, in NHEFS (US), if blood glucose is not required:** 75.4% and 61.6%, AUC 0.748, and more accurate than the Framingham calculator on the same people. It has a urine sugar test, not blood sugar.
**Also yes for everyone aged 50 and over in Tehran**, whatever their blood sugar: 72.5% and 62.7%, AUC 0.738.
**Earlier answers:** two narrower groups. **Adults aged 62 and over in NHANES III** (US, open data, blood glucose): 72.7% and 64.7%, AUC 0.754, on 871 held-out people, but for the 10-year risk of **dying** from heart disease or stroke (see the NHANES III section). On 6,361 later people (NHANES 1999–2008) the same model scores 72.2% and 67.7%, but only because it overestimates risk; corrected, it misses. And overall for adults aged 40 and over with raised blood sugar, in the Tehran study: **75.0% and 62.3%, AUC 0.737, on all 445 people the model never trained on**, though one of the two groups in that total misses on its own (see "Overall result at 20%"). The margin is small. **With measured blood sugar and 10-year risk, the Tehran study is the closest, for people aged 40 and over with raised blood sugar:** 83.9% and 62.3% on held-out people (AUC 0.761), about 75% and 63% on average over 100 other splits. **It then missed on 182 people who joined the study later: 64.3% and 62.3%** (28 events, 7 years of follow-up). At the app's **10%** line, a Tehran model meets both targets for all adults aged 30 and over in two unseen groups, see "Improved Tehran model". None of the datasets tried passes for the general population with blood sugar at 10 years. Without blood sugar, NHEFS passes for everyone aged 45 and over: 73.2% and 66.3% on held-out people for 10-year risk of any CVD at ages 45 and over, with ten extra yes/no questions. Adding its **urine** glucose test gives 75.2% and 65.5%. Not for the app's present outcome, which is narrower, and without **blood** sugar, which NHEFS does not have. **With blood sugar**, the app's own Framingham data reaches 73.2% and 63.0%, but for **18-year** risk that includes angina.
**Also yes on the app's own Framingham data, at the third exam only (ages 44–81):** 72.2% and 67.0% with 8 inputs, 2.7 points from MySihatPal on average, by adjusting the published Framingham formula. The published formula alone does as well, and it misses at the first two exams. See the next section.
**Status:** NHEFS, NHANES III, longer Framingham follow-up, Tehran, ARIC and SABRE tested. Tehran is the best open match (10 years, measured glucose). At 20% it passes for ages 30+ with a risk factor, and for everyone aged 50+, once people with earlier heart disease are included; without them it is on the limit for people with raised blood sugar and misses for everyone. At the app's 10% line it meets both targets for everyone, on held-out people and later joiners too. The owner wants 10-year risk with blood sugar. The best match is the full Framingham data, which the supervisor must request. The best one the owner can request alone is **ELSA**: 10 years of follow-up, blood sugar, and 25.7% of people with an event. CHARLS and Rancho Bernardo come after it. The CHARLS test is written and waits for the files. On 28 December 2026 the 10-input Tehran network became the clinician side's main model; the Framingham models stay in the technical comparison and the patient score card is unchanged.

## The app's own Framingham data, on the same scale as MySihatPal (27 December 2026)

**Request:** reach 70% / 60% at the 20% line on Framingham, changing the number of inputs, with percentages within 5 points of a calculator on the market.
**Answer: met at the third exam, by adjusting the published formula; not met at the first two exams.** A model that learns everything from the data stayed on the limit (second part below).

### The published formula, adjusted to this data and with glucose added

- **Model:** starts from the 2008 Framingham formula (BMI version, no HDL) and learns only how far to move from it. The overall level of risk stays the paper's.
- **Eight inputs, down from 14, all already in the app:** sex, age, systolic pressure, blood pressure medicine, smoking, diabetes, BMI, glucose.
- **People and outcome:** as in the second part below.

| 20% line | AUC | Sensitivity | Specificity | Average gap to MySihatPal | Meets both |
|---|---|---|---|---|---|
| **Everyone at the third exam (2,026), average of 50 repeats** | 0.750 | **72.2%** (68–77) | **67.0%** (65–69) | **2.7 points** | **50 of 50** |
| **The 412 held-out people, used before** | 0.773 | **73.1%** (63–84), 49/67 | **69.6%** (64–74) | **2.8 points** | **yes** |
| Published formula alone, everyone / held-out | 0.749 / 0.770 | 72.5% / 70.1% | 66.8% / 68.7% | 2.6 / 2.8 points | yes / yes |
| MySihatPal, everyone / held-out | 0.745 / 0.768 | 72.8% / 79.1% | 65.4% / 67.0% | | yes / yes |

- **The gap** is an average over people aged up to 74, both stopped at 30%. 82% of people are within 5 points; 5% differ by more than 8.4, the most by 16. Without the stop, against the cholesterol version of the published formula, it averages 4.4 points.
- **Its percentages match what happened** (ages up to 81, angina and other coronary disease counted): 7.6% predicted and 8.3% seen, 12.5% and 10.1%, 22.3% and 23.7%, 29.5% and 30.8%. Above 35% it is too high (46.6% and 41.8%).
- **Smoking is largely fixed:** the made-up man of 58 goes from 17.7% to 25.9% (MySihatPal 15.6% to 29.4%).

**To state with it:**

- **The published formula does the work.** Alone it passes just as well, so the project's data adds glucose as an input, not accuracy.
- **Not a fully independent check.** The 2008 formula was made from the Framingham study and may have been fitted on some of these same people. The held-out people had been used before, and this model was designed after the first one missed on them. On other studies the published formula misses at 20% (see "The published Framingham score at its own 20% line").
- **It misses at the first two exams, where people were younger:** 41.9% / 85.9% at exam 1 and 56.1% / 77.1% at exam 2. Exam 1 is the app's training data. Even at ages 55+ they give 63.9% / 60.0% and 69.0% / 55.6%.
- **It misses for women (47% / 81%) and under 55 (27% / 91%)** taken alone. MySihatPal does too (48% / 78%, 44% / 86%).
- **The percentage and the accuracy count different events.** On the wider outcome that includes angina it is 64.9% / 67.2%, a miss.
- **One of the checks set beforehand failed:** average risk was to be within 1.5 points of the 22.7% that NHEFS suggests for all heart and vessel disease. It is 19.6%, so it may be low for that wider meaning. It is 1.0 point from the 18.6% recorded here.
- **How it was chosen:** inputs by fit on training people only, the fewest within 0.001 of the best log loss. Versions with 9 and 12 inputs pass too, and so does repeating the choice inside every fold (72.0% / 66.2%, 50 of 50).
- Not in the app; its models are unchanged. Run, from `server-ml` (about 1 minute): `.venv/bin/python scripts/framingham_updated_formula.py --teaching data/raw/framingham_teaching.csv`. Tests: `tests/test_framingham_updated_formula.py`. The groups, bands, made-up man and repeated choice were separate checks.

### First attempt: networks that learn everything from the data

**Answer: on the limit.** With 9 inputs a model averages **70.2% / 66.8%** (AUC 0.748) over all 2,026 people, each scored by a model that never saw them, and differs from MySihatPal by **3.1 points** on average. But it **missed on the held-out people: 64.2% / 73.0%**, so it is not a confirmed pass.

- **What changed from earlier tests:** the percentage now covers angina and other coronary disease as well as heart attack, coronary death and stroke, and people who die of something else count as follow-up ending. That is closer to what MySihatPal's percentage means. Sensitivity and specificity still count the app's outcome.
- **People:** third exam, ages 44–81, no earlier heart disease or stroke. It is the only exam with HDL, which MySihatPal needs. 287 had a heart attack, coronary death or stroke within 10 years.
- **Model:** average of five small neural networks, trained on exams 1 to 3.
- **Nine inputs, down from 14, all already in the app:** sex, age, smoking, blood pressure medicine, diabetes, total cholesterol, systolic pressure, BMI, glucose.

| 20% line | AUC | Sensitivity | Specificity | Average gap to MySihatPal | Meets both |
|---|---|---|---|---|---|
| **Everyone (2,026), average of 50 repeats** | 0.748 | **70.2%** (65–76) | **66.8%** (65–69) | **3.1 points** | 39 of 50 |
| MySihatPal, same people | 0.745 | 72.8% | 65.4% | | yes |
| Published 2008 formula, same people | 0.750 | 74.9% | 63.7% | 1.6 points | yes |
| **Held-out people (412, 67 events), scored once** | 0.763 | **64.2%** (52–76), 43/67 | 73.0% (68–77) | 3.2 points | **no**, 4 events short |
| MySihatPal, held-out people | 0.768 | 79.1% | 67.0% | | yes |

**The gap to MySihatPal** (1,929 people aged up to 74, both stopped at 30% as the website does):

- The 3.1 points are an **average**. 78% of people are within 5 points; 5% differ by more than 8.6, and the most by 14.
- Both put 88% of people on the same side of the 20% line.
- Without the 30% stop, against the published formula, the average gap is 5.2 points.
- The project's copy of the calculator was checked again on the live page: same percentage for 20,000 made-up people. No form was sent and no patient data was used there.

**To state with it:**

- **The percentage and the accuracy count different events.** On the wider outcome that the percentage describes, the average is 63.6% / 67.0%, a miss. MySihatPal misses there too (66.5% / 65.7%).
- **It is not better than MySihatPal,** which passes on both groups of people. What the model adds is glucose, BMI and an explanation. The 2008 score was itself made from Framingham data, which may include some of these people and favour it.
- **It reacts too little to smoking.** For a made-up man of 58, smoking lifts the model from 16.5% to 20.3%, and MySihatPal from 15.6% to 29.4%.
- **It finds fewer events in women** (49%, against 78% in men) and under 55 (25%).
- **How it was chosen:** 40 setups with four model types, then 32 with more exams and averaged networks, on training people only. The rule was set before the first model was tested: both targets in 9 of 10 repeats, average risk within 1.5 points of what happened, average gap under 5 points, glucose included, then the best fit. The "everyone" row includes the people it was chosen on.
- **A correction was tried after the held-out miss and dropped.** MySihatPal also counts heart failure, mini-strokes and leg artery disease, which this file lacks. In NHEFS (ages 45+) that makes the risk 1.22 times higher in men and 1.28 in women. Applied once, it gave 82.5% / 53.1%, too low on specificity. No other values were tried.
- Not in the app; its models are unchanged. Run, from `server-ml` (about 2 minutes): `.venv/bin/python scripts/framingham_market_match.py --teaching data/raw/framingham_teaching.csv`. Tests: `tests/test_framingham_market_match.py`. The breakdown by group, the correction, the live check and the first 40 setups were separate checks.

## Everyone aged 45+ with no earlier heart disease (26 December 2026): NHEFS, without blood glucose

On 26 December the owner said the inputs need not be exactly the Framingham ones. That brings back the NHEFS result found earlier, now checked for overestimating and against the calculator on the market.

- **People:** 3,436 US adults aged 45–77, examined in 1971–75, all with no earlier heart disease. 712 (20.7%) had a **first** event within 10 years.
- **Outcome:** heart attack, angina or other coronary disease, stroke, TIA, heart failure or leg artery disease. This is close to what the Framingham calculator predicts.
- **Sugar inputs:** diabetes yes/no and a urine strip test. **There is no blood glucose value**, which the owner asked for earlier, so the owner and the doctor must decide whether this is acceptable.

| Random forest, 20% cut-off | AUC | Sensitivity | Specificity | Meets all |
|---|---|---|---|---|
| **With 10 extra questions** (3 habits, 7 symptoms or conditions), average of 50 repeats | **0.748** | **75.4%** | **61.6%** | **50 of 50** |
| The same, any overestimate removed | 0.747 | 72.2% | 64.8% | 50 of 50 |
| The same, 683 held-out people | 0.759 | 75.2% (68–82) | 65.5% (61–70) | yes |
| App inputs and urine test only, average of 50 repeats | 0.731 | 72.3% | 62.5% | 50 of 50 |
| The same, any overestimate removed | 0.730 | 70.6% | 64.2% | 40 of 50 |
| The same, 683 held-out people | 0.741 | 70.5% (63–78) | 68.2% (64–72) | yes, by one event |

**Against the Framingham calculator** (BMI version, because NHEFS has no HDL), 3,427 people aged 45–74:

| Tool | AUC | Sensitivity | Specificity | AUC above the calculator (95% interval) | Extra events found at the same specificity |
|---|---|---|---|---|---|
| **Framingham calculator** | 0.720 | 62.6% | 68.1% | | |
| Random forest, 10 extra questions | 0.746 | 75.2% | 61.7% | **+0.028** (0.013 to 0.043) | **+6.2 points** (2.1 to 9.8) |
| Random forest, app inputs and urine test | 0.729 | 72.1% | 62.6% | +0.012 (−0.001 to 0.024) | +3.5 points (0.1 to 7.3) |
| Neural network, app inputs and urine test | 0.739 | 72.2% | 63.2% | +0.019 (0.009 to 0.029) | +4.2 points (1.4 to 7.3) |

**To state with it:**

- **It leans on age.** The neural network finds 31.6% of events at ages 45–54 and flags nearly everyone aged 65+ (96.4% / 9.0%). The calculator has the same problem at 45–54 (30.7%).
- **Learning from the same study helps the models.** The calculator is used as published. Plain logistic regression with the app's inputs does as well as the neural network (AUC 0.740), so the gain is not from a cleverer model.
- **Not a fresh check.** Age 45+, the outcome and the forest were picked in earlier rounds on part of these people, and the held-out people were used before. The neural network was looked at only now: it passes 50 of 50 on average (72.4% / 63.1%) but misses on the held-out people by one event (69.8% / 67.2%).
- The urine test itself adds nothing measurable: the average is the same without it.
- The data are from the 1970s, and some symptoms may pick up heart disease that is already there.
- Run, from `server-ml` (about 5 minutes): `.venv/bin/python scripts/nhefs_everyone.py --folder data/raw/nhefs`. Tests: `tests/test_nhefs_everyone.py`. The age groups and the neural network's held-out check were separate checks.

**Other studies looked at in this round:** NHANES II (US, 1976–80, free from the [CDC](https://wwwn.cdc.gov/nchs/nhanes/nhanes2/Default.aspx)) has fasting glucose, HDL and all the main inputs, but only about 3,100 adults had the glucose test and only deaths are recorded, so at best it repeats the NHANES III result for older people. It has not been downloaded. SALSA (US Latinos aged 60+) follows people for about 5 years in its public description. Charleston (US, from 1960) and InCHIANTI (Italy) could not be confirmed to have blood glucose and heart events in the files they share.

## Best result with blood glucose (26 December 2026): Tehran, ages 30+ with a risk factor

Same two Tehran files, inputs and outcome as the next section. The group is everyone aged 30 or over with **at least one** of: high blood pressure (140/90 or more, or on medicine), raised blood sugar (fasting 100 mg/dL or more, or diabetes), or earlier heart disease or stroke. The app's form already asks for the first two.

- **People:** 2,793 first-phase adults with a known 10-year outcome; 584 (20.9%) had an event. 409 were under 40, with only 14 events, so the result says little about them.
- **Model:** the app's random forest settings, 13 inputs. The neural network is the backup.

| Who was scored, 20% cut-off | People, events | AUC | Sensitivity | Specificity | Predicted / observed | Meets all |
|---|---|---|---|---|---|---|
| **All first-phase people in the group**, each scored by a model that never saw their family, average of 50 repeats | 2,793, 584 | **0.774** | **80.3%** | **60.9%** | 20.8% / 20.9% | **50 of 50** |
| The same, any overestimate removed | 2,793, 584 | 0.774 | 77.7% | 63.7% | 20.9% / 20.9% | 50 of 50 |
| **Held-out families, 10 years** | 549, 133 | **0.797** (0.75–0.84) | **83.5%** (77–90) | **61.1%** (56–66) | 21.6% / 24.2% | **yes** |
| Later joiners, 7 years | 346, 51 | 0.672 (0.59–0.74) | 70.6% (57–83) | 59.3% (53–65) | 20.5% / 14.7% | no, specificity 0.7 points short |
| All unseen people together | 895, 184 | 0.759 (0.72–0.80) | 79.9% (74–86) | 60.3% (56–64) | 21.2% / 20.6% | yes |
| **No earlier heart disease**, average of 50 repeats | 2,425, 410 | 0.754 | 72.4% | 66.2% | 17.9% / 16.9% | 48 to 50 of 50, but see below |
| The same, overestimate removed | 2,425, 410 | 0.754 | **67.7%** | 70.1% | 16.9% / 16.9% | **0 of 50** |

The neural network gives 82.0% / 64.7%, AUC 0.806, on the held-out families.

**To state with it:**

- **People with no earlier heart disease are on the limit, not a clear pass.** The model overestimates their risk by about 1 point, and the pass depends on that. With it removed, sensitivity is 67.7%. This was known from the training families before the held-out people were scored.
- **All adults 30+ still miss.** Counting everyone outside the group as low risk gives 62.9% / 84.0%. One network for all adults gives 60.5% / 85.5%, although its AUC is 0.837. Only 12.1% of them have an event in 10 years, so a 20% line misses too many. People outside the group had events too: 159 of 3,354 (4.7%).
- It passes for the group as a whole, not in each part. Under 60: 66.5% / 77.1%. Aged 60–69: 91.2% / 27.2%. Men: 85.2% / 53.7%. Women: 74.5% / 66.0% (passes).
- **Glucose matters:** without glucose and diabetes 1 of 50 repeats passes (76.6% / 58.8%). Age and sex alone give AUC 0.676.
- **How it was chosen:** 18 groups were compared on the training families only, then the group and both models were fixed before the held-out people were scored. 468 of the 549 held-out people are also in the first data file, used for the earlier Tehran tests, so they are not fully new. A new group of people would be a stronger test.
- Run, from `server-ml` (about 6 minutes): the command in the next section with `--at-risk` added.

**Wider search in this round:** 12,626 open papers on follow-up studies with heart outcomes and blood sugar were read by program; 3,555 have a data file or link. After sorting by title, abstract and follow-up length, 12 were looked at closely, and none beats Tehran. South Africa's PURE file covers 5 years, the Chennai, Asturias and Peru files are about deaths, and the Beijing stroke file was tested before. Papers whose text does not give the follow-up length could have been missed.

### Improving this model (27 December 2026)

Same people, outcome and 20% line. 35 changes were compared on the training families only (10 cross-validations, relatives kept together): other model types, fixed directions, age effects, learning from all adults, using people lost early and later joiners, six more inputs, and averages of models. The rule was set first: meet all targets in at least 8 of 10 repeats, predict within 3 points for men who smoke, then the lowest log loss, taking the simpler model when nearly equal. A second round tried variants of the first round's winner by the same rule.

**Chosen: a small neural network (`DirectionNetwork`, 4 hidden units) whose inputs can only push risk in their known direction.** 10 inputs: the calculator's 8 (age, sex, smoking, blood pressure medicine, diabetes, total and HDL cholesterol, systolic pressure), fasting glucose, and earlier heart disease or stroke.

| 20% cut-off | Random forest (13 inputs) | App's network settings (13 inputs) | Chosen network (10 inputs) |
|---|---|---|---|
| All 2,793 first-phase people, 50 repeats: AUC | 0.774 | 0.782 | **0.783** |
| Sensitivity / specificity | 80.3% / 60.9% | 76.5% / 65.5% | **76.6% / 65.5%** |
| All targets met | 49 of 50 | 50 of 50 | 50 of 50 |
| Held-out families (549, 133 events) | 83.5% / 61.1%, AUC 0.797 | 82.0% / 64.7%, AUC 0.806 | 82.7% / 64.7%, AUC 0.805 |
| Later joiners, 7 years (346, 51 events) | 70.6% / 59.3%, AUC 0.672 | 66.7% / 63.1%, AUC 0.703 | 66.7% / 62.7%, AUC 0.706 |
| Men who smoke: predicted (28.1% had an event) | 21.5% | 26.5% | **28.4%** |

- **The gain is trust more than accuracy.** AUC is 0.009 above the forest (95% range 0.000 to 0.016) and level with the app's network settings. On the held-out families the difference from the forest could be chance (-0.009 to 0.027).
- **Smoking is fixed.** Only 12% of the training people smoke, so the forest rarely splits on it. A made-up man of 45 with high blood pressure goes from 8.3% to 18.6% if he smokes; the forest gives 9.7% to 11.4%, the MySihatPal calculator 11.2% to 21.6%.
- **People with no earlier heart disease still miss:** 67.5% / 70.9% on average, all targets met in 1 of 50 repeats. The forest passed there by overestimating them slightly. On the 2,367 people the calculator is made for (30-74): 67.0% / 71.9%, AUC 0.769, against 73.2% / 65.1%, AUC 0.762 for the calculator with its diabetes rule. Treating everyone with diabetes as high risk, as the website does, gives 71.5% / 65.3%. That rule was tried after the calculator's result was known.
- **The later joiners miss** on sensitivity (34 of 51 found).
- **The data looks close to its limit.** The changes gave AUCs of 0.762 to 0.778 in cross-validation, and more inputs or more people added almost nothing. A clear step up would need other information or many more people.
- The held-out families had been used in earlier tests, so they are not a fresh check.
- Leaving out people lost before 10 years makes the event rate slightly high: 20.1% against 19.3% when their follow-up is counted (training families).
- The forest passes 49 of 50 repeats here and 50 of 50 in the table above because the people were split in a different order.
- **Adding diastolic pressure as an 11th input changes nothing that matters.** Same rule as before (it had to lower the log loss by more than 0.001 on the training families; it was 0.0003 worse). All 2,793 people, 50 repeats: AUC 0.783 for both, 76.6% / 65.5% with 10 inputs and 76.6% / 65.7% with 11, all targets met in 50 of 50 for both. Held-out families: 82.7% / 65.4%, AUC 0.806. Left free to push either way, a higher diastolic pressure lowered the risk for 40% of people, so an 11-input version should only let it raise risk (then +10 mmHg adds about 1 point). On its own diastolic pressure hardly separates people in this group (AUC 0.508, against 0.607 for systolic).
- Not in the app. The comparison was run with temporary scripts that are not in the repository.

### The same network written in Keras (2 January 2027)

**In the app since 2 January 2027** (not released to the live site yet). The network was rewritten in Keras so that it is easier to explain. People, inputs and design are the same: 59 weights, fixed directions, average of five. All other sections on this page that name the Tehran model used the SciPy weights.

| | SciPy (before) | Keras (now) |
|---|---|---|
| Held-out families (549): AUC, sensitivity / specificity | 0.805, 82.7% / 64.7% | 0.809, 83.5% / 65.1% |
| Average of 10 repeats (2,793): AUC, sensitivity / specificity | 0.783, 76.4% / 65.5% | 0.784, 77.0% / 65.5% |
| Both targets met | 10 of 10 | 10 of 10 |
| Log loss, 10 repeats | 0.4225 | 0.4226 |
| No earlier heart disease or stroke (2,425), 10 repeats | 0.767, 67.3% / 70.9% | 0.768, 68.2% / 70.9% |
| Men who smoke, 10 repeats: estimate (28.1% had an event) | 28.3% | 28.3% |
| People for whom an input acts the wrong way | 0 | 0 |
| Events found at the specificity of the published Framingham score, which finds 62.5% (2,367 people; 20 repeats before, 10 now) | 63.6% | 64.7% |

- **Accuracy is the same.** The differences are too small to mean anything, so do not write that Keras is more accurate.
- **The estimates are not the same.** Half of the people move by less than 0.8 points, 56% by at most 1, and the largest change is 10.9. 64 of 2,793 cross the 20% line. A made-up man of 55 with 148 mmHg stays at 17.2%; if he smokes he goes from 31.1% to 29.6%.
- **The rule set before the trial was not met:** at least 95% of estimates had to stay within 1 point. The owner switched anyway, because the Keras code is easier to explain.
- **Settings:** the lowest error on the training people among ten settings. The learning rate was then made to slow down to 0. With a constant rate the last steps were still moving: the average estimate for the training people was 19.94% instead of 20.10%. This was noticed because a calibration test on the held-out people failed by 0.01 points; the fix was chosen on the training people only.
- **The service does not need TensorFlow.** It reads the same kind of file as before.
- Code: `server-ml/scripts/tehran_keras.py` and `save_tehran_model.py`. Results: `scripts/check_tehran_model.py`. The 10 repeats, the Framingham comparison, the ten settings and the comparison of single estimates were temporary scripts.

### The app's current model beside this Tehran model (27 December 2026)

Current: logistic regression, 14 inputs, Framingham. Tehran: the 10-input network above, trained on the training families only. The app also has safety rules: diabetes, a previous stroke or 180/110 and above is shown as high whatever the model says. Both models are shown with them.

**Made-up patients**, written before any was scored. They show how the models differ, not which is right.

| Patient | Current: risk, shown as | Tehran: risk, shown as | MySihatPal |
|---|---|---|---|
| Healthy woman, 35 (outside Tehran's group) | 0.4%, low | 0.8%, low | 1.0% |
| Healthy man, 45 (outside) | 3.3%, low | 3.0%, low | 5.6% |
| Man 50, smoker, normal pressure and sugar (outside) | 9.0%, low | 18.8%, **moderate** | 21.6% |
| Man 45, high blood pressure | 8.4%, low | 5.8%, low | 11.2% |
| The same man, smoking 20 a day | 12.7%, moderate | 13.6%, moderate | 21.6% |
| Man 40, poorly controlled diabetes | 14.7%, high (rule) | 24.7%, high | 13.2%, high (diabetes) |
| Woman 50, prediabetes, overweight | 2.6%, low | 4.2%, low | 6.3% |
| Man 55, diabetes | 17.5%, high (rule) | 30.4%, high | 29.4%, high (diabetes) |
| Woman 58, diabetes, treated blood pressure | 16.8%, high (rule) | 32.4%, high | > 30% |
| Man 60, smoker, high pressure and cholesterol | 36.7%, high | 42.0%, high | > 30% |
| Woman 65, treated blood pressure only | 8.2%, low | 12.4%, **moderate** | 13.7% |
| Man 68, treated blood pressure only | 27.3%, high | 27.0%, high | 29.4% |
| Man 57, treated blood pressure | 16.5%, moderate | 25.0%, **high** | 21.6% |
| The same man, after a stroke | 16.5%, high (rule) | 42.7%, high | does not apply |
| Man 70, smoker, diabetes, treated pressure | 76.6%, high | 68.4%, high | > 30% |

**Real people neither model was trained on**, 20% line, sensitivity / specificity.

| People | Current | Tehran | Current, with the rules | Tehran, with the rules |
|---|---|---|---|---|
| Tehran held-out families, risk factor, no earlier heart disease (468, 87 events) | 56.3% / 78.5%, AUC 0.756 | 73.6% / 70.3%, AUC 0.779 | 67.8% / 66.4% | 75.9% / 62.5% |
| The same with earlier heart disease or stroke included (549, 133) | 57.1% / 76.9%, AUC 0.763 | 82.7% / 64.7%, AUC 0.805 | 67.7% / 65.4% | 84.2% / 57.5% |
| Framingham third exam, everyone (595, 85) | 58.8% / 80.8%, AUC 0.761 | 69.4% / 71.2%, AUC 0.755 | 60.0% / 77.1% | 70.6% / 69.2% |
| Framingham third exam, risk factor (385, 77) | 64.9% / 69.5%, AUC 0.691 | 74.0% / 58.4%, AUC 0.697 | 66.2% / 63.3% | 75.3% / 55.2% |

- **Tehran finds more events at 20% in every row, and raises more false alarms.** In Framingham it ranks people no better (AUC difference -0.006, 95% range -0.031 to 0.018); it finds more there because its estimates are higher (17.9% against 14.3% seen).
- **In Tehran it ranks a little better:** +0.023 without earlier heart disease (0.000 to 0.047, so on the limit) and +0.043 with it (0.014 to 0.076). That is its home data.
- **One change at a time** (made-up man of 55, 148/90): smoking adds 11.1 points in Tehran and 6.6 in the current model. A heart rate 20 higher *lowers* the current model's risk by 1.2 points, which is the wrong direction; Tehran does not use heart rate. A previous stroke adds nothing in the current model, because nobody in its data had one; the app covers this with its rule. Tehran does not use BMI or diastolic pressure.
- The two percentages differ in meaning: Tehran also counts unstable angina and coronary disease seen on an angiogram. Tehran smokers were given the app's median cigarettes per day. The Tehran held-out families were used in earlier tests.
- The Tehran model needs HDL and earlier heart disease. The clinician form has asked for both since 28 December 2026.
- Run, from `server-ml` (about 20 seconds): `.venv/bin/python scripts/compare_test_cases.py --study data/raw/tlgs/pone.0167623.s003.dta --with-earlier-disease data/raw/tlgs/pone.0167623.s002.dta --teaching data/raw/framingham_teaching.csv --exam1 data/raw/framingham_exam1_outcomes.csv`. Tests: `tests/test_compare_test_cases.py`.

#### Could the Tehran model be used alone? Its limits (27 December 2026)

Every Tehran adult aged 30+, in the model's group or not, scored by a model that learned from the group only and never saw their family. Average of 50 repeats, 20% line, no app rules.

| People | Tehran: sensitivity / specificity | AUC | Predicted / observed | Shown as high | Meets 70% / 60% | Current model |
|---|---|---|---|---|---|---|
| Everyone 30+ (6,147, 743 events) | 62.7% / 84.4% | 0.837 | 11.9% / 12.1% | 21% | 0 of 50 | 41.3% / 91.3%, AUC 0.816 |
| Outside its group (3,354, 159) | 11.9% / 97.6% | 0.787 | 4.3% / 4.7% | 3% | 0 of 50 | 1.9% / 99.3%, AUC 0.786 |
| Its group (2,793, 584) | 76.5% / 65.5% | 0.783 | 20.9% / 20.9% | 43% | 50 of 50 | 52.1% / 79.8%, AUC 0.743 |
| Its group, under 50 (1,044, 87) | 50.7% / 91.1% | 0.830 | 8.4% / 8.3% | 12% | 0 of 50 | 20.7% / 98.2% |
| Its group, 60 and over (988, 319) | 87.2% / 32.7% | 0.682 | 32.5% / 32.3% | 74% | 0 of 50 | 68.7% / 50.2% |
| Its group, men 60 and over (503, 188) | 92.4% / 14.1% | 0.631 | 37.1% / 37.4% | 88% | 0 of 50 | 81.4% / 28.6% |

- **Its percentages hold outside its group**, although it never trained on those people. What does not carry over is the 70% / 60% result: people outside rarely reach 20%, so most of their events are missed. This is within the same study; only 210 people outside the group (8 events) could be checked in Framingham, where it estimated 11.2% against 3.8% seen.
- **One good sample is not a pass.** On the held-out families alone (1,195, 157 events) it gave 70.1% / 84.3% for everyone 30+, but none of the 50 repeats met both targets.
- **It does not read** diastolic pressure (82 or 108: 14.7% both times), BMI (23 or 40: the same) or how much someone smokes (3 or 40 a day: 25.8% both times). The current model does (12.4% and 18.6%; 12.9% and 20.9%; 16.1% and 27.3%).
- **HDL has to be measured:** for the same made-up man of 55 the risk is 17.7% at 0.8 mmol/L and 10.8% at 1.8.
- **Earlier heart disease needs a rule.** A man of 42 with a heart attack before and everything else normal gets 15.4%, moderate. Since 28 December 2026 the app shows anyone with earlier heart disease as high, without a percentage. (The current model gives him 3.4%, because it is not told.)
- **Young people can look low:** a woman of 38 who smokes, with 170/104, gets 3.8% (current model 4.7%, MySihatPal 10.0%).
- Under 30 it has never been tested, so the app shows "Not enough data" instead of a percentage. It reads high in Framingham (17.9% against 14.3% seen).
- These cases were picked to find weak spots, before any was scored. Part 4 of the script above.

### The MySihatPal calculator against the Tehran models, with the same 8 inputs

On 26 December the owner asked for the Tehran models to be tested against the calculator with the same inputs, and gave the one on the [MySihatPal website](https://mysihatpal.com.my/heart-protected/?results#framinghamRiskScore). Its rules were read from the page's own code. No form was submitted.

- **Inputs:** age, sex, total cholesterol, HDL, upper blood pressure, blood pressure medicine, smoking, diabetes. No blood glucose value.
- **Score:** the points table of the 2008 Framingham general cardiovascular score. The page's title says "Hard Coronary Heart Disease", but the points and the result are for 10-year CVD risk. The percentage stops at 30%.
- **High risk:** over 20%, **or any diabetes whatever the percentage**.
- **The copy is exact:** it gave the same answer as the website's own function for 20,000 made-up people.

Tehran adults aged 30–74 with no earlier heart disease, average of 20 repeats. The models have the same 8 inputs and always predict for families they never saw.

| People | Rule for high risk | Tool | AUC | Sensitivity | Specificity |
|---|---|---|---|---|---|
| All adults 30–74: 5,701, 552 events | over 20% | **MySihatPal** | 0.814 | 48.2% | 88.6% |
| | | Neural network | 0.819 | 47.3% | 88.6% |
| | over 20% or diabetes | **MySihatPal** | 0.814 | 56.9% | 84.8% |
| | | Neural network | 0.819 | 51.7% | 86.2% |
| High blood pressure or raised blood sugar: 2,367, 395 events | over 20% | **MySihatPal** | 0.760 | 61.0% | 74.9% |
| | | Neural network | 0.763 | 66.6% | 70.9% |
| | over 20% or diabetes | **MySihatPal** | 0.760 | **73.2%** | **65.1%** |
| | | Neural network | 0.763 | **72.0%** | **65.1%** |
| Everyone 50–74: 2,180, 406 events | over 20% | **MySihatPal** | 0.706 | 61.8% | 68.0% |
| | | Neural network | 0.704 | 61.5% | 67.7% |
| | over 20% or diabetes | **MySihatPal** | 0.706 | 68.5% | 63.6% |
| | | Neural network | 0.704 | 64.1% | 66.3% |

- **With the same inputs it is a tie.** The network's AUC is 0.006 higher for all adults (95% interval 0.000 to 0.012), too small to matter, and no different in the other two groups. At the same specificity it finds no more events in any group. Random forest and logistic regression are no better.
- **Blood glucose adds very little.** For all adults it lifts the network's AUC from 0.819 to 0.821, and for the risk-factor group from 0.763 to 0.770. Most of what it tells is already in the diabetes question.
- **The website itself meets 70% / 60% in the risk-factor group** once its diabetes rule is counted (73.2% / 65.1%, AUC 0.760). So does the network with the same rule (72.0% / 65.1%, 20 of 20 repeats; held-out families 72.3% / 64.2%). Part of that comes from the rule, not from the predicted risk: without it neither passes.
- **For all adults neither passes,** and nor do they for everyone 50–74 on average.
- **Diabetes here favours the website.** The Tehran study counts people whose diabetes was found by its own blood test. Someone who does not know they have it would answer "No" on the website.
- The models learned from other Tehran families and the calculator is used as published, which favours the models. The held-out families were used in earlier tests. The diabetes rule was tried on the models only after the website's result with it was seen.
- **Fault in the website:** with cholesterol typed in mg/dL it divides by 18, the factor for glucose, instead of 38.67. On made-up people the risk differed from the mmol/L answer 61% of the time, and 9% changed side of the 20% line. The comparison above uses mmol/L, the page's default.
- Run, from `server-ml` (about 10 minutes): `.venv/bin/python scripts/same_inputs.py --study data/raw/tlgs/pone.0167623.s003.dta --with-earlier-disease data/raw/tlgs/pone.0167623.s002.dta`. Tests: `tests/test_same_inputs.py`.

### The published Framingham formula, on the same people

The owner wants 20% as high risk because the project is compared with Framingham calculators people can already use. This runs the published calculator (Framingham general cardiovascular score, D'Agostino 2008) at its own 20% line on the same Tehran people. It is made for ages 30–74 with no earlier heart disease, so only they are compared. "Same specificity" means the share of events found when each model's line is moved to give the calculator's specificity.

| People with no earlier heart disease, average of 20 repeats | Tool | AUC | Sensitivity | Specificity | Found at the same specificity |
|---|---|---|---|---|---|
| All adults 30–74: 5,701, 552 events | **Calculator** | 0.817 | **50.5%** | **87.6%** | 50.5% |
| | Neural network | 0.820 | 48.0% | 89.0% | 52.8% |
| | Random forest | 0.811 | 49.8% | 88.3% | 51.2% |
| High blood pressure or raised blood sugar: 2,367, 395 events | **Calculator** | 0.763 | **62.5%** | **73.9%** | 62.5% |
| | Neural network | 0.770 | 66.6% | 72.0% | 63.6% |
| | Random forest | 0.757 | 71.6% | 67.4% | 63.4% |
| Everyone 50–74: 2,180, 406 events | **Calculator** | 0.708 | **64.0%** | **65.9%** | 64.0% |
| | Neural network | 0.709 | 61.1% | 69.0% | 64.7% |
| | Random forest | 0.692 | 62.9% | 66.5% | 63.4% |

- **The published formula does not reach 70% / 60% at 20% either**, in any of these groups. A website that also counts everyone with diabetes as high risk does reach it in the risk-factor group (see the MySihatPal section above). The other studies in "The published Framingham score at its own 20% line" show the same.
- **The models are level with the calculator, not better.** On the held-out families the network's AUC is 0.012 to 0.020 higher, but every 95% interval includes zero. The forest's extra sensitivity in the risk-factor group comes with lower specificity: at the same specificity it finds 63.4% against 62.5%.
- **What the project adds** is a score for people with earlier heart disease or stroke, whom the calculator is not made for, a blood glucose value as an input, and an explanation of each result.
- It is not a perfectly fair race. The models learned from other Tehran families, while the calculator came from Americans and is used as published. The calculator also counts heart failure and leg artery disease as events. The cholesterol version is shown; the BMI version finds fewer events.
- Run, from `server-ml` (about 5 minutes): `.venv/bin/python scripts/market_calculator.py --study data/raw/tlgs/pone.0167623.s003.dta --with-earlier-disease data/raw/tlgs/pone.0167623.s002.dta`. Tests: `tests/test_market_calculator.py`, which reproduce the two worked examples of the 2008 paper (10.48% and 15.62%).

**Papers that tested heart risk calculators:** 2,071 open papers were found and the 1,977 not covered before were read by program; 671 have a data file or link. None offers a better file. The closest: a Japanese community study (1,826 people, 31 heart deaths in 10 years), a Trinidad file (events collected looking back, no follow-up) and an Indian Framingham study that shares only a checklist.

### Why all adults of every age do not pass at 20%

A 20% line catches most events only when many people have one. This is a rough calculation for a model whose risks are right on average, with bell-shaped scores:

| People having an event in 10 years | Lowest AUC that gives 70% / 60% at a 20% line |
|---|---|
| 10% | about 0.91 |
| 12% (all Tehran adults 30+) | about 0.89 |
| 15% (Framingham) | about 0.86 |
| 18% | about 0.81 |
| 20–24% | about 0.72 to 0.77 |

The best AUC measured here for all adults 30+ is 0.837, on Tehran. So another dataset of adults of all ages is unlikely to pass, whatever its size. A dataset needs about 20–24% of people having an event, which means older or higher-risk adults. That is why CHARLS (ages 45+) is still worth testing.

**How rough it is:** for all Tehran adults it expects 60.4% / 87.0% and 60.5% / 85.5% was measured. For the other three Tehran groups it is up to 7 points off in sensitivity. For the app's Framingham model it is far too hopeful (54% expected, 36% measured). Use it as a guide, not a proof.

## Second result (26 December 2026): Tehran, everyone aged 50 and over

The Tehran paper ([Sardarinia 2016](https://doi.org/10.1371/journal.pone.0167623), CC BY) has **two** data files. Every earlier test used the first (S3 File), which leaves out people with earlier heart disease or stroke. The second (S2 File, 3.3 MB, downloaded with the owner's yes) adds 472 of them and records their later events. People of any blood sugar level are included.

- **People:** 2,561 first-phase adults aged 50+ with a known 10-year outcome; 578 (22.6%) had an event. 303 had earlier heart disease or stroke.
- **Outcome:** the first heart attack, unstable angina, coronary disease shown on an angiogram, stroke or cardiovascular death after the examination. For the 303 this is a repeat event.
- **Model:** the app's neural network settings, 13 inputs: age, sex, smoking, blood pressure medicine, high blood pressure, diabetes, total and HDL cholesterol, systolic and diastolic pressure, BMI, fasting glucose, and earlier heart disease or stroke (yes/no).

| Who was scored, 20% cut-off | People, events | AUC | Sensitivity | Specificity | Predicted / observed | Meets all |
|---|---|---|---|---|---|---|
| **All first-phase people 50+**, each scored by a model that never saw their family, average of 50 repeats | 2,561, 578 | **0.738** | **72.5%** | **62.7%** | 22.7% / 22.6% | **50 of 50** |
| **Held-out families, 10 years** | 509, 131 | **0.768** (0.72–0.81) | **79.4%** (72–86) | **62.7%** (58–67) | 23.8% / 25.7% | **yes** |
| Later joiners, 7 years | 321, 53 | 0.686 (0.62–0.75) | 71.7% (59–83) | 59.3% (54–65) | 22.5% / 16.5% | no, specificity 0.7 points short |
| All unseen people together | 830, 184 | 0.742 (0.70–0.78) | 77.2% (71–83) | 61.3% (57–65) | 23.3% / 22.2% | yes |

A random forest, named as the backup, gives the same picture: held-out 78.6% / 62.7%, AUC 0.759.

**What makes it stronger than the other passes:**

- It covers any blood sugar level, not only raised blood sugar.
- It predicts heart events, not only deaths, and predicted risk matches observed risk, so 20% means 20%.
- **Glucose helps here.** Without glucose and diabetes the average is 71.7% / 59.8% and only 16 of 50 repeats pass.
- It is not just age: age and sex alone give AUC 0.602 and 78.4% / 36.0%.

**To state with it:**

- **People with no earlier heart disease miss on their own:** 62.4% / 67.7% on average (AUC 0.707), 69.0% / 68.3% in the held-out families. They are the people a Framingham score is made for. People with earlier disease are nearly all flagged, which is expected.
- It passes for the group as a whole, not in each part. Under 60: 61.4% / 75.7%. Aged 70+: 88.8% / 29.5%. Women: 64.6% / 71.1%. Men: 78.5% / 52.4%.
- **How it was chosen:** six age limits and four models, on training families only. The first rule asked for a pass in all 5 repeats; the network passed 5 of 5 when relatives could be on both sides of a split, and 4 of 5 when they could not. The rule was then changed to a passing average and at least 8 of 10 repeats (it got 9), before any held-out person was scored. At 45+ no model passes.
- The 434 held-out people without earlier disease had been used in earlier Tehran tests. The 75 with it had not.
- It is not from overestimating: with any overestimate removed it is 71.0% / 64.2%, still 50 of 50.
- 219 of the 2,780 people aged 50+ were left out: lost before 10 years, or an input missing. One city in Iran, examined 1999–2001.
- Run, from `server-ml` (about 1 minute): `.venv/bin/python scripts/tlgs_everyone.py --study data/raw/tlgs/pone.0167623.s003.dta --with-earlier-disease data/raw/tlgs/pone.0167623.s002.dta`. Tests: `tests/test_tlgs_everyone.py`.

**Also checked in this round:** 1,181 papers from the Tehran study; 62 have a data file or link, and judging by titles and four papers read, none of the others offers new heart events. Those files were not opened. A scan of 33 other studies' papers was stopped before it finished, once this passed.

## New on 26 December 2026: NHANES III passes at 20% when everyone aged 62+ is included

The owner allowed some inputs to differ from Framingham, but blood glucose must stay. NHANES III (US adults examined 1988–94, free CDC files, no sign-up) has **all 14 of the app's inputs**. An earlier test left out people with earlier heart disease and failed at ages 69+. This test includes them.

- **People:** 4,260 aged 62+ with a known 10-year outcome and all inputs.
- **Outcome:** **death** from heart disease or stroke within 10 years. Heart attacks and strokes that people survived are not recorded.
- **Main model:** the app's neural network settings, the app's 14 inputs plus two questions (earlier heart attack, heart failure). Chosen from 60 combinations on training people only, before the held-out people were scored.

| Held-out people, 20% cut-off | People (deaths) | AUC | Sensitivity (95% interval) | Specificity (95% interval) |
|---|---|---|---|---|
| **Everyone 62+, main model** | 871 (172) | **0.754** | **72.7%** (66–79) | **64.7%** (61–68) |
| Everyone 60+, random forest, same inputs | 951 (175) | 0.748 | 72.0% (66–78) | 66.0% (63–69) |
| Everyone 62+, random forest, the app's 14 inputs only | 871 (172) | 0.713 | 69.8% (63–76), just misses | 62.5% (59–66) |

Over 100 other random splits the main model averaged 73.4% / 67.3% (AUC 0.759) and met both targets in 87. Predicted risk averaged 20.7%, observed 19.7%.

**Weaknesses to state:**

- **It is a risk of death, not of a first heart attack or stroke,** so it is not the outcome of the Framingham score or the app.
- **It misses for people with no earlier heart disease or stroke** (684 held-out people): 60.7% / 73.0%. They are the people a Framingham score is made for. The overall pass depends on including the 187 with earlier disease or an unclear history.
- **It leans on age.** Ages 62–69: 32.3% / 93.2%. Ages 80+: 97.5% / 4.7%, nearly everyone is flagged. Age and sex alone average 69.5% / 63.3%.
- **Blood glucose is used but adds nothing measurable:** without it the average is 74.0% / 67.0%.
- **Not a perfectly fresh check.** Held-out people without earlier disease had been used once, for the earlier test. Those with earlier disease were part of a first look at which ages could work.
- The examinations are over 30 years old, and heart disease deaths have fallen since. Glucose was not always measured fasting. Survey weights were not used.

### Checked on NHANES 1999–2008: passes, but only because it overestimates risk

NHANES 1999–2008 are different US adults with the same inputs and deaths to 2019. The owner agreed to the download on 26 December 2026 (62 free CDC files, 141 MB). The three NHANES III models above were applied **unchanged**; nobody in this group had been used before.

| Unseen people, 20% cut-off | People | AUC | Sensitivity | Specificity | Predicted / observed |
|---|---|---|---|---|---|
| **Everyone 62+, main model** | 6,361 | **0.750** | **72.2%** (69–75) | **67.7%** (66–69) | **18.3% / 12.6%** |
| the same model, corrected to match what happened | 6,361 | 0.750 | **48.6%** (45–52), misses | 81.8% (81–83) | 12.6% / 12.6% |
| Everyone 60+, random forest, same inputs | 7,184 | 0.761 | 75.0% (72–78) | 66.8% (66–68) | 18.0% / 11.5% |
| Everyone 62+, random forest, the app's 14 inputs only | 6,361 | 0.730 | 73.3% (70–76) | 61.7% (60–63) | 19.9% / 12.6% |
| of these, no earlier disease | 5,007 | 0.743 | 70.8% (67–75) | 67.9% (67–69) | 18.3% / 9.4% |

- **What holds up:** how well the model ranks people. AUC 0.750 on 6,361 new people, against 0.754 before.
- **What does not:** the 20% line. Heart and stroke deaths fell between the two surveys, so the model overestimates. Of 767 people it placed at 17–23%, 13.0% died of heart disease or stroke. Its "20%" is really about 13%.
- **So do not present this as a pass at a true 20% line.** Once the risks are corrected, all three models miss.
- Training on 1999–2008 directly does not pass either: 48 combinations (ages 62+ to 75+, two input sets, four models), none met both targets in any cross-validation. The death rate is too low at 62+, and age tells people apart less at 75+.
- **Tehran does not have this problem.** Among its 1,339 first-phase people, predicted risk averages 20.2% and observed is 20.1%. This is another reason to keep Tehran as the main result.
- Ages are recorded as 85 for anyone older (80 in 2007–08). People with a missing input were left out. Survey weights were not used.

Run: `.venv/bin/python scripts/nhanes1999_experiment.py --nhanes3 data/raw/nhanes3 --folder data/raw/nhanes1999` (from `server-ml`). Tests: `tests/test_nhanes1999_experiment.py`. Files, from `wwwn.cdc.gov/Nchs/Data/Nhanes/Public/{year}/DataFiles/`: listed in the script; death records from the CDC linked mortality folder.

### Running the NHANES III test

Run: `.venv/bin/python scripts/nhanes3_experiment.py --folder data/raw/nhanes3` (from `server-ml`; about 2 minutes). Tests: `tests/test_nhanes3_experiment.py`.

**The same change on the other files.** It works on Tehran's second file, see the first two sections. The Framingham teaching file has people with an earlier heart attack or stroke, but dates their event at or before the examination, so new ones cannot be seen (494 of 507 examinations).

**New paper search, same day, blood glucose required:** 1,410 open papers with heart outcomes and shared data were found; 430 were new and relevant by title and summary, and were opened by program. 191 had a file or data link and 21 of those mention 7.5 years or more of follow-up. The most relevant were read; none was a new match. Examples: Israeli civil servants (no glucose mentioned), Chennai CURES (deaths), Kailuan (91,598 people but 6.8 years and 3.6% with an event), Shenzhen elderly (file restricted).

## With the 20% line fixed (owner's decision, 25 December 2026)

The owner keeps 20% as the line, so results at 10% below are background only. Best options at 20%, 10-year risk unless stated:

| Option | Blood glucose | Unseen people (sensitivity / specificity) | 100 other splits, both met | Main problem |
|---|---|---|---|---|
| **Tehran, 30+ with high blood pressure, raised blood sugar or earlier heart disease**, random forest with 13 inputs | Yes | 83.5% / 61.1% held-out families; 70.6% / 59.3% later joiners | not run; 50 of 50 cross-validations (average 80.3% / 60.9%) | On the limit for people with no earlier heart disease; covers 45% of adults 30+ |
| **Tehran, everyone 50+**, network with 13 inputs (earlier heart disease included) | Yes | 79.4% / 62.7% held-out families; 71.7% / 59.3% later joiners | not run; 50 of 50 cross-validations (average 72.5% / 62.7%) | Misses for people with no earlier heart disease taken alone |
| **Tehran, 40+ with raised blood sugar**, network with 12 inputs (heart rate removed) | Yes | 80.4% / 61.8% held-out families (third use); **64.3% / 63.0% later joiners** | 60 (average 72.6% / 65.1%) | Misses on the later joiners (182 people, 28 events, 7 years) |
| **NHANES III, everyone 62+**, network with the app's 14 inputs and 2 questions | Yes | 72.7% / 64.7% | **87** (average 73.4% / 67.3%) | Risk of death only; misses for people with no earlier heart disease; overestimates risk in later people (1999–2008) |
| NHEFS, any CVD, 45+ | Urine test only | 75.2% / 65.5% | 63 (average 74.8% / 61.6%) | No blood glucose, ten extra questions |
| Framingham, **18-year** risk | Yes | 73.2% / 63.0% | 64 (average 74.4% / 61.2%) | Not a 10-year risk |

**Groups by sex do not help.** 13 groups (men or women from different ages, and men 40+ with women 50+) and 2 models (one for all, one per sex) were compared on training families. The rule, set beforehand, was both targets in at least 8 of 10 repeats. None met both in any repeat. The closest was men 45+: 64.1% / 62.7%, AUC 0.698. Held-out men aged 30+ had scored 71% / 79%, but the training families give 55.0% / 80.9%, so that was luck. The groups were therefore not checked on unseen people. A separate check, not part of a script.

### Overall result at 20%: meets all three targets

Tehran, adults 40+ with raised blood sugar (fasting glucose 100 mg/dL or more, or diabetes), the app's neural network settings with 12 inputs: age, sex, smoking, blood pressure medicine, high blood pressure, diabetes, total and HDL cholesterol, systolic and diastolic pressure, BMI, fasting glucose. 95% intervals in brackets, relatives kept together.

| Who was scored | People, events | AUC | Sensitivity | Specificity | Meets all |
|---|---|---|---|---|---|
| **Everyone the model never trained on** | 445, 84 | **0.737** (0.67–0.80) | **75.0%** (65–85) | **62.3%** (58–67) | **yes** |
| of these, held-out families, 10 years | 263, 56 | 0.763 (0.69–0.83) | 80.4% (68–91) | 61.8% (55–69) | yes |
| of these, later joiners, 7 years | 182, 28 | 0.675 (0.56–0.77) | 64.3% (46–81) | 63.0% (55–70) | **no** |
| **All first-phase people**, each scored by a model that never saw their family, average of 50 repeats | 1,339, 269 | **0.745** | **72.3%** | **65.1%** | **50 of 50** |

**To state with it:**

- It is for adults 40+ with raised blood sugar, not for everyone. For all adults 30+ the same study misses at 20%.
- The later joiners miss on their own. Their events are counted within 7 years, so the first row mixes 7 and 10 years. **The last row is purely 10-year risk.**
- The two unseen groups were added together after each had been seen separately, and this was the held-out families' third use. The group was chosen on the training families, which are part of the last row, so that row may be slightly flattering.
- The lower ends of the intervals are below 70% and 60%, so a new sample could miss.
- Run: `scripts/tlgs_overall.py`, about 10 seconds. Nothing is chosen or saved in it.

## Search on 26 December 2026: a dataset for all adults

**No openly downloadable dataset was found that meets everything for all adults.** (Later the same day NHANES III passed for everyone aged 62+, for risk of death: see the first section.) The best next step is CHARLS, which the owner is requesting.

**Why "all adults" is so hard at 20%.** With accurate risks, finding 70% of events at the 20% line needs roughly this many people to have an event within 10 years (an estimate, assuming normally distributed log-odds):

| AUC | 0.72 | 0.74 | 0.78 | 0.82 | 0.85 |
|---|---|---|---|---|---|
| Event rate needed | 21.6% | 21.1% | 19.7% | 17.6% | 15.6% |

Among Tehran adults aged 30 and over, 9.8% had an event, and 9.0% in the app's data. So the study has to be of middle-aged or older adults with many events, not a better model of the same people.

**What was searched:** 3,754 more records in the shared research-data index (screened by title and description), and the text of about 7,200 more open papers (screened by program for attached data files and long follow-up, not read one by one). Only the UAE study below has measured blood sugar, first heart events, about 9 years of follow-up and an attached patient file.

| Dataset | What it has | View |
|---|---|---|
| **UAE, Tawam Hospital** ([Al-Shamsi 2019](https://doi.org/10.1186/s12872-019-1131-2)) | 977 adults with at least one risk factor and no earlier disease; HbA1c, not glucose; median 8.9 years; 12.7 major events per 1,000 person-years; patient file attached | **Not tested yet.** The event rate is probably too low to pass for everyone. Could also check the Tehran model on another country |
| Wanzhou, China ([PMC13626905](https://pmc.ncbi.nlm.nih.gov/articles/PMC13626905/)) | 1,875 adults aged 60+, HbA1c and HDL, 207 events (11.0%), a CSV file attached | Median 5.1 years, so not a 10-year risk |
| Northern Shanghai ([PMC12142050](https://pmc.ncbi.nlm.nih.gov/articles/PMC12142050/)) | 3,352 older adults, 5.6 years | Too short |
| Occupational cohort ([PMC12339258](https://pmc.ncbi.nlm.nih.gov/articles/PMC12339258/)) | 12,027 workers, 8 years, data on figshare | Events too rare |
| Beijing Communities Diabetes Study ([PMC7136369](https://pmc.ncbi.nlm.nih.gov/articles/PMC7136369/)) | 3,232 people with diabetes, 10 years | Data on request only; the figshare page holds a slide |
| Rancho Bernardo | See below | The site still shows a certificate for another address, so it was not opened |

**Second round, same day:** R data packages, OpenML, Hugging Face, GitHub, Zenodo, figshare and two other research archives (Dutch and Canadian). Listings were screened by title. Nothing met every requirement. The closest:

| Dataset | What it has | Why not |
|---|---|---|
| CRELES, Costa Rica ([Harvard Dataverse](https://doi.org/10.7910/DVN/7AUOAO), CC BY-NC) | 2,827 adults aged 60+, fasting blood tests in 2005, deaths followed to May 2020 | The public file gives the date of death but **not the cause**, so it is not a heart risk |
| TILDA, Ireland (50+, from 2009–11) | Cholesterol and blood pressure; HbA1c was measured | People who died between visits are removed from the shared files, so fatal events are missing |
| Beijing community study ([Zenodo 5012974](https://zenodo.org/records/5012974)) | 1,499 adults, mean age 61, 154 major events (10.3%), patient file attached | Median 4.8 years, not 10 |
| PRE-CARE ML, Brazil ([Zenodo 12752433](https://zenodo.org/records/12752433)) | 18,000 hospital stays | One third of the sample were picked because they had an event, so its risks are not real rates; 5 years |
| MHAS, Mexico (50+) | About 2,000 people with HbA1c and HDL in 2012 | 9 years at most (2021), self-reported events; event rate not found |
| NSHAP, US (57+) | HbA1c from 2005–06 | Cholesterol not confirmed at the first visit; needs an ICPSR account; accuracy unknown |
| SURDIAGENE, France | 1,409 people with type 2 diabetes, about 9 years | GitHub has the analysis only, no patient data; diabetes only |

- **Not searched:** Harvard Dataverse refuses automated searches. Its datasets should mostly appear in the shared index already searched.

**Third round, same day:** archives the shared index may miss. Searched: the European social science catalogue (CESSDA, 588 records), PhysioNet's full project list (585), OSF (630), China's Science Data Bank (838, in English and Chinese), J-STAGE Data in Japan, Mendeley Data (562), the EU's B2FIND index (442), a Dutch health archive, and the two GitHub searches cut off earlier. Records were screened by title and summary, so a badly described dataset could be missed. Nothing met every requirement.

| Dataset | What it has | Why not |
|---|---|---|
| British Regional Heart Study ([UK Data Service 9402](https://doi.org/10.5255/UKDA-SN-9402-2)) | Men aged 60–79 examined with blood tests in 1998–2000, then followed for heart disease through medical records | Men only. Users must be **based in the UK**, pass a researcher course and be approved by the owner |
| Shaoxing health records, China ([Science Data Bank](https://doi.org/10.57760/sciencedb.j00253.01508), CC0) | 39,038 adults aged 40+ with no earlier heart disease, one 5.4 MB file | About 4.4 years of follow-up, deaths only (1,227, 3.1%) |
| ULSAM, Sweden (Swedish National Data Service) | Men examined at 50, 60, 70 and later, with glucose tests and yearly links to hospital and death registers | Men only; the catalogue lists access as restricted, through an outside party |
| Shanghai Elderly Cardiovascular Health study ([Mendeley Data](https://doi.org/10.17632/d4z7psn2n8)) | Community study of older adults | The shared file is a supplement document, not patient data |
| "Cardiovascular Risk & Heart Failure Cohort" (OSF 2dy6k) | 10,000 "patients", 10 years | **Computer-generated, not real people.** Do not use |

- **Not checked:** a Beijing study of residents aged 40+ with about 9.85 years of follow-up ([paper](https://link.springer.com/article/10.1186/s12872-026-07183-9)). The journal's site was down, so whether its data are shared is unknown.

### Best lead: the ATTICA study (Athens, Greece)

**The only dataset found so far that could meet every target for general adults, not one patient group.** Not tested: the patient file is not public, and the authors share it on request.

- **Match:** 3,042 adults (18+) with no earlier heart disease, examined 2001–02 and followed for 10 years. Fasting glucose, total and HDL cholesterol, blood pressure, smoking, diabetes and BMI were measured. High blood pressure is recorded "including medication", so a separate medicine field is not confirmed.
- **Events:** 317 of the 2,020 people with a known 10-year outcome (15.5%). The outcome is wider than the app's: heart attack, angina, other coronary disease, heart failure, irregular heartbeat and stroke.
- **Published accuracy:** C-index 0.77 to 0.83 in men and women ([2020 paper](https://pmc.ncbi.nlm.nih.gov/articles/PMC7180686/)).
- **Why it suits a 20% line:** 10-year risk rises steeply with age ([2024 paper](https://pmc.ncbi.nlm.nih.gov/articles/PMC11755155/), urban areas): 4.9% up to 35, 6.1% at 35–45, 17.0% at 45–55, 31.5% at 55–65, 55.2% over 65.

**Estimated result at 20%, from published figures only, not a test:**

| Ages | Sensitivity | Specificity | Scenarios meeting both targets |
|---|---|---|---|
| 18+ | 62–72% | 76–81% | 2 of 6 (one borderline) |
| 35+ | 66–76% | 68–76% | 4 of 6 |
| **40+** | **69–79%** | **61–71%** | **5 of 6** |

- The scenarios vary the spread of ages and how much the other risk factors add. The age mix is an assumption. On four results already known, a simpler version of the same method was within about 6 points for sensitivity and 4 for specificity.
- About a third of the 3,042 people have no recorded 10-year outcome, which could bias the rates.
- **To request it:** the 2024 paper says its raw data "will be made available by the authors, without undue reservation"; other ATTICA papers say on reasonable request. Contact: Prof. Demosthenes Panagiotakos, corresponding author (address in the papers). Copy the project supervisor in. A data agreement or ethics letter may be asked for, and the reply time is unknown.

**Also checked:** Yazd Healthy Heart (Iran) has 10 years, but only 101 of 1,623 people (6.2%) had an event. None of the ATTICA group's 88 papers in PubMed Central has the ATTICA patient file attached. Rancho Bernardo's site still shows a certificate for another address (26 December 2026).

**Fourth round, same day: a search by event rate instead of by topic.** Two sweeps of Europe PMC, both by script, so a study worded unusually could be missed:

1. 12,656 summaries of long-term heart studies (2004 to 2026) were read for a stated event rate of 13% to 33% over about 10 years. 229 matched, and the 111 in PubMed Central were opened.
2. 1,129 papers that mention a public data file were found. After reviews, trials, hospital patients and already known surveys were removed by title and summary, 569 were opened and 287 had a file or link; these were screened by title and summary, and the likely ones read.

**No new open dataset met the needs. Tehran was the only open file found with heart events over 10 years, blood glucose and enough people.** The closest others:

| Study | What it has | Why not |
|---|---|---|
| Malaysian primary care ([PMC4442208](https://pmc.ncbi.nlm.nih.gov/articles/PMC4442208/)) | 967 patients, 10 years, 127 events (13.1%), HbA1c | The data link now leads to a sign-in page, not opened. The Framingham score reached AUC 0.63 there |
| Ningxia, rural China ([PMC10728432](https://pmc.ncbi.nlm.nih.gov/articles/PMC10728432/)) | 1,381 adults, 9.75 years, fasting glucose and HDL, 168 with coronary disease (12.2%) | Data on request; coronary disease only; rate probably too low |
| ESSE-RF, Russia ([PMC11023576](https://pmc.ncbi.nlm.nih.gov/articles/PMC11023576/)) | 7,251 adults aged 40–69 without diabetes | Data on request; 10 years of follow-up not confirmed. The attached spreadsheets are simulated numbers and calibration factors |
| PURE, South Africa ([PMC9365156](https://pmc.ncbi.nlm.nih.gov/articles/PMC9365156/)) | About 2,000 adults, glucose and HbA1c, CSV attached (not downloaded) | 5 years, 94 events (4.7%) |
| LURIC, Germany | 484 of 2,943 (16.4%) died of heart disease in 10 years | Heart clinic patients, not the general public |
| PIVUS, Sweden | 153 of 832 (18.4%) had an event in 10 years | Everyone was aged 70 |

**Fifth round, same day: older public studies held by government and university sites.** The catalogue of the US social science archive (ICPSR, 473 matching records) and the CDC file listings were read. ICPSR's own pages refuse automated visits, so only its public catalogue descriptions were used. Nothing was downloaded.

| Study | What it has | Why not |
|---|---|---|
| **Strong Heart Study** (American Indian communities, US, 45–74) | Fasting glucose, HDL, blood pressure; [1,120 of 3,945](https://pubmed.ncbi.nlm.nih.gov/17440172/) (28.4%) had an event in 10 years | [Data only for approved projects](https://strongheartstudy.org/Research/Study-Data-and-Study-Samples/Study-Data), reviewed by the participating tribes; not realistic for this project. With heart failure counted, the rate is too high for specificity |
| NHANES II (30–75, 1976–80) and NHANES 1999–2008 | Free CDC files with glucose and deaths up to 1992 and 2019 | Deaths only, like NHANES III. 1999–2008 tested on 26 December 2026: no true pass at 20%, see the first section. NHANES II not tested |
| Tecumseh, Michigan, 1959–69 | Exams, laboratory work, ECG | Last exam 7 to 10 years after the first; glucose and HDL not confirmed; ICPSR account |
| MIDUS 2 (US) and SEBAS (Taiwan) | Blood tests in about 1,000 people each | MIDUS follow-up of 10 years not confirmed; SEBAS covers 2000 to 2006 only |

**An event rate can also be too high.** The table at the top of this search covers sensitivity only. With many events, too many healthy people sit above 20% and specificity fails. Lowest AUC that passes **both** targets at 20% (same estimate, within about 6 points on known results):

| Dataset | 10-year event rate | AUC needed |
|---|---|---|
| ATTICA, all ages | 15.5% | 0.85 (less from age 40) |
| CHARLS | 20.5% to 25.8%, depending on the paper | 0.72 to 0.79 |
| ELSA, 50+ | 25.7% | 0.79 |
| Strong Heart, all events | 28.4% | 0.82 |
| HRS | 40% (12 years) | 0.89 |

The best range is about 21% to 24%, where an AUC of 0.72 to 0.76 is enough. **ELSA and HRS are therefore poor choices at 20%; CHARLS and ATTICA from age 40 remain the best two.**

**Sixth round, same day: 45 named studies.** Their paper summaries were screened by script for 17% to 28% of people having an event over about 10 years; 13 had at least one match. The matches were not all read, and several were about deaths or heart failure alone. A blank result does not prove a study has no such figure. Two were followed up:

| Study | What it has | Problem |
|---|---|---|
| **Cardiovascular Health Study** (US, 65+) | [917 of 4,249](https://pmc.ncbi.nlm.nih.gov/articles/PMC7727000/) (21.6%) had a heart attack, stroke or heart death in 10 years, close to the ideal rate for a 20% line | C-statistic 0.68 in men and 0.69 in women for an existing score, which is just short; about 0.72 to 0.74 is needed. Only ages 65+. Needs the supervisor to apply and ethics approval |
| **MrOS** (US men, 65+) | [Data after making an account and accepting its agreement](https://mrosonline.ucsf.edu/) | Men only; heart events were recorded only in its sleep study; accuracy not found, and heart risk is harder to separate at this age |

Health ABC's site asked for a robot check, so it was not opened.

**What published studies say about CHARLS.** The share of people with an event is right for the 20% line, but the reported accuracy varies a lot, so a pass is possible, not expected:

| Study | People | Had an event | AUC (test people) |
|---|---|---|---|
| [Sci Rep 2026](https://pmc.ncbi.nlm.nih.gov/articles/PMC13172415/) | 8,080 aged 45+, 9 years | about 22% | Random forest 0.829 (68.1% / 79.5%, cut-off not stated in the parts read); logistic regression 0.792 |
| [BMC Public Health 2025](https://pmc.ncbi.nlm.nih.gov/articles/PMC11806717/) | about 11,600, 9 years | 20.5% | Not read |
| [Preprint 2025](https://sciety.org/articles/activity/10.21203/rs.3.rs-6906133/v1) | 4,580 aged 60+, about 7 years | 28.7% | Logistic regression 0.649; Framingham score 0.504 |

About 0.74 is needed at a 20.5% event rate. In CHARLS, heart disease and stroke are reported by the participants, not confirmed from hospital records. One archive also offers a ready-made CHARLS patient file ([Mendeley c95bhdxfbv](https://doi.org/10.17632/c95bhdxfbv)); it was not downloaded, because CHARLS data should come from the CHARLS site under the owner's own agreement.

**CHARLS requests to make** (data page, "Request for data"): 2011 Wave 1 (for the blood file), Harmonized CHARLS, and 2020 Wave 5. Then see "Running the CHARLS test". It covers 9 years at most, not 10.

## What a dataset needs

- Follow-up over time: inputs measured first, first heart disease or stroke recorded later.
- About 20–25% of people having an event, and an AUC of about 0.72 or more. This is an estimate that assumes accurate risks and normally distributed log-odds. The current data has 9.0% and 0.744.
- The service's inputs: age, sex, blood pressure, cholesterol, smoking, diabetes, BMI, **blood glucose** (the doctor's preference), and if possible heart rate.

## Current data at each cut-off (logistic regression, 746 test patients)

| Cut-off | Sensitivity | Specificity |
|---|---|---|
| 8% (chosen on training data only) | 71.6% | 64.4% |
| 10% | 65.7% | 71.7% |
| 15% | 46.3% | 83.8% |
| 20% | 36% | 89% |

## Improved Tehran model (25 December 2026)

**The owner has kept the 20% line, so this model does not meet the requirement.** At the app's 10% line, for all adults aged 30 and over, it met both targets in both unseen groups. **At 20% it does not reliably meet them, not even for people with raised blood sugar.**

**Model:** the average of five small neural networks. **Nine inputs:** age, sex, smoking, blood pressure medicine, diabetes, total cholesterol, HDL cholesterol, systolic blood pressure and fasting glucose. Each input can only act in its known direction, so the heart rate error cannot return. It learned from 4,665 adults aged 30 and over (458 events), not only from those with raised blood sugar.

| Unseen people | Line | AUC | Sensitivity | Specificity | Both met |
|---|---|---|---|---|---|
| **Everyone 30+, held-out families** (1,114, 111 events, 10 years) | **10%** | **0.832** | **80.2%** | **71.3%** | **yes** |
| **Everyone 30+, later joiners** (838, 56 events, 7 years) | **10%** | **0.842** | **80.4%** | **73.8%** | **yes** |
| Everyone 30+, held-out families | 20% | 0.832 | 59.5% | 86.6% | no |
| Everyone 30+, later joiners | 20% | 0.842 | 50.0% | 88.9% | no |
| 40+ with raised sugar, held-out families (263, 56 events) | 20% | 0.763 | 82.1% (71–91) | 58.0% (51–64) | no |
| 40+ with raised sugar, later joiners (182, 28 events) | 20% | 0.679 | 60.7% (43–79) | 59.7% (52–68) | no |
| 40+ with raised sugar, average of 100 other family splits | 20% | 0.748 | 75.2% | 60.7% | 48 of 100 |

- **The earlier network does no better on the later joiners:** AUC 0.668, 64.3% / 62.3%. On the 100 splits it met both targets 64 times, against 48 for this model. The new model is chosen for its correct directions, fewer inputs and use for all adults, not for a better score at 20%.
- **How far to trust the later joiners:** they were never used for any choice and none is related to a training person. But there are only 28 events in the raised-sugar group, so the ranges are wide, and most were followed for less than 10 years, so events within 7 years were counted against a 10-year estimate.
- **The held-out families were used for the second time.** They had already tested the earlier network.
- **Risk estimates are close** (held-out families, estimated / observed): under 5%: 1.8% / 1.8%; 5–10%: 7.2% / 6.2%; 10–20%: 14.4% / 13.0%; 20–30%: 24.4% / 28.7%; 30% or more: 41.0% / 38.0%.
- **Small gain over the published Framingham score** (BMI version, untrained, ages 30–74): AUC 0.019 higher on held-out families (0.003 to 0.036) and 0.007 higher on later joiners (−0.014 to 0.028, so not clear).
- **This data is near its limit.** Logistic regression, Cox models, survival networks, monotone trees and averages of these, with 9 to 19 inputs, all stayed at an AUC of about 0.72 to 0.75 for the raised-sugar group and about 0.82 for everyone.
- **Steadier explanations:** 9 inputs need only 512 combinations for exact SHAP. With other random starts, risk moves 0.3 points and 99% of the top 3 inputs stay the same; with other families, 2.8 points and 85%.

| Held-out people, 30+ | People, events | AUC | At 10% (sensitivity / specificity) | At 20% |
|---|---|---|---|---|
| Men | 468, 56 | 0.800 | 86% / 57% | 71% / 79% |
| Women | 646, 55 | 0.861 | 75% / 81% | 47% / 92% |
| 30 to 49 | 680, 24 | 0.788 | 46% / 92% | 29% / 98% |
| 50 to 64 | 300, 53 | 0.740 | 85% / 42% | 58% / 77% |
| 65 and over | 134, 34 | 0.651 | 97% / 8% | 82% / 39% |
| Diabetes | 114, 36 | 0.688 | 100% / 15% | 94% / 36% |
| No diabetes | 1,000, 75 | 0.812 | 71% / 76% | 43% / 91% |

**Weaknesses to state:**

- **The totals hide age.** At 10% it flags nearly everyone aged 65 and over, and finds fewer than half of the events under 50.
- The 10% line is the app's moderate line, not the 20% "high risk" line of the requirement. The supervisor should agree to it before it is used as the target.
- One Iranian city, a wider outcome than the app's, and no check on Malaysian patients. The app does not ask for HDL.
- **How it was chosen:** 12 versions in the script and 102 tried before it, all compared on training families only. The tie rule was widened from about 0.002 to one standard error after training scores were seen. The narrower rule could have picked 11 inputs instead; the 11 and 13-input versions were scored afterwards and lead to the same conclusions on unseen people.
- Run: `scripts/tlgs_risk_model.py`, about 30 seconds. `--save` writes the weights only, no patients. The table of groups, the later-joiner score of the earlier network and the retraining test were separate checks.

### Tehran model against the app's current models, on the same people

**Recommendation: keep the app's models and report Tehran as a second study.** Each was tested on the other's population, unchanged. The Tehran model ranks people a little better in Tehran and no better in Framingham.

| AUC (10% line: sensitivity / specificity) | Tehran model, 9 inputs | App, logistic regression (default) | App, neural network |
|---|---|---|---|
| Tehran held-out families, ages 32–70 (997, 97 events) | **0.817** (77.3% / 71.3%) | 0.793 (58.8% / 83.6%) | 0.803 (67.0% / 79.9%) |
| Tehran later joiners, 7 years (753, 48 events) | 0.838 (79.2% / 74.6%) | 0.830 (50.0% / 87.8%) | 0.828 (56.2% / 84.8%) |
| Framingham third exam, ages 44–81 (2,026, 287 events) | 0.742 (91.3% / 34.0%) | 0.748 (81.5% / 53.1%) | 0.745 (83.3% / 49.4%) |
| The same, only people the app never trained on (595, 85 events) | 0.757 (91.8% / 34.1%) | 0.761 (83.5% / 52.4%) | 0.762 (88.2% / 49.2%) |

- **Only the first row shows a clear difference** from the logistic regression: 0.024 (95% interval 0.009 to 0.038). In Framingham it is −0.006 (−0.023 to 0.009).
- **At 20% no model meets both targets in any row.** The closest is the Tehran model on the 595: 69.4% / 72.4%.
- **Each model misjudges the other population's level of risk.** In Tehran the logistic regression estimates 7.5% on average against 9.7% observed. In Framingham the Tehran model estimates 17.1% against 14.2%.
- The Framingham rows use the app's outcome, from the third exam, the only one with HDL. Counting angina as well lowers every AUC by about 0.03 to 0.05 and changes no conclusion. Tehran does not record cigarettes per day, so smokers were given the Framingham median (20). A separate check, not part of a script.

## With blood sugar, 10 years, 20% cut-off: earlier Tehran network, people with raised blood sugar

**Update:** this network missed on people who joined the study later (64.3% / 62.3%, AUC 0.668, 182 people, 28 events, 7 years). Read the pass below as "on the limit".

**Who:** adults aged 40 and over with no earlier cardiovascular disease whose fasting glucose is 100 mg/dL or more, or who have diabetes. That is 1,339 people, 269 with an event within 10 years (20.1%); 519 have diabetes.
**Model:** the app's neural network settings, trained on Tehran. Inputs: 12 of the app's 14 (fasting glucose included; not cigarettes per day or previous stroke) plus HDL cholesterol.

| | AUC | Sensitivity (95% interval) | Specificity (95% interval) |
|---|---|---|---|
| Training families, five repeats (1,076 people) | 0.738 | 72.2% | 63.9% |
| **Held-out families, first and only use** (263 people) | 0.761 | **83.9%** (73–93), 47/56 | **62.3%** (56–69), 129/207 |
| Average of 100 other family splits | 0.746 | 74.6% | 63.4% |

- **How it was chosen:** raising the age limit gives more events but lower accuracy, so people were grouped by risk factor instead. 7 groups, 4 age limits, 2 input sets and 4 models (224 setups) were compared on training families only. This was the only one to meet both targets in all five repeats. Groups and rules were fixed before any score was seen. The 80 earlier Tehran setups had all missed.
- **Quote about 75% / 63%, not 83.9%.** The held-out group is small and easier than average: the published Framingham score also does better there (74.1%) than on the training families (63.3%).
- **A pass is likely, not certain:** 64 of the 100 other splits met both. Ignoring the 5 highest and 5 lowest of each, sensitivity ran from 67% to 83% and specificity from 57% to 70%.
- **Blood sugar earns its place here.** Without it the average falls to 70.5% / 63.4% and 40 of 100 splits meet both. Without glucose and diabetes: 68.8% / 59.6%, 14 of 100. Age and sex alone: 66.3% / 55.1%, 1 of 100.
- **Risk estimates are close overall:** average predicted 21.5%, observed 21.3%.

| Held-out people | Events found | People without an event correctly not flagged |
|---|---|---|
| Men | 24/26 | 52/91 |
| Women | 23/30 | 77/116 |
| Under 60 | 21/28 | 105/136 |
| 60 and over | 26/28 | 24/71 |
| Diabetes | 34/34 | 17/66 |
| No diabetes | 13/22 | 112/141 |

**Weaknesses to state:**

- It is not for the general population. People without raised blood sugar, or under 40, are outside it.
- It flags 83 of 100 people with diabetes, so it says little beyond "high risk" for them.
- The outcome is wider than the app's: it also counts unstable angina and coronary disease shown on an angiogram.
- Counting people lost before 10 years as having no event gives 83.9% / 60.0%, right at the limit.
- One Iranian city, so it needs checking on Malaysian patients. The app does not ask for HDL, so using it would need a new form field, retraining and a clinician's review.
- **The published Framingham score, untrained, misses in the same group** (ages 40–74, 1,307 people): AUC 0.732, 65.5% / 67.2%.
- Run: part 6 of `scripts/tlgs_experiment.py`, about 2 minutes. The 100 splits and the versions without glucose were a separate check.

## With urine glucose, 10 years, 20% cut-off: passes on NHEFS

NHEFS has one glucose measurement: a urine strip test, graded none, trace, light, medium, dark or very dark. **It is not blood sugar.** A strip mostly turns positive only when blood sugar is well above normal, so it misses mildly raised levels. The doctor must say whether it is acceptable.

Random forest, ages 45 and over, any CVD within 10 years, 683 held-out people (149 with an event):

| Inputs | AUC | Sensitivity (95% interval) | Specificity (95% interval) | Both met in 100 other splits |
|---|---|---|---|---|
| **12 current inputs + 3 habits + 7 symptoms or conditions + urine glucose** (main version) | 0.759 | **75.2%** (68–82), 112/149 | **65.5%** (61–70), 350/534 | 63 (average 74.8% / 61.6%) |
| 12 current inputs + urine glucose, no extra questions | 0.741 | 70.5% (63–78), 105/149 | 68.2% (64–72), 364/534 | 57 (average 71.6% / 62.5%) |

- **How it was chosen:** the same 18 combinations as the earlier 10-year test, now with urine glucose, on training people only. These two met both targets in all five repeats. The main version was named before the held-out check.
- **Not a fresh check:** the same held-out people had already been used for the versions without urine glucose.
- **The urine test itself adds nothing measurable.** Over the 100 other splits, the versions without it average 74.7% / 61.7% and 71.4% / 62.9%. Only 100 of 3,436 people had a positive test. The pass comes from the study, its wider outcome and the age range.
- **It leans on age:** it flags 167 of 184 people aged 65 and over. At ages 45–54 it finds 17 of 35 events with symptoms, and 10 of 35 without.
- The second version is the closest to the app's own form, but its margin is thin: one fewer event found would make it 69.8%.
- Run: part 7 of `scripts/nhefs_experiment.py`, see below. The 100 splits and the age figures were a separate check.

## The published Framingham score at its own 20% line

The 2008 score needs no training. It was scored on people aged up to 74, the range it was made for, for any CVD within 10 years as each study recorded it. It meets both targets on none of the studies. Training people only, except NHANES III and NHEFS.

| Study | Ages | AUC | Sensitivity | Specificity |
|---|---|---|---|---|
| Tehran | 30–74 | 0.817 | 49.4% | 87.6% |
| Tehran, closest | 50–74 | 0.709 | 63.2% | 66.0% |
| Framingham exam 3, with angina | 30–74 | 0.704 | 66.0% | 64.4% |
| Framingham exam 3, closest | 50–74 | 0.695 | 67.3% | 61.2% |
| SABRE | 40–74 | 0.724 | 50.0% | 79.6% |
| NHANES III, deaths only, everyone with glucose recorded | 30–74 | 0.816 | 58.6% (160/273) | 81.4% |
| NHEFS (BMI version, everyone) | 30–74 | 0.783 | 57.5% | 79.7% |

- The cholesterol version of the score is shown unless stated. The BMI version, which the app uses as a reference, was also tried on Tehran, Framingham and SABRE and missed too.
- The score uses diabetes yes/no, not a glucose value. These were separate checks, not part of a script.

## With blood sugar as an input

**Passes: longer follow-up on the app's own data.** Same people as the app (first Framingham exam), its inputs except previous stroke, 20% cut-off. Outcome: first heart attack, stroke, coronary death or angina. Held-out people:

| Model | Follow-up | AUC | Sensitivity (95% interval) | Specificity (95% interval) |
|---|---|---|---|---|
| **Logistic regression** | 18 years | 0.739 | **73.2%** (67–79), 134/183 | **63.0%** (59–67), 358/568 |
| Random forest | 17 years | 0.738 | 71.1% (64–78), 118/166 | 62.7% (59–67), 367/585 |

- Run: `.venv/bin/python scripts/framingham_followup_experiment.py --teaching data/raw/framingham_teaching.csv` (from `server-ml`).
- These were the only two of 16 choices that met both targets in all five training repeats. The held-out people had been used in an earlier check of follow-up lengths, so this is not a completely fresh test.
- Over 100 other random splits the 18-year model averaged 74.4% / 61.2% and met both in 64 (a separate check, not in the script).
- **It is not a 10-year risk.** The 10% and 20% bands were set for 10-year risk, so a clinician must agree that 20% means "high" over 18 years. At 10 years the same model finds 39% of events.
- **It leans on age (18 years):** ages 55 and over, 82/89 events found but 197 of 238 people flagged; ages 30–44, 15/34 events found and 42 of 243 flagged.

### At 10 years

**Framingham teaching file, 10-year risk, 20% cut-off:** 240 setups were compared on training people only (exams 1 to 3, ages 45 to 60 and over, with and without angina in the outcome, HDL, averages from earlier exams, three model types). None met both targets. The closest reached 66.4% / 60.2% (random forest, exam 3, ages 60+, with HDL) and 68.4% / 58.0% (random forest, ages 55+, with angina). Held-out people were not used. These were separate checks, not part of a script.

**Second round on the same file (24 December 2026), training people only.** About 1,500 more setups, some overlapping. None met both targets in all five repeats, so the held-out people were not used.

| What was changed | Closest result (sensitivity / specificity) |
|---|---|
| People with earlier angina included, with earlier angina as an input | 68.4% / 58.1% (angina counted as an event), 57.4% / 72.6% (the app's outcome) |
| Deaths from other causes treated as follow-up ending early, the app's outcome, ages 60+, exam 3 | **68.2% / 62.0%** (AUC 0.702, logistic regression and random forest averaged) |
| The same with Cox survival models and all model types averaged | 67.1% / 60.3% at ages 60+; 69.0% / 58.2% at 65+ (random forest) |

- Every model type gives an AUC of about 0.70 at ages 60 and over, so the limit is the data, not the model. Trying more setups on this file would only find a lucky one.
- Treating other deaths as ended follow-up gives a higher risk figure than the app's present definition and is known to overstate risk in older people. Whether the 2008 Framingham score was built this way was not confirmed.

**NHANES III (US, examined 1988–94, deaths to 2019), 10-year risk of death from heart disease or stroke, 20% cut-off:** looked like a pass in training, then failed.

| Logistic regression, the app's 13 inputs, ages 69+ | AUC | Sensitivity | Specificity |
|---|---|---|---|
| Training people, five repeats | – | 71.1% | 61.6% |
| **Held-out people, checked once** | 0.661 | **62.0%** (57/92) | **60.3%** (208/345) |
| Average of 100 other random splits | 0.701 | 69.7% | 61.8% |

- Ages 69+ was the only one of the compared age limits and models that met both targets in all five training repeats. Both were met in 35 of the 100 other splits.
- At ages 80 to 90 it flags 164 of 172 people. Age and sex alone do about as well (63.0% / 60.6%), and leaving glucose out changes little (64.1% / 59.4%).
- It records deaths only, so heart attacks and strokes that people survived are missing. No further tuning was done after the held-out check. These were separate checks, not part of a script; the CDC files are in `server-ml/data/raw/nhanes3/` (git-ignored, 322 MB).

**Data attached to published papers (25 December 2026), 20% cut-off, training people only.** Papers were searched for attached patient files with long follow-up. Three were tested. No age range met both targets. For Tehran and raised blood sugar, see above.

| Study | People and events | Blood sugar in the file | Closest result (sensitivity / specificity) |
|---|---|---|---|
| **Tehran Lipid and Glucose Study** (Iran, 30+) | 5,780 with a known 10-year outcome, 569 events (9.8%) | **Fasting glucose and 2-hour glucose** | 65.3% / 61.4% (ages 55+), 72.3% / 55.7% (ages 60+), both logistic regression |
| ARIC Carotid MRI group (US, 60 to 84) | 1,453 with the inputs recorded, about 18% with an event at 9 years | Diabetes yes/no only | 64.1% / 62.3% (9 years, ages 65+, neural network) |
| SABRE (UK, European and South Asian, 40 to 67) | 2,044, 277 events at 10 years (13.6%) | Diabetes yes/no only | 63.4% / 64.5% (ages 55+, neural network) |

- **Tehran is the best openly downloadable match so far:** 10 years, measured glucose, and 12 of the app's 14 inputs (cigarettes per day and previous stroke are missing). Its AUC is 0.816 for ages 30 and over, against 0.744 for the app's present model on its own data.
- **At the app's existing 10% line, Tehran meets both targets** in all five training repeats, for everyone aged 30 and over: 73.7% / 74.0% (logistic regression) and 76.7% / 71.3% (neural network). The improved model above confirmed this on held-out people and later joiners.
- At 20% it finds only 45% of events at ages 30 and over, because 9.8% of people have an event. Limiting it to older people raises that to 20% or more, but the AUC falls to about 0.67, since age does much of the work. Framingham, ARIC and SABRE show the same pattern.
- 80 Tehran setups were compared: 48 in the script, and 32 with family history, waist, triglycerides, kidney function, 2-hour glucose and education, which added nothing useful. The 224 risk-factor setups above came later.
- Tehran's outcome is wider than the app's: it also counts unstable angina and coronary disease shown on an angiogram. 464 people lost before 10 years are left out.
- Run: `.venv/bin/python scripts/tlgs_experiment.py --study data/raw/tlgs/pone.0167623.s003.dta` (from `server-ml`). The ARIC and SABRE checks are not part of a script.
- All three files are CC BY, so the papers must be credited. They are in `server-ml/data/raw/` (`tlgs`, `aric`, `sabre`; git-ignored). Also downloaded and not usable: Beijing (stroke only, inputs in categories) and Isfahan (500 people, no outcome).
- Copies of CHARLS data attached to other papers were not used, because CHARLS asks each user to register.

**Local and nearby studies, on request only:** REDISCOVER (Malaysia, UiTM) has 10 years and glucose, but 202 events in 5,688 people (3.6%); its published model has an AUC of 0.77. The Ragama Health Study (Sri Lanka) has 179 events in 2,596 people (6.9%). Both rates are far too low for a 20% cut-off, though REDISCOVER would suit a check on Malaysian patients.

**How much glucose adds in Framingham:** almost nothing to accuracy (AUC 0.7622 with it, 0.7619 without, 7,050 examinations). Diabetes is already an input. The case for it is clinical, not a better score.

| Dataset | Blood glucose | Next step |
|---|---|---|
| **Full Framingham data** (Original and Offspring cohorts) | Expected, since the app's file from the same study has it; not confirmed in the data dictionary | Supervisor requests it, see below |
| **Rancho Bernardo Study** | Fasting, first visit 1972–74 | Owner accepts the data use agreement and downloads the files once the site's certificate is fixed |
| **CHARLS** | Yes, 2011 blood file | Owner registers; the test is ready and already uses glucose. 9 years of follow-up at most, so not quite 10 |
| **ELSA** (England, 50+), wave 2 (2004–05) or wave 4 (2008–09) | HbA1c; fasting glucose only for people who fasted | Owner registers with the UK Data Service (study 5050), see below |
| HRS (US, 50+), 2006 or 2008 | HbA1c | 2,282 of 5,709 (40%) had an event over a median of 12.3 years. The blood file needs an extra agreement signed by the university |
| Cardiovascular Health Study, full ARIC, MESA | Not checked at the source | BioLINCC request with an ethics document |
| NHANES III | Yes | Fails for people with no earlier disease; passes when everyone aged 62+ is included, see the first section |
| Hong Kong diabetes cohort (Zenodo 4383385) | Fasting glucose and HbA1c | Not suitable: diabetes patients only, heart attack the only dated heart outcome, no blood pressure or smoking |
| Hong Kong blood pressure cohort (Zenodo 7543862) | Yes | Not suitable: no follow-up times, so no 10-year outcome can be built |
| Catalan diabetes cohorts (Zenodo 20333119, 20333321) | Yes | Papers only, no patient data to download |
| STULONG (Prague, 1,417 men aged 38–53) | Not confirmed | Not suitable: 16.4% had coronary disease in 10 years, but the Framingham score separated them only 63% of the time; men only |
| British Regional Heart Study (UK Data Service 9402) | Not checked | Secure access only |
| NHEFS | No, only a urine glucose strip test | Passes at 20% with the urine test, see above; cannot be used with blood sugar |

**Full Framingham data, from the BioLINCC pages.** Best match to the request: the same study as the app, with heart failure and leg artery disease recorded as well as heart attack and stroke. That wider outcome is the one that passed at 10 years on NHEFS. Whether it would pass here is an expectation, not a result.

- Original cohort: 5,209 people, first 32 exams, events to 2018. Offspring cohort: 5,124 people, 10 exams, events to 2021.
- Free. Needs full or expedited ethics approval (an exemption or waiver is not enough) and a supervisor as Principal Investigator with an institutional email. BioLINCC says requests may take as little as one week once the documents are in; ethics approval comes on top, so it is unlikely before the viva period starts on 4 January 2027.
- Some countries are barred by NIH rules; the list was not checked.

**ELSA, which the owner can request alone (no longer recommended at 20%, see the fifth round of 26 December 2026).** In a 2026 paper, 937 of 3,640 people (25.7%) without earlier disease developed heart disease or stroke over a median of 10.0 years from wave 4. That is enough events for the sensitivity target, but it is high for specificity (corrected 26 December 2026, see the next points).

- **Has:** age, sex, blood pressure, total and HDL cholesterol, HbA1c, smoking, height and weight, medicines, diabetes. Chest-pain questions were asked in at least one wave; which one is not confirmed. Similar symptoms helped on NHEFS.
- **Access:** free for most data. The standard licence files are open to registered users, including outside the UK, who first apply for a username. The time this takes is not stated.
- **Main doubt is accuracy.** About 0.71 AUC is enough for sensitivity alone; **about 0.79 is needed to pass specificity as well** (corrected 26 December 2026). The nearest published figures are 0.695 (ELSA people with chronic lung disease) and a C-index of 0.62 (few inputs), so a pass is unlikely.
- Events are self-reported and include any heart condition, so the outcome is wider than the app's.

**Rancho Bernardo, from the study's own pages as shown in search results (the pages could not be opened):** total cholesterol, blood pressure, height and weight at the first visit; smoking at most visits (first visit not confirmed); heart attack, stroke and surgery reported by participants from 1971 to 2018; causes of death by ICD-9 code; 51% aged 60 or over at the start. A 1983 check confirmed 72% of 173 reported heart attacks for which hospital records could be found. The 10-year event rate and blood pressure medicine at the first visit are not confirmed.
**Its terms:** research or teaching only, no commercial use, no attempt to identify people, no sharing with anyone who has not accepted the agreement, and the study must be acknowledged. Keep the files git-ignored and print totals only.

## Candidates

| Dataset | Follow-up and event rate | Access | View |
|---|---|---|---|
| **NHEFS** (US, NHANES I follow-up, baseline 1971–75, ages 25–74) | 1,529 first CVD events in 6,186 people over 21 years (24.7%); C-statistic 0.78 men, 0.83 women | Direct download from the CDC, no sign-up; statistical use only | Tested, see below. Passes at 10 years for any CVD at 45+ with extra questions |
| **CHARLS** (China, 45+, baseline 2011) | Heart disease or stroke: 17.9% at 7 years, 20.5% at 9 years (Huang); 21.2% by 2018 in another sample (Zhang); 1,760 of 6,822 (25.8%) over a median of 9 years in a third | Account and signed agreement; review takes about 3 working days ([FAQ](https://charls.pku.edu.cn/en/Faq/Frequently_Asked_Questions.htm), dated 2021). Cost and student terms not stated | Rate fits, accuracy uncertain: logistic regression AUC 0.746 with 24 inputs (Huang), but C-index only 0.63 with 5 inputs (Zhang). Self-reported, 9 years at most |
| **Rancho Bernardo Study** (California, ages 30–79, baseline 1972–74) | 6,726 people, 12 clinic visits; CVD events and causes of death recorded. 10-year rate not found | Free download after accepting a [data use agreement](https://knit.ucsd.edu/ranchobernardostudy/access/) | Most similar to Framingham of the untested ones. Its site had a security certificate fault on 24 December 2026, so the variable lists are not checked. Has blood glucose, see above |
| ELSA (England) and HRS (US) | 13.5% and 13.2% from 2012 to 2018; C-index 0.62 and 0.66. From ELSA wave 2, a preprint reports 1,270 of 5,506 (23.1%) with CVD (from a search summary, length not confirmed) | Registration | ELSA over 10 years: rate fits, accuracy uncertain, self-reported. See above |
| Sleep Heart Health Study (US, 40+) | About 18% over about 11 years (from a search summary, not confirmed) | Free request, up to 3 weeks | Borderline |
| Cardiovascular Health Study (US, 65+) | 25.9 events per 1,000 person-years; C-statistic 0.68–0.69 | BioLINCC: supervisor applies, ethics document needed | Borderline at 20%, see the sixth round of 26 December 2026 |
| MESA (US, 45–84) | About 6% over 10 years | BioLINCC | Rate too low |
| Western Collaborative Group Study (US men, 39–59) | 257 of 3,154 (8.1%) over 8.5 years | Open, in R packages | Rate too low, men only |
| UAE cohort (977 at-risk adults) | 12.7 major CVD events per 1,000 person-years | Patient file attached to the paper (an earlier version of this table wrongly said there was none) | Not tested yet, see "Search on 26 December 2026" |

**Open repositories:** on 24 December 2026 the shared index of research datasets (DataCite, 1,437 matching records from Zenodo, Dryad, figshare, Mendeley, Dataverse and others) and the search pages of Dryad, Dataverse and figshare were searched directly. Apart from copies of Framingham, no record described a downloadable general-population cohort with blood sugar, heart attack and stroke outcomes and 10 years of follow-up. Records were screened by title and description, not opened one by one.

**Kaggle:** every long-term follow-up dataset found is a copy of the Framingham data already in use. The 70,000-patient "Cardiovascular Disease" file records disease at the time of the examination, with no follow-up and no stated source, so it cannot support a 10-year risk.

## Result that meets the target at 10 years

Random forest with the app's own settings, NHEFS, ages 45 and over, 20% cut-off. Outcome: any CVD within 10 years (heart attack, angina or other coronary disease, stroke, TIA, heart failure, leg artery disease).

| Inputs | AUC | Sensitivity (95% interval) | Specificity (95% interval) |
|---|---|---|---|
| 12 current inputs + 3 habits | 0.742 | 71.1% (64–79), 106/149 | 67.8% (64–72), 362/534 |
| **12 current inputs + 3 habits + 7 symptoms or conditions** | 0.760 | **73.2%** (66–80), 109/149 | **66.3%** (62–70), 354/534 |

- **Habits:** past smoking, little exercise, inactive day. **Symptoms or conditions:** breathless when hurrying, chest discomfort, severe chest pain for half an hour, leg pain when walking, temporary speech trouble or weakness, kidney disease, water pills.
- **How it was chosen:** 18 combinations of age, inputs and model were compared on training people only, five times each. These two met both targets all five times, and both were then checked on the held-out people. The version with symptoms was named the main one beforehand.
- **Not a lucky split:** over 100 other random splits it averaged 75.1% and 61.8% and met both targets in 74. The habits-only version averaged 72.7% and 62.6% and met both in 68. (The 100 splits and the age table were a separate check, not part of the script.)
- **Risk estimates:** average predicted 19.9%, observed 21.8%. People predicted 20–30% had events in 30.9% of cases, so it is somewhat low there.

**Weaknesses to state:**

| Age | Events found | People without an event correctly not flagged | Flagged |
|---|---|---|---|
| 45–54 | 14/35 | 220/259 | 53/294 |
| 55–64 | 23/37 | 121/168 | 70/205 |
| 65+ | 72/77 | 13/107 | 166/184 |

- It flags 90% of people aged 65 and over. Age and sex alone reach 67.1% and 67.2% (AUC 0.704).
- The target was met by changing the outcome, the age range and the inputs, not by a better model of the same outcome. For the app's outcome (heart attack, coronary death or stroke), sensitivity at 20% is still about 35%.
- Symptoms such as chest pain may partly pick up heart disease that is already there.
- The app does not ask these questions, and NHEFS has no blood glucose. Using this model would need new form fields, retraining and a clinician's review.

## Other NHEFS results

6,197 people had no earlier CVD and all inputs recorded; 1,553 had a CVD event by 1992. The published study had 6,186 people and 1,529 events, so the files are being read correctly. Logistic regression, 20% cut-off, held-out people:

| Outcome and follow-up | Ages | AUC | Sensitivity | Specificity | Both met |
|---|---|---|---|---|---|
| Service's outcome (MI, coronary death, stroke), 10 years | 25+ | 0.816 | 34.8% | 93.4% | No |
| Service's outcome plus angina and other coronary disease, 15 years | 25+ | 0.808 | 75.1% | 73.5% | Yes |
| Any CVD (also heart failure, TIA, leg artery disease), 12 years | 35+ | 0.763 | 70.9% | 68.9% | Yes, narrowly |
| **Any CVD, 15 years** | 25+ | 0.827 | **81.7%** (205/251) | **70.0%** (602/860) | Yes |

- Outcomes, follow-up times and ages were compared on training people only (48 combinations). Seven met both targets there and five of those also did on held-out people, including the two 17-year versions not shown.
- **With the current inputs only, no 10-year version passed.** The closest was any CVD at ages 45+, on training people: random forest 394/563 (69.98%) and 64.4%, logistic regression 69.3% and 65.5%. It was not taken to the held-out people.
- **The published 2008 Framingham score fails too.** On 5,075 people aged 30 to 74, for the 10-year any-CVD outcome it was made for: AUC 0.783, sensitivity 57.5%, specificity 79.7%.

**Why the 15-year pass is weaker than it looks:** it depends on age.

| Age | Events found | People without an event correctly not flagged | Flagged |
|---|---|---|---|
| 25–44 | 3/31 | 408/414 | 9/445 |
| 45–59 | 69/87 | 193/320 | 196/407 |
| 60+ | 133/133 | 1/126 | 258/259 |

The 20% line is a 10-year risk level. A 15-year model would need its own wording and a clinician's agreement.

**Current models, unchanged, on NHEFS** (5,782 people, service's outcome, 10 years, 7.1% had an event): logistic regression AUC 0.809, sensitivity 47.1%, specificity 89.1%, average predicted risk 8.9%. This is a check on people from a different study. The wider age range (25–77) helps the AUC, so it should not be compared directly with 0.744.

**Limits:** US adults examined in 1971–75; blood glucose was not measured; many reported hospital stays have no record, so some events are missing; people not followed long enough (415 of 6,197 at 10 years, 660 at 15) are left out, which slightly raises the event rate; survey weights are not used.

**To repeat it**, put the CDC files in `server-ml/data/raw/nhefs/` (git-ignored, 134 MB) and run from `server-ml`:

```bash
.venv/bin/python scripts/nhefs_experiment.py --folder data/raw/nhefs
```

The files are under `https://wwwn.cdc.gov/Nchs/data/nhefs/` (`n92vitl.txt`, `n82hcfs.txt`, `n86hcfs.txt`, `n87hcfs.txt`, `n92hcfs.txt`) and `https://wwwn.cdc.gov/Nchs/data/nhanes1/` (`DU4081.txt`, `DU4091.txt`, `DU4111.txt`, `DU4233.txt`, `DU4800.txt`). Keep the `nhefs/` and `nhanes1/` folder names. Statistical use only; never try to identify anyone.

## Running the CHARLS test

**Status, 25 December 2026: not run.** The owner downloaded wave 6 (`CHARLS-W6-2023`, version 20261110). It is genuine and undamaged, but cannot be used alone:

- It has no blood pressure, cholesterol, glucose, weight or height values, and no 2011 exam. Without starting measurements there is nothing to predict from.
- Its health file covers 2,003 people, nearly all interviewed in 2023, although the sample file lists 19,037. So it is also a poor source of outcomes. The 2020 file below is still the one to use.
- It does record the year heart disease or stroke was diagnosed, so with the 2011 files it could give a small check at exactly 10 years. Its column names differ from 2020 (for example `da011_7_`), so the script would need changing first.

Still needed: the three files in step 2.

1. Read the FAQ and register at <https://charls.charlsdata.com/users/sign_up/agreement/en.html>. Check that the terms allow student project use.
2. Download three Stata files into `server-ml/data/raw/charls/` (git-ignored; do not share or commit them):
   - `H_CHARLS_D_Data.dta`: Harmonized CHARLS, version D
   - `Blood_20140429.dta`: 2011 blood data
   - `Health_Status_and_Functioning.dta`: from the 2020 (wave 5) release, not an earlier wave
3. From `server-ml`, run:

```bash
.venv/bin/python scripts/charls_experiment.py --harmonized data/raw/charls/H_CHARLS_D_Data.dta --blood data/raw/charls/Blood_20140429.dta --wave5 data/raw/charls/Health_Status_and_Functioning.dta
```

The script reports sensitivity and specificity at 20% for new models trained on CHARLS (cross-validated, then on held-out people) and for the current models unchanged. It saves nothing. It has only been run on made-up files; if a real column name differs, it stops and names the column. The `da002_7_`-style names in the 2020 file are the least certain: they come from a published paper and the questionnaire, not a codebook.

**Limits to state in the report:** the outcome is self-reported and includes any heart problem, follow-up is 7 or 9 years, and people not seen at the last interview (including those who died) are left out.

## Sources

- Tehran Lipid and Glucose Study: [Sardarinia 2016](https://doi.org/10.1371/journal.pone.0167623), S3 File
- ARIC: [Oyenuga 2018](https://doi.org/10.1371/journal.pone.0205310), S1 to S3 Files. SABRE: [Eriksen 2015](https://doi.org/10.1371/journal.pone.0117364), S1 Data
- Not usable: Beijing [Wang 2016](https://doi.org/10.1371/journal.pone.0160967), Isfahan [figshare 5480224](https://doi.org/10.6084/m9.figshare.5480224)
- On request: REDISCOVER [Malaysian model, 2025](https://doi.org/10.1371/journal.pone.0323949), Ragama [Sri Lankan model, 2024](https://doi.org/10.1371/journal.pone.0309843) (figures from a search summary; check against the paper before citing)
- Rancho Bernardo Study: [archive](https://knit.ucsd.edu/ranchobernardostudy/), [atlas entry](https://atlaslongitudinaldatasets.ac.uk/datasets/rbs)
- Malaysian check of the Framingham score (12,573 people, AUC 0.750, risk overestimated): [Kasim 2023](https://doi.org/10.1016/j.lanwpc.2023.100742); the data are not known to be available
- Published 2008 Framingham score: [women](https://www.msdmanuals.com/medical-calculators/Framingham08_F-en.htm), [men](https://www.msdmanuals.com/medical-calculators/Framingham08_M-en.htm) (coefficients checked against these calculators)
- Full Framingham data: [Original cohort](https://biolincc.nhlbi.nih.gov/studies/framcohort/), [Offspring cohort](https://biolincc.nhlbi.nih.gov/studies/framoffspring/)
- NHANES III: [CDC files](https://wwwn.cdc.gov/nchs/nhanes/nhanes3/Default.aspx), [Zhang 2017](https://doi.org/10.1371/journal.pone.0175822)
- Hong Kong cohorts: [Zenodo 4383385](https://zenodo.org/records/4383385), [Zenodo 7543862](https://zenodo.org/records/7543862) (column names read only). Catalan papers: [Zenodo 20333119](https://zenodo.org/records/20333119), [Zenodo 20333321](https://zenodo.org/records/20333321)
- Rancho Bernardo details: [laboratory measures](https://knit.ucsd.edu/ranchobernardostudy/laboratory-measures/), [cardiovascular disease](https://knit.ucsd.edu/ranchobernardostudy/cardiovascular-disease/), [data use agreement](https://knit.ucsd.edu/ranchobernardostudy/data-use-agreement/)
- NHEFS: [CDC files](https://wwwn.cdc.gov/Nchs/Nhanes/Nhefs/Default.aspx), [data user agreement](https://www.cdc.gov/nchs/policy/data-user-agreement.html), [Gaziano 2008](https://pmc.ncbi.nlm.nih.gov/articles/PMC2864150) (figures from a search summary; check against the paper before citing)
- CHARLS: [Huang 2025](https://doi.org/10.1186/s12889-025-21609-7), [codebook](https://charls.pku.edu.cn/wenjian/Codebook.pdf), [2011 blood guide](https://charls.charlsdata.com/Public/ashelf/public/uploads/document/2011-charls-wave1/application/blood_user_guide_en_20140429.pdf), [2020 questionnaire](https://charls.charlsdata.com/Public/ashelf/public/uploads/document/2020-charls-wave5/application/CHARLS_2020_Questionnaire_Chinese.pdf)
- ELSA: [access page](https://www.elsa-project.ac.uk/accessing-elsa-data), [UK Data Service registration](https://www.ukdataservice.ac.uk/get-data/how-to-access/registration), [nurse data guide](https://www.ucl.ac.uk/population-health-sciences/sites/population_health_sciences/files/5050_elsa_waves_2-4-6-8-9_nurse_data_user_guide.pdf), [chronic lung disease model](https://pubmed.ncbi.nlm.nih.gov/42272705/)
- Event counts in CHARLS, ELSA and HRS: [HbA1c and blood pressure index, 2026](https://www.frontiersin.org/journals/endocrinology/articles/10.3389/fendo.2026.1718936/full)
- HRS: [sensitive health data](https://hrsdata.isr.umich.edu/data-products/sensitive-health)
- STULONG: [Reissigová 2007](https://pubmed.ncbi.nlm.nih.gov/17224979/), [Boudík 2006](https://pubmed.ncbi.nlm.nih.gov/16755990/)
- Counting deaths from other causes: [competing risks primer](https://www.ahajournals.org/doi/10.1161/circulationaha.115.017719)
- CHARLS, ELSA and HRS: [Zhang 2025](https://www.frontiersin.org/journals/endocrinology/articles/10.3389/fendo.2025.1653328/full)
- Others: [Sleep Heart Health Study](https://sleepdata.org/datasets/shhs), [Cardiovascular Health Study](https://www.ahajournals.org/doi/10.1161/JAHA.119.016003), [MESA](https://pubmed.ncbi.nlm.nih.gov/40424675/), [Western Collaborative Group Study](https://pubmed.ncbi.nlm.nih.gov/1173896/), [UAE cohort](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC6580495/), [Kaggle 70,000-patient file](https://api.openml.org/d/45547)
