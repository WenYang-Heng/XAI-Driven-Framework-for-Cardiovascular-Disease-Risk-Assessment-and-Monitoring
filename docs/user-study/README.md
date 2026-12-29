# User study guide (objective S2-O3)

For the person running the sessions. Participants see only `participant-sheet.md`; the answers are below.

**Question:** after using the patient module once, do users understand heart risk better, and can they use the app to choose a sensible first step?

**Design:** one group, same questions before and after, five tasks, then the System Usability Scale (SUS). Aim for 8 to 12 adults who do not work in health care, about 30 minutes each.

## Before the first session

1. **Ask your supervisor whether ethics approval or a set consent form is needed.** Do not recruit until this is settled.
2. Use one version of the app for everyone and write down the commit (`git rev-parse --short HEAD`). Do not change the app between sessions.
3. Create an account just for the study. Do not use participants' emails.
4. Run one pilot. If you then change the sheet or the app, leave the pilot out of the results.

The action plan and general chat answers use the real AI. A plan costs about RM 0.005; the cost of a chat reply has not been measured. Set your limit first.

## Each session

1. Open the app in a new private window, so saved answers and chats from the last person are gone. Sign in yourself.
2. Give Part 1. Do not discuss the answers.
3. Give the tasks one at a time and time each one. Do not explain the app. If someone is stuck for 2 minutes, give one hint and record 1. The chat only answers about the user's own results, so "What if he quits?" is refused: note it, then remind them to ask as Encik Rahman.
4. Take the sheet and the app away, then give Part 3 on a fresh copy.
5. Delete the check-in under "All check-ins" on the Risk Explorer before the next person.

If someone describes symptoms of their own, stop and direct them to 999 or a doctor. Do not interpret anyone's personal health.

## Scoring

**Tasks:** 2 = completed alone, 1 = completed after a hint, 0 = not completed.

| Task | Completed when the participant |
|---|---|
| 1 | Reaches the result with the details entered correctly (26%, high) |
| 2 | Says it is a chance over 10 years, about 26 in 100, or the same idea |
| 3 | Names smoking, blood pressure or cholesterol as changeable, and age or sex as fixed |
| 4 | Finds the change from 26% to 14%, and that exercise matters but is not in the score |
| 5 | Creates a plan and names a step from it |

**Reason for the first step (`decision`):** 2 = a step from the plan with a reason linked to Encik Rahman's risk factors, 1 = a sensible step without such a reason, 0 = no step or an unsafe one.

**Answers:** Q1 B, Q2 C, Q3 A, Q4 B, Q5 C, Q6 A, Q7 B, Q8 A. "Not sure" counts as incorrect.

**Data entry:** copy `results-template.csv` to `results.csv`, one row per person. Use P01, P02 and so on, never names. Enter answers as letters and ratings as 1 to 5. Leave skipped answers empty. Then, in this folder:

```
python score_study.py results.csv
```

A person with a skipped rating is left out of that measure, and the output shows how many people each figure covers. A skipped quiz answer counts as incorrect.

## Reporting

- State the number of people, how they were recruited and the app version. Report the results even if they are poor.
- Give scores before and after, how many improved, stayed the same or got worse, and task completion with and without a hint.
- SUS is a score out of 100, not a percentage. About 68 is often quoted as average.
- Say "scores on our questions improved", not "health literacy improved". The quiz was written for this project and is not a validated health literacy test.

**Limits to state:** a small sample, probably people you know; no comparison group; the same questions twice within half an hour, so some gain may come from repetition; a made-up patient; and a facilitator who built the app.
