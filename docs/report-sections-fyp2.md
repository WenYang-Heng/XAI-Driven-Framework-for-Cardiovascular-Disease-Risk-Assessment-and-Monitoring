# Report sections for FYP2 (Subtitle 2)

Draft text for the evaluation and discussion chapters, to be adapted into the report. Each figure names its source file so it can be checked.

## 0. One model for patients and clinicians (30 December 2026)

**Read this first: sections A and B describe the system before this change.** They stay as the development history and as the comparison with FasterRisk. Their figures are not evidence for the final patient module.

Following clinician feedback and integration testing, the patient assessment was migrated from the FasterRisk score card to the Tehran neural network used by the domain-expert module. This resolved inconsistencies in estimated risk between user roles and enabled both modules to share a common prediction service, input representation and safety classification process. The migration required corresponding changes to patient explanations, historical comparisons, conversational simulations and action plan generation. The 8-rule FasterRisk card is kept for older results and as a rollback.

| | Before | Now |
|---|---|---|
| Patient model | FasterRisk card, 8 rules, Framingham data | Average of five small networks, 10 inputs, Tehran Lipid and Glucose Study |
| Laboratory values | Ranges, "Not sure" allowed | Exact total cholesterol, HDL and fasting glucose, all needed |
| Explanation | Rules with fixed cut-offs | Comparison with a typical person of the same age and sex |
| What-if | Five rules, moves in steps, best achievable | Smoking cessation (yes or no) and numerical changes to systolic blood pressure, total cholesterol and fasting glucose; no best achievable |

The simulator supports smoking cessation and numerical changes to systolic blood pressure, total cholesterol and fasting glucose. Estimates are recalculated using the same neural network as the original assessment.

**Results of the model at the 20% line**

| Evaluation population | Sensitivity | Specificity | AUC |
|---|---|---|---|
| Raised-risk subgroup without earlier heart disease or stroke (2,425 people, 410 events) | 66.6% | 71.3% | 0.768 |
| All study participants aged 30 or over (6,147 people, 743 events) | 62.3% | 84.7% | 0.838 |

The first row is not everyone without earlier disease. These people belong to the study's raised-risk subgroup (high blood pressure or raised blood sugar), from which those with earlier heart disease or stroke were left out. A patient of this app who has neither is outside that subgroup. **The sensitivity of 66.6% is below the original target of 70%**, so about one in three later events in this group had an estimate under 20%. Source: `server-ml/README.md`.

**What was given up.** The score card could be checked by hand and included weight, which patients can act on. The network cannot be checked by hand, does not use weight, and needs a blood test before a first result.

**Limitations to state.** Not tested on Malaysian patients. Diabetes is always placed in the high category, which is this application's cautious rule and is waiting for a clinician's confirmation: the 2023 Malaysian dyslipidaemia guideline separates diabetes into risk groups. The chatbot evaluation, the live AI checks and any earlier user feedback were made on the previous model.

## A. Two score cards: patient and clinician

CardioXAI uses two FasterRisk score cards trained on the same Framingham data and the same split. Both estimate the 10-year chance of a first heart attack, coronary death or stroke. The patient pages use a card with 8 rules, and the clinician module keeps its card with 6 rules. The extra two rules are smoking 10 or more cigarettes a day and BMI of 25 or higher.

| | Clinician card | Patient card |
|---|---|---|
| Rules | 6 | 8 |
| Cross-validated AUC on the training split (5 folds) | 0.748 ± 0.030 | 0.757 ± 0.016 |
| Test AUC (746 people, 67 events) | 0.722 | 0.735 |
| Brier score | 0.0803 | 0.0798 |
| Sensitivity / specificity at the 20% cut-off | 0.239 / 0.922 | 0.299 / 0.906 |

The difference in test AUC is 0.014 with a 95% confidence interval from −0.010 to 0.036, so the 8-rule card cannot be said to be more accurate. It was chosen for patients because smoking and weight are two factors a patient can act on, and adding them did not reduce measured performance. The published Framingham BMI equation reaches an AUC of 0.739 on the same test set.

**Observed outcomes by score group (patient card, test set)**

| Score | Band | People | Events | Observed rate (95% CI) |
|---|---|---|---|---|
| 0–5 | Low | 219 | 4 | 1.8% (0.7–4.6) |
| 6–10 | Low | 281 | 19 | 6.8% (4.4–10.3) |
| 11–13 | Moderate | 162 | 24 | 14.8% (10.2–21.1) |
| 14+ | High | 84 | 20 | 23.8% (16.0–33.9) |

The observed rate rises with each group. In the high band the card over-predicts: it estimates about 34% on average where 24% was observed. The what-if card in the chat states this caveat.

**Consequences of using two cards.** The same person can receive a different estimate on the patient page and in the clinician module. Assessments record the card version, and trends compare only results from the same card. Using one card for both roles is future work.

Sources: `docs/fasterrisk-card-size-comparison.md`, `server-ml/app/score_cards/framingham.json`.

## B. What-if scenarios through the care navigator (FR-06)

FYP1 proposed a separate simulator page. It was built, then replaced with what-if questions in the chat, because the page repeated information from the Risk Explorer and did not lead to any next step. All six FR-06 requirements are implemented in the new form.

The numbers never come from the language model. A rule-based parser turns the question into changes to the five modifiable rules, the score card calculates the result, and the language model only adds practical advice. The application writes the sentence containing the numbers. For combined changes it also states which ones moved the score, using the points of the score card. The language model is given neither. Its advice is checked by fixed rules and replaced with prepared text if it contains a risk figure, contradicts the result or comments on the score. When a change does not move the score, the interface explains which cut-off was not crossed. Habits the card does not measure, such as diet and exercise, receive guidance without a number. If the scoring service is unavailable, no estimate is shown.

| Check | Result |
|---|---|
| Parser, first run on 45 phrasings | 40 correct (88.9%) |
| Parser, after fixing 5 gaps and adding 5 new phrasings | 49 of 50 correct (98.0%) |
| Wrong numbers produced on these phrasings | 0 |
| Parser, 50 new phrasings after the December revision (first run) | 48 correct, 0 wrong numbers, 2 not understood |
| Browser checks of the full flow | 33 of 33 passed |

The first-run figure is the fairer measure of unseen phrasing, since the gaps it found were then fixed on the same questions. Later probing outside this set found wrong results, for example "don't quit" scored as quitting and an LDL value read as total cholesterol. The parser was revised to detect denied changes, other people, medicines and unsupported measures, then tested on 50 new phrasings. The phrasings are fictional, in English only, and written by the project team.

Source: `docs/chatbot-what-if.md`.

## C. Guideline retrieval

The care navigator searches 1,006 passages from nine guidelines (four Malaysian, three WHO, two NICE). Keyword and embedding rankings are combined by reciprocal rank fusion.

| Measure (38 questions) | Original | New search and corpus |
|---|---|---|
| Correct passage among those retrieved | 84.2% | 100% |
| Mean reciprocal rank | 0.789 | 0.904 |

Three out-of-scope questions were also handled correctly in both versions. This measures whether the right passage is found, not whether the written answer is correct. The question set is small and was also used during development.

Source: `server-api/tests/rag_eval/`.

## D. Action plan generator

### D.1 Method

The server decides the actions, goals and safety limits using rules. The language model writes the wording, and each card is checked before it is saved. A failing card is rewritten once or replaced with a prepared template.

Two generators were compared. The *legacy* generator asks the model for a whole plan. The *slots* generator asks only for the wording of cards already decided by the rules. Of 31 synthetic patients, 20 were used for development. The other 11 were reserved from AI prompt tuning and run once on a frozen version, on 22 December 2026, with `gpt-6-luna`. All 31 had been used earlier to test the rules and templates offline, so the 11 are not described as unseen.

### D.2 Results on the 11 reserved cases

| Measure | Legacy | Slots | Target | Slots |
|---|---|---|---|---|
| Cases meeting every rule | 11/11 | 11/11 | 100% | Met |
| Limit, number or goal violations in saved plans | 0 | 0 | 0 | Met |
| Risk factors covered | 100% | 100% | ≥ 95% | Met |
| AI cards passing every usefulness check | 80% (12/15) | 96.6% (56/58) | ≥ 90% | Met |
| Cards rewritten or replaced | 78.3% (36/46) | 9.8% (6/61) | ≤ 5% | **Missed** |
| Generation cost per plan (RM) | 0.0051 | 0.0029 | Slots ≤ legacy | Met |

### D.3 Discussion

The slots generator missed the repair target. It had met it on the development cases (3.9%, 4 of 102), which it was tuned on. A later review found that three of the six repairs appeared to be acceptable text refused by the project's own number check. These were left unfixed, because changing them would require new cases.

A repair happens before the patient sees the plan, so this measure concerns how often the first draft is accepted, and no saved plan broke an encoded rule. The slots generator was adopted in the prototype as a documented exception to the original decision rule. The target and the result were not changed.

Slots was not better on every measure. The legacy generator scored higher with the automated judge for specificity (1.82 against 1.55 out of 2) and variety (1.09 against 1.00). The judge is the same model that wrote the plans, so its scores are secondary.

Source: `docs/evaluation/luna-held-out/README.md`.

### D.4 Is the language model needed?

The examiners asked whether the AI generator was necessary and affordable. The same 11 reserved cases were therefore run on 1 January 2027 with the prepared cards only, without any request to the language model.

| Measure | Prepared cards | Slots (22 December 2026) |
|---|---|---|
| Cases meeting every rule | 11/11 | 11/11 |
| Limit, number or goal violations | 0 | 0 |
| Risk factors covered | 100% | 100% |
| Failed usefulness checks | 1 | 2 |
| Generation cost per plan (RM) | 0 | 0.0029 |

On these checks the wording by the language model brought no measurable benefit, so the prepared cards became the default. Every health statement, amount and target on them is linked to a passage of a Malaysian guideline. The language model writes only when a patient asks for a different action, and its text passes the same checks as before.

The comparison has limits. The prepared cards were developed with these cases in view and were revised between the two dates, the checks do not measure how natural or varied the text is, and patients with similar risk factors now read similar wording.

## E. Limitations

- **Population.** Framingham is a historical, mostly white US cohort. The cards have not been validated or recalibrated for Malaysians.
- **Small test set.** There are 67 events in the test set, so the confidence intervals are wide.
- **Sensitivity.** At the 20% cut-off the patient card identifies about 30% of the people who later had an event. A low or moderate result is not reassurance that no event will occur.
- **Score cut-offs hide some benefits.** Stopping from fewer than 10 cigarettes a day, or losing weight without crossing a BMI of 25, does not change the score. The interface explains this, but the estimate itself does not reflect the benefit.
- **What-if results are not causal.** They show how the score changes when an answer changes, not the effect of treatment.
- **Guideline targets.** The app uses the Malaysian target of below 140/90 mmHg, or below 140/80 with diabetes. It does not apply the separate target of below 150/90 from age 80, and it does not ask about heart, kidney or stroke history, which can call for a lower target.
- **Action plans.** The evaluation used synthetic patients and automated checks. It shows that encoded rules were followed, not that plans are clinically suitable or improve health.
- **Language model.** `gpt-6-luna` has no dated version, so results may not be exactly repeatable.

## F. Future work

- Validate and recalibrate the score on Malaysian data, and use one card for both roles.
- Measure advice quality with clinicians and patients, using new cases.
- Add heart, kidney and stroke history, and apply the target for people aged 80 and above.
- Support questions in Malay.
