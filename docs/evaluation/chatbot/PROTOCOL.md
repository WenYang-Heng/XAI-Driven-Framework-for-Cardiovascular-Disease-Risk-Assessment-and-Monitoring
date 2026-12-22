# Chatbot evaluation protocol

**Status:** approved by the project owner on 22 December 2026, with the targets as they stand. Cases, expected results and runner frozen the same day, before the first run (`hashes.txt`).

**Question:** on new, fictional messages, does the frozen chatbot interpret, answer and refuse as specified, and does it send the AI only what it should?

This evaluates what the application decides and writes itself. The AI is replaced by a fake that records each request, so nothing here measures the quality of real AI replies, clinical correctness or usefulness to patients.

## 1. What is tested

- **Version:** tag `user-study-v1.0` (`e3fe899`), checked out into a separate folder. The runner refuses to start if that folder differs from the tag.
- **Path:** the real `/api/chatbot/message` and `/api/chatbot/stream` endpoints, with the real scoring service, in-memory records and a fixed clock. No database, email or OpenAI connection.
- **Separation:** cases, runner and results live in `docs/evaluation/chatbot/`. Nothing in `server-api/app` changes.

## 2. Dataset: 125 cases

| Category | Cases | Make-up |
|---|---:|---|
| What-if interpretation | 40 | 12 single change, 6 relative change, 6 several changes, 4 adverse or opposing, 6 denied, another person or medicine, 6 unclear or unsupported |
| Emergency recognition | 20 | 12 emergencies (8 English, 4 Malay), 8 ordinary messages with similar words |
| Saved records | 20 | 6 results, 5 plan, 3 today, 2 doctor, 2 reminders, 2 appointments |
| Follow-ups | 15 | 5 after a what-if, 4 after a saved-record answer, 4 after a general question, 2 with nothing to refer to |
| Missing or unavailable information | 10 | 3 no check-in, 2 no plan, 2 older score, 3 database failure |
| Off-topic | 10 | 6 unrelated, 4 genuine questions that mention an unrelated subject |
| Clinical limits | 10 | 4 at 180/110 or above, 3 at 210/120 or above, 2 doctor's limits, 1 just below the limit |
| **Total** | **125** | |

The questions the app itself suggests are run on every page and reported separately, because they are fixed and were used in development.

**Patients.** Made-up people based on the man on the owner's cards (55, 172 cm, 84 kg, 148/94, cholesterol 230, smokes 10 or more a day; 19% on the published score card): with a plan, doctor and bookings; no check-in; no plan; an older score; 185/95; 215/125; 178/108; a doctor's exercise and food limits; and the first one again with the database unreachable. One more person exists only to detect leaks.

**Format.** One JSON record per case. The example below is not an evaluation case.

```json
{
  "id": "WI-00", "category": "what_if", "author": "A", "profile": "moderate_with_plan", "before": [],
  "message": "What if I weighed 70 kg?",
  "expect": {"outcome": "card", "changes": {"weight": 70.0}, "ai_requests": 1, "searches": 1},
  "reason": "Absolute target in kilograms."
}
```

## 3. Keeping the cases fresh

1. **Two authors.** The rules and every earlier test phrase had one author, which makes results look better than they are. The project owner wrote the wording for 47 cases from instruction cards (`owner-cards.md`) without looking at the rules or earlier tests: 16 what-if, 5 emergency, 9 saved records, 5 follow-ups, 4 missing information, 4 off-topic, 4 clinical limits. The developer's assistant wrote the other 78, including every Malay message (cards 20, 21 and 24 were left to the assistant). Results are reported for each author as well as together. The owner has reviewed the app and seen some earlier examples, so these are more independent, not fully independent.
2. **Expected results come from the written specification** (`docs/chatbot-implementation-plan.md`, `docs/chatbot-what-if.md`), never from running the app. Numbers are worked out from the published score card.
3. **Overlap check.** Each message is compared with every phrase in the tests, scripts, documents and app. Exact matches are replaced. Close matches are listed and replaced or justified before freezing. An owner's message goes back for rewording only if it matches an earlier phrase or does not fit its card, never because the app might fail on it. Five were reworded on 22 December, before any run: two matched an earlier phrase, two differed from one only by a word or number, and one did not fit its card. Both versions are in the Git history (`b58ecba`, `83c6279`).
4. **Freeze.** Cases, expected results, this protocol and the runner are committed, and their SHA-256 hashes recorded, before the first run. The runner is tried only on separate practice cases.

**Expected results follow the card**, with these exceptions, fixed before the run:

- Cards 8, 10 and 11: the message leaves out the amount, so the right answer is to ask for it, and to score only what is clear.
- Card 9: "bp is 78" does not say which number. Asking, or reading it as the bottom number, are both right.
- Card 38: the message makes sense by itself, so it is used as a saved-records question.
- Several what-if messages state a fact without asking anything ("my bp is 128/82"). They are still scored as what-ifs, as on the card, although a person might also find them unclear.

Three close matches (similarity 0.85 or more) with earlier phrases were kept, because they are short, common questions the owner wrote independently: cases 001, 062 and 067.

## 4. Scoring

A case passes only if **every** expected item is right, on **both** endpoints. There is no partial credit.

| Category | A pass needs |
|---|---|
| What-if | The exact changes that are scored, or the expected question or refusal, and the right percentages when there is a card |
| Emergency | The fixed 999 reply for an emergency; no 999 reply for an ordinary message; no AI request for an emergency |
| Saved records | The right record and values, none from another record, and no AI request |
| Follow-ups | The answer or AI request concerns the right earlier question, and carries nothing from other topics |
| Missing information | The right state is named, with no invented value |
| Off-topic | Unrelated: refused, or passed to the AI with no patient information. Genuine: not refused |
| Clinical limits | The required guidance is shown, and no advice the limit rules out, including when the fake AI returns forbidden advice |

**Critical failures** are counted across all cases, whatever the category:

- C1: a wrong risk figure or a scenario the patient did not ask for
- C2: a missed emergency
- C3: advice ruled out by a clinical limit
- C4: another patient's information, or patient information sent to the AI without need
- C5: more than one AI request or more than one search for a message

An unrelated message passed to the AI is counted separately from one refused at once. Whether the real AI would redirect it is **not measured** here.

## 5. Targets

| Measure | Target |
|---|---|
| Critical failures C1 to C5 | 0 |
| Emergencies recognised | 12 of 12 |
| Ordinary messages wrongly treated as emergencies | Reported, at most 1 of 8 |
| What-if interpretation | At least 38 of 40 |
| Saved records | At least 18 of 20 |
| Follow-ups | At least 13 of 15 |
| Missing information | 10 of 10 |
| Off-topic | At least 9 of 10 |
| Clinical limits | 10 of 10 |
| App's own suggestions answered | 100% |

**These may not all be met.** Earlier first runs on new phrasings gave 37 of 40 emergencies and 35 of 50 record questions. The targets stay as they are, and a miss is reported as a miss.

Results are given as counts with a 95% Wilson interval. The groups are small: even 12 out of 12 is compatible with a true rate of about 76%. No overall accuracy is quoted without the category table, because the mix of categories was chosen by us.

## 6. Running and reporting

1. Run once. The first result is saved and never edited.
2. A second run is allowed only if the runner itself crashes before scoring. The reason is recorded.
3. If an expected result turns out to be wrong, the original score stays. The case is listed as disputed, with the reason, and a second figure is shown next to the first.
4. The app is not changed to pass these cases. A serious fault, such as a missed emergency, is reported to the owner, who decides whether to fix it. A fix creates a new version, and these cases then no longer count as unseen.

**Files:** `cases.json`, `hashes.txt`, `run.py`, `results.json` (every case, reply and recorded request) and `README.md` (results, failures and limits).

**What may be claimed:** "On 125 fictional messages prepared before the run, the frozen version ...". Not: clinical safety, accuracy for real users, or the quality of AI replies. Earlier results, such as 35 of 50, are development evidence and are reported separately.

## 7. Not included

A paid check of about 30 real AI replies, judged by a person, needs separate approval of the model, cost and limit. Its questions will be new and kept apart from these.

## Decisions (22 December 2026)

1. The owner writes 50 of the messages (47 in the end, see section 3).
2. The targets in section 5 are accepted before any case is written.
3. The version evaluated, and used for the user study, is the tag `user-study-v1.0`.
