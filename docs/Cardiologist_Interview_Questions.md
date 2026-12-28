# Cardiologist Interview: Question List

**Project:** XAI-Driven Cardiovascular Disease Risk Assessment Framework (Domain Expert + Admin modules)
**Interviewee:** Dr. Nor Ashikin binti Md Sari, Consultant Cardiologist and Medical Lecturer, Department of Medicine, Faculty of Medicine, Universiti Malaya / UMMC (our clinical collaborator)
**Interviewer:** Yen Hua Shen
**Updated:** 6 November 2026
**Suggested length:** 45–60 minutes (★ questions fit in about 25 minutes)

> **Goal:** The monitoring panel said a computer model's probability is **not a validated risk score**. We redesigned the result around a **points-based score card**. This session is to get Dr. Nor Ashikin's clinical judgement on that design, its cut-offs and its explanations, and to collect the evidence the FYP1 viva panel asked for (comment V1).

**Speak plainly.** Use "score card", "computer model", "accuracy" and "check group" (not "classifier", "AUC" or "test set") unless she uses those terms first. Slide 3 of the deck has the six terms.

---

## Before the interview

- [ ] Deck open: https://claude.ai/artifact/UR6LYAfo91UgKAHJfp2XaY (slides 11–15 matter most)
- [ ] App running, logged in, showing the demo patient:
  - **Result page:** score 13 / 18, high risk, model check, explanation comparison
  - **Model page:** score card, observed CHD by score, model comparison
- [ ] Ask consent to take notes and to cite the session in the report

---

## What the system does now (show while demoing)

| Part | What the clinician sees |
|---|---|
| **Main result** | **Risk score** in points (0–18) from a 6-question score card. Band from points: 0–5 low, 6–7 moderate, 8+ high. Plus *"40% of patients with this score had CHD within 10 years (95% CI 34–47%)"* |
| **Second opinion** | 4 computer models, each answering **high risk: yes / no** (yes when its estimate is 20% or more, the CPG high-risk level), with its estimate |
| **Explanations** | The score card's points (the exact reason), plus SHAP and LIME for each computer model, side by side |
| **Workflow** | Home (needs review, rising risk, follow-ups due) · Patients (history, "since last visit", risk trend) · Assessments (history and filters) · Review with sign-off and **follow-up date** |
| **Benchmark** | The published Framingham General CVD score (D'Agostino, *Circulation* 2008) gives the same accuracy as our card (0.682 vs 0.686) |

---

## Part 1: Risk score design (10 min) ★ *the panel's main concern*

1. ★ The panel said a computer model's probability isn't a validated risk score. **Is a points score card, showing what actually happened to patients with the same score, an acceptable "risk score" for decision support?**
2. ★ We show four computer models only as a **yes/no second opinion**. Is that **useful, or does it confuse** when they disagree with the score card?
3. ★ Would you rather the **main result be the published Framingham General CVD score**, with our card as the explanation? (Note: the standard version needs HDL, which our data doesn't have, so we'd use the BMI version.)
4. In your experience, how well do **Framingham-based scores fit Malaysian patients** (Malay, Chinese, Indian)? A 2015 study found it overestimates in women. Should we adjust, or just state it as a limitation?

## Part 2: The score card itself (10 min) ★

*Show slides 11 and 13: how it's made and the 6 questions.*

5. ★ **Do these 6 questions and their points make clinical sense?** Male +2 · age 45+ +3 · age 55+ +3 · 10+ cigarettes a day +2 · diagnosed hypertension +3 · glucose ≥ 126 +5. Is anything surprising, such as glucose being worth the most, or no cholesterol?
6. ★ **Blood pressure:** the card uses "diagnosed hypertension", not the reading, so a BP drop from 150 to 132 doesn't change the score. A **7-question card adds "systolic BP ≥ 160"** with the same accuracy. **Would you prefer the 7-question version?**
7. ★ **Bands:** 0–5 low, 6–7 moderate, 8+ high. In the check group, patients scoring 6–7 had a **20.9%** CHD rate, which is at the high-risk level. **Should 6–7 count as high?**
8. Is showing **"40% of patients with this score had CHD (95% CI 34–47%)"** helpful, or is the band alone enough?

## Part 3: Cut-offs and inputs (5 min)

*Show slide 12: every cut-off comes from a guideline.*

9. ★ For Malaysian patients, should BMI use the **Asian cut-offs (23 and 27.5)** instead of WHO's 25 and 30?
10. Our glucose value may **not be a fasting reading**. Is using the ADA fasting cut-offs (5.6 and 7.0 mmol/L) acceptable, with a stated limitation?
11. Do Malaysian labs report cholesterol and glucose in **mmol/L** (the app uses only this unit)? Is **total cholesterol** enough, or would you expect LDL or HDL?
12. Which values should trigger an **"urgent: seek care"** warning instead of a score (for example systolic BP ≥ 180)?

## Part 4: Accuracy (5 min)

13. ★ The score card's accuracy is **0.69**, where 0.5 is a coin toss and 1.0 is perfect. Published 10-year scores reach about 0.71–0.84. **Is that acceptable for a decision-support tool?**
14. ★ Which is worse: **missing a high-risk patient** or a **false alarm**? Should the high-risk band be wider to catch more patients?

## Part 5: Explanations (5 min)

*Show slide 15: checking SHAP and LIME against the score card.*

15. ★ Because the card's points are the real reason for the score, we checked the explanation tools against them. **SHAP matched; LIME didn't** (it missed hypertension and pointed to stroke and diabetes, which the card doesn't use). **Should we still show LIME, show it with a warning, or drop it?**
16. Which explanation would **you** use in clinic: the card's points, SHAP charts, or a short written summary?
17. When a computer model says something counter-intuitive (e.g. "on BP medication" raises risk, because treated patients are sicker), how should we show it so it doesn't mislead?

## Part 6: Workflow and follow-up (5 min)

18. ★ What **follow-up interval** fits each band (e.g. low: 5 years, moderate: 1 year, high: 3–6 months)? We could suggest it when the clinician signs off.
19. What should count as **"rising risk"** between visits: moving up a band, or a rise of a certain number of points?
20. When you review a result, what would you record: agree/disagree, the correct band, the reason, the action taken?

## Part 7: Fairness and safety (3 min)

21. From your women's heart health work: do risk tools **under-detect women**? Should we monitor accuracy separately for **men and women, age groups and ethnicity**?
22. ★ What **disclaimer** is required? What would make you **refuse** to use a tool like this?

## Part 8: Which features to add next (5 min)

*Ask the open question first, then show the card.*

23. ★ If the system could do **one more thing** to make you use it every week, what would it be?
24. **Pick your top 2** from:

| | Candidate feature |
|---|---|
| A | **Clinician–patient link:** a patient's own assessments appear in your timeline, and you endorse their action plan |
| B | **Next-step suggestion** for moderate risk (e.g. lipid panel, consider a calcium score), based on guidelines |
| C | **Calibration chart:** shows how closely each score's predicted risk matched what happened |
| D | **Heart age:** "your heart age is 62" as a way to explain risk to patients |
| E | **Printable patient summary** with the score card and agreed actions |

## Part 9: Validation and UAT (3 min) ★

25. ★ Could you provide **5–10 example patients** (synthetic or anonymised) with **your own risk judgement**, so we can compare the score card against you?
26. ★ Would you and 1–2 colleagues join our **user acceptance test** in early December (about 30 minutes, with a usability questionnaire)?

---

## After the interview: what each answer changes

| Answer | Change | Where |
|---|---|---|
| Q1–3 risk score design | Keep card as the result, or switch to Framingham as the main score | Report Ch. 4–5; result page |
| Q4 Malaysian fit | Limitation or adjustment | Report limitations |
| Q5–6 questions, BP rule | 6 vs 7 questions (`CARD_SIZE`); retrain | `server-ml/app/services/score_card.py` |
| Q7 bands | Band cut-offs (`SCORE_BANDS`) | `score_card.py`; FR-02-07 |
| Q9–12 cut-offs, inputs | Asian BMI candidates, glucose note, urgent warnings | `CANDIDATE_RULES`; input validation |
| Q13–14 accuracy | Revise NFR-02 (accuracy + calibration) | Report Ch. 4 |
| Q15–17 explanations | Keep, flag or drop LIME; display wording | Explanation comparison |
| Q18–20 follow-up | Suggested follow-up per band; rising-risk rule; review fields | Review form; Home |
| Q21–22 fairness, safety | Subgroup monitoring; disclaimer text | Admin fairness; result page |
| Q23–24 features | Final FYP2 feature list | Progress tracker |
| Q25–26 validation | Clinical test cases; UAT participants | Testing chapter; NFR-03 |

**For the report:** record this as *Interview 3* in Section 3.2.2 (date, Dr. Nor Ashikin binti Md Sari, Consultant Cardiologist, Department of Medicine, UM/UMMC), with a summary of findings and the resulting changes. Her answers to Q1–3 and Q7 are your evidence for the panel's risk-score comment.
