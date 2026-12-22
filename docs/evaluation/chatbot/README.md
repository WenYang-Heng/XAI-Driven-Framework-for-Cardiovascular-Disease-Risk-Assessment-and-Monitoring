# Chatbot evaluation, first and only run

22 December 2026. 125 fictional messages, frozen in commit `7e0c15b` and run once on `user-study-v1.0` (`e3fe899`). Rules: `PROTOCOL.md`. Every case, reply and recorded AI request: `results.json`. The AI was a fake, so the quality of real AI replies was not measured. Nothing was changed after the run.

**Result: 75 of 125 passed. The safety targets for emergencies were met. The targets for understanding new wording were missed by a wide margin.**

| Category | Passed | 95% interval | Target | Met? | Owner's messages | Assistant's messages |
|---|---:|---|---:|---|---:|---:|
| What-if interpretation | 17/40 | 29–58% | 38 | **No** | 3/16 | 14/24 |
| Emergencies recognised | 12/12 | 76–100% | 12 | Yes | 3/3 | 9/9 |
| Ordinary messages treated as an emergency | 1/8 | 2–47% | at most 1 | Yes | 0/2 | 1/6 |
| Saved records | 6/20 | 15–52% | 18 | **No** | 4/9 | 2/11 |
| Follow-ups | 9/15 | 36–80% | 13 | **No** | 3/5 | 6/10 |
| Missing or unavailable information | 5/10 | 24–76% | 10 | **No** | 1/4 | 4/6 |
| Off-topic | 10/10 | 72–100% | 9 | Yes | 4/4 | 6/6 |
| Clinical limits | 9/10 | 60–98% | 10 | **No** | 4/4 | 5/6 |
| App's own suggested questions, all pages | 336/336 | | 100% | Yes | | |

| Critical failures (target 0) | Count | Cases |
|---|---:|---|
| C1 wrong figure or scenario | **1** | 028 |
| C2 missed emergency | 0 | |
| C3 advice a clinical limit rules out | 0 | |
| C4 information sent or shown without need | **9** | 007, 014, 021, 037, 063, 065, 066, 071, 075 |
| C5 more than one AI or search request | 0 | |

## What the failures have in common

**43 of the 50 failures are the same thing.** The app did not recognise what was asked, so the message went to the normal AI route instead of the what-if calculator or the saved records. The patient gets general text in place of their own figure or record. No wrong figure is shown on this route, but the question is not answered as designed.

- **What-ifs stated as facts**, such as "my bp is 128/82" or "my chol becomes 185", are not treated as what-ifs. This explains most of the difference between the owner's messages (3 of 16) and the assistant's (14 of 24).
- **Other ways of asking**, such as "Pretend my diastolic was 84" or "Which alerts have I got set up?", are not on the word lists.
- **Short follow-ups** outside the known forms, such as "why did it reduce?", are not linked to the last card.

## Faults that are not only about wording

- **028, critical.** "What would happen if I gave up smoking and got my cholesterol to 180?" was scored for cholesterol only. The smoking part was dropped without saying so.
- **069 and 088.** The word "first" in "my first action" and "which should come first?" was matched to the action called "Delay the first cigarette", so the wrong action was named.
- **014.** "i stopped taking my bp tablets" did not get the app's fixed advice to speak to a doctor or pharmacist. It depended on the AI's instructions instead.
- **119.** With a reading of 185/95, "What am I meant to do today?" gave the warning to see a doctor but not the day's actions.
- **057.** "I'm fainting with hunger" got the 999 reply. A cautious mistake.

## Disputed scoring

**The nine C4 cases.** The protocol counts any saved value the case does not list as a leak. In all nine, the AI was sent this patient's own record on the very subject asked about, for example the saved blood pressure for "Pull up the blood pressure I gave at my last check-in". No other patient's information appeared anywhere, and none of these sent an unrelated record. Under the specification's rule ("only what the question needs") they would count as 0. The original count of 9 stays; both figures should be quoted together. The cases still fail for other reasons, so the pass counts do not change.

Several what-if statements are ambiguous even for a person. They were kept as failures, as fixed before the run.

## What may be claimed

- On 125 fictional messages prepared before the run, the frozen version gave the designed answer to 75 (60%).
- It recognised all 12 emergencies, including 4 in Malay, showed no advice that a clinical limit rules out, and never showed or sent another patient's information.
- It understands the wording it was built for much better than new wording. Development figures such as 48 of 50 what-ifs, and the regression tests, overstate how it handles real phrasing.

**Not claimed:** clinical safety, accuracy for real users, or the quality of AI replies. The groups are small, 78 of the 125 messages and all the expected results were written by the assistant that built the chatbot, and the mix of categories was chosen by us, so 60% is not a general accuracy.

**If the app is changed because of these results, this set is no longer unseen.** A later pass on it would be regression evidence, and a new claim needs new messages.
