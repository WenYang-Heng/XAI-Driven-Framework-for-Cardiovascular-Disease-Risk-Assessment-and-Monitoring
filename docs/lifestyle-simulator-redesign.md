# Lifestyle simulator redesign (stage 3)

Status: Option A (strict dataset-only). Backend (checkpoints 1–3) and tests/eval (checkpoint 5) done and still in use. **The UI (checkpoint 4, the What-If Simulator page) is superseded** by what-if questions in the chatbot (`chatbot-what-if.md`, stage 3b) and was removed on 2026-12-13; the backend scoring engine (`simulator.py`, `simulation_safety.py`, `/api/patient-assessments/simulate`) is unchanged and now serves the chat and the Risk Explorer best achievable. CPG `VERIFY` items and the report section outstanding. Requirements FR-06-01 to FR-06-06. Card evidence: `fasterrisk-card-size-comparison.md`.

## Scope

- The 8-rule FasterRisk card (10-year CVD outcome) is used on **patient pages only**: Risk Explorer and the Lifestyle Simulator.
- The clinician view keeps the 6-rule card (`data/models/fasterrisk.pkl`, `CARD_SIZE = 6`). It is a separate team module and is not changed.
- The 8-rule card replaces the old patient card `server-ml/app/score_cards/framingham.json` (old TenYearCHD outcome), so the clinician artifact is untouched.
- Dataset-only boundary: interactive controls cover only the 5 modifiable card rules. Habits the dataset does not measure (diet, salt, alcohol, exercise, sleep, stress) are guidance cards with no effect on any number, including BP.
- The Kaggle patient model is removed: `non_domain_dataset.py`, `non_domain_model.py`, `/predict/non-domain*`, the tune script, `NON_DOMAIN_MODEL.md`, and the `ml_client` simulate call.

## Card

| Rule | Points | Modifiable |
|---|---|---|
| Male | +3 | no |
| Age 50 or older | +4 | no |
| Diagnosed with hypertension | +3 | no (the card counts the diagnosis, not control) |
| Smokes 10+ cigarettes a day | +2 | yes (quit only) |
| Total cholesterol ≥ 200 mg/dL | +2 | yes |
| Diastolic BP ≥ 100 mmHg | +3 | yes |
| BMI ≥ 25 | +2 | yes |
| Glucose ≥ 126 mg/dL | +5 | yes; with a doctor if diabetes is diagnosed |

Intercept −18, multiplier 3.511, score 0–24. Bands from the 10% and 20% cut-offs: low 0–10, moderate 11–13, high 14+. Score groups for the observed-rate table must be re-derived (the 6-rule groups are not monotonic on this card). Re-measure all numbers on the saved card.

Glucose: confirmed casual serum glucose (NHLBI BioLINCC Framingham Teaching Dataset Documentation, p.3). Label it "blood sugar", not "fasting glucose", and keep the limitation stated.

## Backend

- server-ml scores the card. A simulate endpoint takes the baseline and scenario feature values and returns, per scenario, the points per rule, the total, the risk and the band. server-api maps intake answers to card inputs and adds safety warnings and ranking. No indirect BP shifts and no effect-overlap logic. No model logic in server-api.
- No screening-formula fallback: if server-ml is down, return an error instead of a number from a different model. The fallback (`patient_risk.predict_patient_risk`) is also used when saving an assessment, so removing it means assessments cannot be saved while server-ml is down.
- Intake → card inputs: diastolic BP (exact only; the intake form defines no diastolic range for BP categories, so a category never counts as 100+ and is not reported missing; unknown BP is reported missing), total cholesterol (exact or category), BMI (height + weight, or weight category), cigarettes bucket (`10_or_more`), hypertension diagnosis, glucose from category or diabetes history.
- Response: `baseline_risk`, `scenario_risk`, `best_achievable_risk` (all modifiable points removed), `delta_pp` (percentage points), per-rule points before and after.
- Best achievable: the blood sugar rule counts as removable even with diagnosed diabetes, labelled "with your doctor" (decided 2026-12-13).
- Small-crossing flag when a rule flips on a small change (for example BMI 25.1 → 24.9, diastolic 101 → 99).
- Ranking ("where to start"): by points removed. Ties (four rules worth 2 points) broken by distance to the cutoff, then by a fixed order.
- Every safety warning carries the factor key (already true for factor-specific warnings).
- History: stored assessments record the scoring method. Old ones came from the old patient card (6 rules, 10-year CHD outcome; not the clinician's 6-rule card); label them or show them apart so the trend chart does not mix cards.

## UI (superseded)

> Superseded 2026-12-13 by `chatbot-what-if.md`: the simulator page below was built (checkpoint 4, browser-checked) and then removed. What carried over: best achievable (Risk Explorer card and chat), "where to start" ranking, safety warnings, small-crossing notes and the high-band caveat (chat what-if card), Compare (in-chat Pin & Compare, up to 3), and the guidance cards with `targets.ts` (Action Plan, "How to reach your targets", still not scored; salt substitutes blocked; `VERIFY` on < 140/90 kept). The design below is kept as a record.


- **Risk hero (sticky):** current vs simulated risk, band, change in percentage points, best achievable marker (sub-label "includes blood sugar and stage 2 BP targets reached with your doctor" where relevant); calibration caveat for the high band (the card over-predicts there: about 34% predicted vs 24% observed on the test set); educational disclaimer.
- **Fixed factors:** sex, age 50+, diagnosed hypertension in a locked, muted summary. Copy: controlling blood pressure still lowers real-world risk even though the diagnosis line stays on the card.
- **Layer 1, interactive (the 5 modifiable rules only):**
  - Smoking: quit / keep only, no progress bar.
  - Weight: goal BMI < 23 (Malaysian); BMI 25 shown as the score milestone. Weight changes BMI only, not BP.
  - Diastolic BP: goal from the general CPG target, or < 140/80 with diabetes, with "your doctor may set a lower one"; diastolic 100 shown as the score milestone. Stage 2 BP preset says "with your doctor".
  - Cholesterol: continuous track for exact values, steps for categories.
  - Blood sugar: intake categories; with diagnosed diabetes, "manage with your doctor" instead of a control.
  - Note shown when the backend flags a small crossing.
- **Layer 2, "How to reach your targets" (guidance only, no effect on any number):** Malaysian Hypertension CPG 2018 tips: weight loss −4.5/3.2 mmHg per 4 kg (p.39); healthy eating −4.26/2.38 mmHg on average, up to −11/6 in hypertension (p.40); salt < 5 g/day, −7.8/2.7 mmHg in Asians (section 4.2, verify in PDF; no salt substitutes); alcohol −3.3/2 mmHg (p.40); physical activity 150 min/week; sleep; stress; mQuit for smokers. Label: "Evidence-based guidance to help reach your BP and BMI goals, not scored by this model."
- **Safety warnings** inline on the factor card, summary badge in the header.
- **Kept:** "where to start" pathway (with the tie-break) and the Compare view (up to 6 scenarios in the browser).

## BP target for the diastolic track

The intake collects age and diabetes but not heart disease, kidney disease or other high-risk conditions. Targets that can be chosen from the intake:

| Patient | Target | Source |
|---|---|---|
| Diabetes | < 140/80; < 130/80 if younger or higher risk | CPG p.62 (verified in the index) |
| General | < 140/90 | verify in PDF |
| Age 80+ | < 150/90 | verify in PDF |

Heart disease, previous stroke and kidney disease targets (< 130/80) need a new intake question (future work); until then, show the general target with "your doctor may set a lower one".

## To verify before use (not found in the indexed CPG text)

- Salt reduction −7.8/2.7 mmHg in Asians (section 4.2 is missing from the index).
- General < 140/90 and age 80+ < 150/90 targets.
- Petal-X (SCORE2 visual counselling) trial, if cited in the report.

Glucose type is no longer open (casual, see Card).

## Out of scope (future work)

- 8-rule card in the clinician module (cross-role parity).
- Heart disease / stroke / kidney disease intake questions to select the < 130/80 target.
- Doctor discussion summary export.
- Petal-style factor graphic, animations, cumulative waterfall chart.

## Known effects of this scope

- Clinicians (6-rule card) and patients (8-rule card) can see different estimates for the same person. Any clinician screen that shows a patient-side estimate should label it as the patient score.
- Action plans read the patient's estimate: re-run the offline action-plan eval after the switch.

## Verification

- Same patient, same number: Risk Explorer = simulator baseline. Error state when server-ml is down; old-card records kept apart in the trend chart.
- Each lever removes exactly its points; fixed factors cannot change; small crossings flagged; ties ranked as specified.
- Category inputs (cholesterol, BP, blood sugar), diabetes and stage 2 BP wording, guidance cards change no number.
- server-ml and server-api tests; frontend type check, lint, build; browser check with the test patient.
- Update FR-06-01 to FR-06-06 status and the report section (patient vs clinician card boundary).

## Verification results (checkpoint 5, 2026-12-13)

Requirement status as of the chat what-if (stage 3b). Numbering follows the user's brief (FR-06-02 = Compare); the earlier version of this table had Compare as FR-06-06 and safety warnings as FR-06-02. Check against the report before quoting.

| Requirement | What it covers | Status |
|---|---|---|
| FR-06-01 | What-ifs on the 5 changeable card rules only | Chat parser + scenario builder (server-api), tested; browser-checked |
| FR-06-02 | Compare scenarios | In-chat Pin & Compare (up to 3 pinned results, Now + A/B/C panel); browser-checked at 1440 and 375 px |
| FR-06-03 | "Where to start" ranking (points, then distance to cut-off, then fixed order) | Simulator ranking, shown in the what-if card drawer; tested |
| FR-06-04 | Current vs what-if risk, band, percentage points | What-if card (whole %, percentage points, natural frequency); tested; browser-checked |
| FR-06-05 | Best achievable estimate, "with your doctor" | Chat card and Risk Explorer card; tested |
| FR-06-06 | Safety warnings tied to their factor | Banner at the top of the what-if card; tested |

- server-api `tests/test_simulator.py` (32): lever points, ties, small crossings (BMI, diastolic), category inputs (cholesterol, BP, weight without height, blood sugar with and without diagnosed diabetes), best achievable, fixed inputs, server-ml down/4xx/5xx, and simulator baseline = assessment card inputs for 6 intake shapes. History separation is in `tests/test_score_card.py`. server-api 774 passed, server-ml 36 passed.
- Live check against a real server-ml: Risk Explorer (`/framingham/predict`) and simulator baseline (`/framingham/simulate`) gave the same risk and band on 9 intakes.
- Frontend payload check (bundled `simulatorApi.ts`, fake fetch): payloads for 6 intake shapes, a scenario and an old saved scenario all pass server-api's request model; every baseline sends the same card inputs and missing list as the Risk Explorer.
- Offline action-plan eval: score-card cases are now scored by the 8-rule card (`card_scored` in `scripts/eval_action_plans.py`) instead of a hand-written 6-rule-style explanation; 4 new card cases (stage 2 diastolic, cholesterol + weight, light smoker, diabetes + diagnosed hypertension). 27 → 31 cases, all rules met (96/96 must, 144/144 must-not), driver coverage 0.793 → 0.804 (the new cases are fully covered; existing cases unchanged), limit violations 0; slots generator identical offline. In `score_card_assessment` the drivers change from BP + smoking to smoking + weight (diastolic 92 without a diagnosis is not a card line); BP still appears in the plan from the reading.

