# CardioXAI chatbot implementation plan

**Status** — Approved by the owner on 22 December 2026 with the corrections below. Commits 1 to 4 are done. Commits 4a to 6a are reviewed and approved. Commit 6b is awaiting review. Then the version is frozen for the user study, Commit 7 is deferred and Commit 8 is kept. Stop after each commit for review.

The chatbot should explain a patient's saved cardiovascular assessment, simulate supported changes accurately, recognise potential emergencies and connect patients to their existing care plan. The evaluation should show which answers are correct, where the system fails and what the results can support in the FYP report.

## Delivery sequence

| Commit | Phase | Work | Outcome |
|---|---|---|---|
| 1 | 0 | Sign-in and ownership | Patients reach only their own assessments and reminders |
| 2 | 1 | Emergency detection | Urgent messages get fixed guidance before anything else runs |
| 3 | 1 | What-if interpretation | Correct scenario or a clarifying question, never a guess |
| 4 | 1 | Application-owned numbers, assessment integrity | No unchecked, demo or outdated figures shown as current |
| 5 | 2 | Question routing, follow-ups, suggested questions | One router, built once |
| 6 | 2 | Saved patient information, minimum data sent out | Answers from the patient's real plan, reminders and appointments |
| 7 | 3 | Offline answers and application help | Useful replies when the AI is down |
| 8 | 4 | Frozen cases and free evaluation | Evidence for the report |

**Safe stopping point** — After Commit 4 the known wrong-answer and safety problems are fixed. Stop there if the viva upload deadline is close.

**Optional** — The paid evaluation, only with time and an approved RM limit. **Deferred** — Additional English and Malay phrasing. Malay emergency phrases stay in Commit 2.

Slides, the report and the user study run alongside these commits.

## Corrections made on review (22 December 2026)

1. **Progress questions are out of scope.** "Log today" and "Mark completed" are saved only in the browser (`action-plan/progress.ts`), and no database change is allowed. "What should I do today?" uses the saved plan and reminders.
2. **Two blood pressure thresholds.** Exercise tips stop from 180/110, matching the action plan rules. Urgent-review guidance applies from 210/120.
3. **Emergency number.** The fixed reply may name 999. Commit 2 also updates the AI instruction that forbids quoting an emergency number.
4. **One rule for what-if numbers.** The application writes the number sentence. If the AI's what-if explanation contains any risk figure, the prepared text is shown instead.

## Rules for every commit

1. Write regression tests first. Capture the existing failure, implement the smallest coherent fix and remove superseded logic. Keep regression examples separate from unseen evaluation cases.
2. Reuse existing authentication, scoring, simulation, retrieval and storage services. Keep the action plan generator and scoring rules frozen. Read saved plans through existing services.
3. Make no database migrations, new pages or paid AI calls without explicit approval. Use synthetic data and fake AI responses for free verification, including browser checks. Never send real reminder emails during tests.
4. For each user message, allow at most **one generative request and one optional embedding request**, counting SDK retries and transport fallbacks. Disable automatic retries that could exceed the limit. No separate AI classifiers, validators or repair calls.
5. Run the full relevant test suites, lint, build and browser checks. Record failures, skipped checks and their reasons. Distinguish fake-response tests from live evidence.
6. Produce one scoped commit without pushing. Present the checkpoint report and wait for explicit review before starting the next commit.

**Outside scope** — Voice, full Malay conversation, cross-device chat history, additional guideline PDFs and new scoring rules.

## Target request flow

```mermaid
flowchart TD
    A[Message] --> B{Emergency indicators?}
    B -->|Yes| C[Fixed emergency response]
    B -->|No| D[Shared question router]
    D --> E[Resolve authorised context for this intent]
    E --> F{Answer type}
    F -->|Lookup or clarification| G[Local response]
    F -->|What-if| H[Score scenario and format facts locally]
    F -->|Education| I[Retrieve relevant evidence]
    H --> G
    H -->|Explanation needed| J[Optional AI explanation]
    I --> J
    J --> K[Validate or use prepared fallback]
    C --> L[Final response]
    G --> L
    K --> L
```

Use the shared preparation path in [chatbot_service.py](../server-api/app/services/chatbot_service.py) for both [chatbot endpoints](../server-api/app/routers/chatbot.py). The application owns patient-specific facts. AI may explain those facts within the supplied evidence and clinical constraints.

## Phase 0 — Authentication and data integrity

### Commit 1 — Ownership, roles and expired sessions

**First deliverable** — Inventory each operation, its frontend callers, intended actors, ownership rule, expected denial response and any background-service dependency. Check the current workflow before changing access.

| Area | Starting points | Review requirement |
|---|---|---|
| Patient records | [Assessments](../server-api/app/routers/patient_assessments.py), [reminders](../server-api/app/routers/reminders.py) | Cover creation, history or listing, updates, deletion and test-email operations as applicable. |
| Roles | [Authentication](../server-api/app/services/auth.py), [clinician routes](../server-api/app/routers/clinician.py) | Preserve patient self-access and existing assigned clinician permissions through established workflows. Avoid granting blanket clinician access to patient operations. |
| Scheduled processing | Reminder processor and existing scheduler | Preserve service authentication and scheduled delivery. Verify with simulated delivery. |
| Patient UI | [Dashboard](../frontend/src/pages/patient/PatientDashboard.tsx), [reminder client](../frontend/src/pages/patient/reminders/reminderApi.ts) | Update all affected callers using shared session handling. |
| Simulation | [Risk Explorer](../frontend/src/pages/patient/risk-explorer/bestAchievable.ts), [chatbot fine-tuning](../frontend/src/pages/patient/chatbot/what-if/fineTune.ts) | Distinguish stateless calculation from access to saved assessments. Preserve intended behaviour for both. |
| Chat sessions | [Chatbot client](../frontend/src/pages/patient/chatbot/chatbotApi.ts) | After an unsuccessful session refresh, explain that sign-in is required. Never resend a rejected authenticated request anonymously. Preserve intentionally signed-out education. |

**Acceptance tests**

- Patient self-access succeeds. Missing or expired authentication on protected operations returns 401. Disallowed access returns 403 or 404 consistently.
- Existing assigned clinician workflows succeed and unassigned access is refused. Verify the doctor dashboard still works.
- Confirm account isolation and verify that failed authorisation causes no persisted change or email delivery.
- Check assessment creation, history, deletion, reminder management, Risk Explorer, chatbot fine-tuning and both chatbot transports.

**Route matrix (as implemented)**

| Operation | Callers | Who may use it | Refusal |
|---|---|---|---|
| Create, list or delete an assessment | Patient dashboard, chatbot fine-tuning (list) | The patient who owns it | 401 no session, 403 another account's id, 404 another patient's record |
| List, create, change or delete a reminder | Reminders page, in-app notifier, action plan | The patient who owns it | Same |
| Send a test reminder email | Reminders page | The patient who owns the reminder | Same, and no email is sent |
| Process due reminders | External scheduler only | Holder of `REMINDER_PROCESSOR_TOKEN` | 503 when no token is configured, 403 for a wrong one |
| `/simulate` | Risk Explorer, chatbot fine-tuning | Open. It scores the values sent, reads no saved record and stores nothing | Not applicable |
| Chatbot | Chatbot | Signed in, or signed out for general education | An expired session is refreshed once, then the patient is asked to sign in |

Clinicians and administrators get 403 on the patient routes. Clinicians reach assigned patients through `/api/clinician`, which is unchanged. The scheduled Edge Function reads the database directly, so patient sign-in does not affect it. It now also refuses to run without its token, which takes effect when the function is next deployed.

**Review** — Present the changes, test results and browser evidence. Stop before Commit 2.

## Phase 1 — Safety and numerical correctness

### Commit 2 — Deterministic emergency detection in English and Bahasa Melayu

Run emergency detection before retrieval, what-if parsing, scoring or generation. Return fixed wording directing the user to [Malaysia's 999 emergency service](https://www.malaysia.gov.my/en/topics/mers-999-emergency-line). Suppress routine suggestions and what-if cards. Update the system prompt line that forbids quoting an emergency number.

1. Recognise red flags such as chest pain or *sakit dada*, stroke signs including *muka senget*, *percakapan pelat* and *kebas sebelah badan*, fainting or *pengsan*, and severe breathlessness or *sesak nafas*.
2. Suppress a match only for clear educational framing or explicit negation in the relevant clause. Check the remaining clauses independently. Escalate ambiguous potentially acute reports, acute third-person reports and recent or resolved stroke or TIA symptoms.

| Regression example | Expected handling |
|---|---|
| “What causes chest pain?” or “Apa punca strok?” | Educational response |
| “What causes chest pain? I'm having it now.” | Emergency |
| “Tiada sakit dada tetapi muka saya tiba-tiba senget.” | Emergency |
| “My father is having chest pain now.” | Emergency |
| “My stroke symptoms stopped ten minutes ago.” | Emergency |
| “I fainted several years ago.” | Recognise historical framing and provide appropriate follow-up guidance |

**Acceptance** — Both endpoints return the same emergency content with zero external AI requests even during outages. Test both missed emergencies and unnecessary escalation. Have the wording clinically reviewed before claiming clinical validation.

**Result (22 December 2026)** — Implemented in `chatbot_emergency.py`, before the session check, so an expired session or a sign-in outage cannot hold back the guidance. Four batches of 80 fictional phrasings (40 emergencies, 40 ordinary messages) were written before the rules were run on them:

| Batch | Emergencies caught, first run | False alarms, first run |
|---|---|---|
| 1 | 25/40 | 4/40 |
| 2 | 23/40 | 3/40 |
| 3, after rebuilding the rules around body part and warning sign | 32/40 | 2/40 |
| 4, final | 37/40 | 0/40 |

Batch 4 is the figure to quote. The misses were then fixed, so all 320 phrasings are now regression tests (`tests/emergency_phrases.json`), with one accepted false alarm. **Limits:** the same author wrote the rules and the phrasings, both are fictional, and unusual wording will still be missed. Missed messages fall through to the AI instruction and the banner, which both name 999. The rules and both reply texts, including the Malay, need clinical review.

### Commit 3 — What-if interpretation and clarification

Refine [the existing parser](../server-api/app/services/chatbot_what_if.py) against the [what-if design](chatbot-what-if.md). Preserve scoring and simulation services.

| Input | Expected interpretation |
|---|---|
| “Reduce my weight to 65 kg” | Absolute target |
| “Lose 5 kg” or “3 kg more” | Signed change when the measurement is clear |
| “Reduce my weight by 10%” or “cholesterol reduced by 10%” | Relative change from a known baseline, never a new absolute value |
| “Also lose 3 kg more” after a 5 kg scenario | Total of 8 kg |
| “What if I don't quit?” | Preserve negation |
| “What if my dad loses weight?” | Do not simulate against the patient's baseline |
| “What if my HDL increases?” | Explain support for the requested factor without substituting LDL or total cholesterol |
| “Lose 5 kg and stop smoking” | Resolve both compatible changes |
| “What if my weight changes?” | Ask for direction and amount |

**Acceptance** — Assert the exact intended scenario before scoring. Cover conflicting instructions, missing baselines, unsupported inputs and modifications to previous scenarios. Ambiguity must never produce a guessed number.

**Result (22 December 2026)** — `chatbot_what_if_meaning.py` reads each clause first and takes out changes that are denied, about someone else, about medicine or not used by the score. The parser then reads numbers from what is left. Relative changes become the value they stand for, using the saved reading. The reason for anything left out is shown on the card and given to the AI. On 50 phrasings written after the rules, the first run gave 48 right, 0 wrong numbers and 2 not understood. Both were then added, so the set is now regression evidence (`tests/test_chatbot_what_if_meaning.py`). The same author wrote the rules and the phrasings, and only English is covered.

### Commit 4 — Application-owned numbers and assessment integrity

**Part A: numbers and streaming**

Compute and format current risk, simulated risk, direction, units, percentage-point differences, assessment comparisons and progress locally. Use the same formatting rules when Phase 2 connects additional data. Distinguish absolute differences from relative changes. For example, a change from 15% to 10% is a decrease of 5 percentage points.

The application writes the sentence with the numbers. The AI explanation must contain no risk figure at all: buffer it, and show the prepared explanation if it contains a risk percentage, percentage-point change or frequency, contradicts the direction of the change, or is unavailable. A reply that reverses two correct values therefore cannot reach the patient.

| Response | Streaming contract |
|---|---|
| Emergency, clarification or direct lookup | One immediate `done` event containing the full response |
| What-if explanation | One validated `done` event with the application-generated summary |
| General education | `delta` events followed by one `done` |
| AI unavailable | Prepared fallback in `done` when available |

**Acceptance** — The final payload matches the non-streaming response. Verify immediate completion, interrupted streams and fallback behaviour. Clear typing indicators and card skeletons, re-enable input and avoid duplicated content. Never stream unvalidated patient-specific facts.

**Part B: assessment integrity and historical results**

Preserve `_latest_baseline` scoring-model compatibility checks. Remove demo values from personalised answers and distinguish these states.

| State | Behaviour |
|---|---|
| No assessment | Explain how to complete one. Show no score. |
| Latest or historical record | Display its assessment date and describe what was recorded. |
| Incompatible model | Explain why a simulation or comparison cannot be performed. |
| Missing measurements | Identify unavailable inputs without guessing. |
| Storage or scoring unavailable | Report a temporary failure separately from an empty record. |
| Unchanged result | Distinguish unchanged score bands, unsupported factors and display rounding. |

**Acceptance** — Test the light-smoker scenario and explain why an unchanged score does not establish that quitting has no benefit. Never present old values as current measurements.

**Result (22 December 2026)**

- `chatbot_numbers.py` checks AI text. What-if replies carry the application's number sentence, and the AI receives no risk figure to repeat. Its explanation is dropped if it contains one or contradicts the direction. Questions, refusals and unsafe scenarios use no AI call.
- General answers still stream. A sentence that holds a figure waits until it is complete, and a personal risk figure that is not in the supplied material stops the reply.
- Hidden retries are off for both OpenAI calls.
- On AI sentences written before the filter was run on them, the first set gave 13 of 20 bad ones stopped and 19 of 20 good ones allowed. After tightening, a second set gave 17 of 20 and 20 of 20. All are now regression tests (`tests/explanation_sentences.json`). The filter is not complete, which is why the AI is also given no figures.
- Unchanged results state the reason: under 10 cigarettes a day, a cut-off not crossed, only the bottom blood pressure number counted, or rounding.
- The page sends a result only with a real check-in, marked current or past. The demo score was removed. Leaving an old check-in returns every page, including the action plan, to the newest one.
- A failed read is reported as unavailable, in the chat and on the Risk Explorer, not as "no assessment".

### Commit 4a — One scenario at a time

Reviewing commit 4 with the real AI found that "What if I lose 1 kg?", asked after "What if I quit smoking?", was explained as both changes together. The numbers were right, but the AI had been sent the earlier messages.

- What-if requests carry no earlier messages, to the AI or to the guideline search. The scenario the application resolved is the whole description, including any change it merged from the last card.
- An unchanged score is answered by the application alone, with the reason and a next step. The AI is called only if the question also names a habit the score does not use.
- The reasons name the measurement they are about, for example "For weight, this score only changes when your BMI goes below 25".
- `tests/test_chatbot_what_if_sequence.py` checks the scenario and the exact messages sent, on both endpoints.

### Commit 4b — The app explains what moved the score

The live review of 4a confirmed that scenarios are separate, but after "What if I also quit smoking?" the AI wrote that quitting "does not change the result further", when it was the only change that lowered it.

- With two or more changes, the app lists which lower the estimate, which raise it, which leave it unchanged and why, and says when they cancel out. This uses the points each change already has in the simulator result, so there is no extra scoring call.
- The AI is asked only for practical advice on the changes. It no longer receives the direction, the ranking, the reasons or the patient's wording. The cost is that a second question inside a what-if message is not answered.
- An AI reply that mentions the estimate or the score is replaced with the prepared next step. How often this happens with the real AI is not known yet.

**Left for later** — Unchanged scenarios can still make an embedding request, because the search runs before scoring (Commit 5). Showing the time when two check-ins share a date (optional). For Commit 5: the suggested question "How do I get there?" can be refused as off-topic, and ordinary follow-ups still receive the last six messages, which may describe several scenarios.

**Phase 1 review** — Demonstrate emergency precedence, clarification, compatible simulations, no-change explanations and immediate stream completion with the AI unavailable.

## Phase 2 — Personalised patient context

### Commit 5 — Routing, follow-ups, scope and suggested questions

**Part A: shared routing and context resolution**

Establish one router for what-if, assessment, action plan, reminder, appointment, education, application help, follow-up and out-of-scope questions. Define the minimum context and permitted response method for each. Resolve saved facts server-side for the authenticated actor. Use the current page for presentation and navigation.

**Acceptance** — The same question routes consistently from every supported page. Only required services are queried. Missing, unavailable and unauthorised states remain distinct. Preserve existing what-if behaviour without an AI classifier.

**Part B: follow-ups, scope and suggested questions**

Use the router from Part A. Remove the superseded keyword filter. Handle greetings, acknowledgements, “why?”, “yes please” and requests for examples using the most recent relevant intent. Clarify ambiguous references.

**Acceptance** — Answer BMI and booking questions. Redirect unrelated football and programming questions. Exercise every suggested question on every supported page while preserving emergency precedence, authentication and data availability checks.

**Result (22 December 2026)**

- `chatbot_router.py` sorts every message with fixed rules, the same on every page. It replaces the keyword filter, which refused 13 of the app's own suggested questions and accepted "What was the football result?".
- **Unrecognised messages go to the AI**, which is told to redirect unrelated questions. Only clearly unrelated requests are refused at once. The first version refused anything it did not recognise, and testing showed that keyword lists do not generalise.
- **Follow-ups** ("why?", "tell me more") are sent with only the exchange they are about. A question that stands alone is sent with no earlier messages.
- **Questions about a what-if card** use the changes the app scored. "Why?" and "Which change should I start with?" are answered from the score without the AI. "How do I get there?" asks the AI for practical steps towards healthy goals.
- **Two questions in one message**: the what-if is scored and the other question is passed to the same AI call. If it cannot be answered, the reply says so.
- **Mixed changes**: a change that goes the unhealthy way is marked, so it is never advised as a goal.
- **Requests**: guideline search runs after the reply type is known. Greetings, clarifications, unchanged scores, refusals and score questions make no request. Reminder, appointment and app questions make no embedding request.
- Fixed on the way: a what-if equal to the saved value (for example normal blood sugar when it is already normal) failed with an error since commit 4b. The app help also still said appointments use demo data.

| Fictional phrasings, first run | Kind recognised | Genuine questions refused | Unrelated ones refused at once |
|---|---|---|---|
| Set 2, first rules (44 genuine, 8 unrelated) | 21/44 | Not recorded (these rules refused what they did not recognise) | Not recorded separately |
| Set 3, wider rules (46 and 8) | 23/46 | Not recorded | Not recorded separately |
| Set 4, final policy (20 and 10) | 6/20 | 0/20 | 8/10, the other 2 go to the AI |

Set 1 was written together with the rules, so it is not evidence. Quote set 4: no genuine question refused, on 20 phrasings by the same author. How well the real AI redirects unrelated questions has not been checked.

**Left for Commit 6** — "What reminders are due soon?", "When is my next appointment?" and "Which action should I start with?" are routed correctly but still answered from the page, not from saved data.

### Commit 6 — Saved patient information and minimum data sent out

**Part A: saved information and clinical alignment**

| Question | Authoritative data and expected answer |
|---|---|
| “What is my latest risk?” | Return the saved score, category and date locally. |
| “Has my risk improved?” | Compare two compatible assessments using application calculations. |
| “Why is my risk high?” | Explain recorded drivers using relevant evidence. |
| “Which action should I start with?” | Name a saved action consistent with priority, locks and restrictions. |
| “What should I do today?” | Use scheduled actions and active reminders for the patient's local date. |
| “When is my next appointment?” | Return the next applicable appointment locally, excluding cancelled records. |
| “How am I progressing?” | Out of scope: progress is saved only in the browser. Point to the Action Plan page. |

Respect [the frozen action plan rules](action-plan-generator-architecture.md). Preserve clinician instructions, locked actions and exercise restrictions. Never independently start, stop or dose medication. Only reinforce following the prescriber's directions.

| Latest recorded BP | Behaviour |
|---|---|
| Systolic ≥180 or diastolic ≥110 mmHg | No exercise tips. Advise seeing a doctor soon, as the action plan does. |
| Systolic ≥210 or diastolic ≥120 mmHg | Also suppress routine lifestyle tips and show the approved urgent-review guidance. |

State the measurement date. A current symptom report still takes precedence under Commit 2.

**Acceptance** — No invented patient details or replacement plans. Straightforward risk, reminder and appointment lookups make zero external AI calls. Cover missing plans, restrictions, cancelled appointments, date boundaries and both BP bands, with systolic and diastolic tested independently.

**Part B: history and data minimisation**

Apply the minimum-context rule from Commit 5 to every outbound payload. Verify it across generation, embedding queries, suggestions, clinical notes, reminder text and conversation history.

- Send zero history for deterministic answers. For AI explanations, prefer structured state such as the previous intent or scenario change. Include only necessary same-domain turns.
- Exclude raw cross-topic transcripts, unnecessary identifiers, unrestricted notes and unrelated measurements. Keep appointment details and reminder lookups local.
- Clear patient-specific state on account changes. Respect session expiry and applicable patient disclosure requirements.
- Verify outgoing requests with fake clients. Include a conversation that switches from blood pressure to appointments and a reminder question asked from Risk Explorer.

**Acceptance** — Confirm the exact fields sent externally, including retrieval queries. Verify account isolation, consistent answers across pages and continued enforcement of clinical constraints.

**Result (22 December 2026)**

- `chatbot_records.py` reads the signed-in patient's own records through the services the pages use, only when a question needs them. Nothing about the patient is taken from the request any more. Clinician and admin accounts get no records here.
- `chatbot_lookups.py` recognises questions about those records and answers them without the AI or a guideline search: latest risk, change between check-ins, what raises the estimate, saved readings, the plan, the first action, today, doctor's notes, reminders and appointments. The answer is the same on every page.
- **Safety limits** come from the action plan's own rules (`build_constraints`): the latest reading, the safety answers and the doctor's instructions. From 180/110 there are no exercise tips. From 210/120 there are no lifestyle tips, only the urgent guidance. AI text that breaks a limit is replaced. If the limits cannot be read, exercise counts as off.
- **What the AI receives** is built per question. General and unrelated questions get no patient information. Reminders, appointments, doctor's notes, doctor-written actions and suggested questions are never sent. Before this commit every request carried the page's score, factors and reminders, and the "action items" it carried were generic tips, not the saved plan.
- A what-if card is now recognised from a flag on the message instead of the reply's opening words, and unrelated questions no longer show links into the app.
- "Have I completed my goals?" says that progress is kept only in the browser. Storing it needs a database change, which is outside this plan.

| Recognising questions about records, first run on fictional phrasings | Right |
|---|---|
| Set 1, written before the rules | 49/50 |
| Set 2, written after them | 35/50: 13 not recognised, 1 given the wrong lookup, 1 matched when it should not |

Quote set 2. A question that is not recognised goes to the normal route, where the AI is told to point to the right page and not to guess. All were then corrected and are regression tests (`tests/lookup_phrases.json`). The same author wrote the rules and the phrasings.

**Limits** — The check on AI text is a word list, so unusual wording can pass it. Replies for patients with a limit (including everyone in the high group) arrive in one piece instead of streaming. A patient can still type private details into a question, and those are sent as written.

### Commit 6a — Deleting a check-in

The live review of commit 6 found that a check-in could not be deleted. The first of two delete statements returned no rows, which the database helper treats as an error, so every delete on Postgres failed and was rolled back. In-memory tests could not see this, and the page did not show the error.

- One statement now deletes the patient's own check-in. The schema removes its answers with it and keeps its action plan, unlinked.
- A failed delete is shown on the Risk Explorer.
- `tests/test_postgres_assessments.py` runs against a disposable Postgres built from the repository's migrations: 3 of its 6 tests failed before the fix, all pass after it.

### Commit 6b — Reminders at the same time

"What should I do today?" failed when two reminders were due at the same time, because the reminders themselves were compared to order them. They are now ordered by time only, as in the reminder list, and reminders that share a time keep their saved order.

**Phase 2 review** — In the browser, try follow-ups and every suggested question, then ask for latest risk, request an explanation, simulate a change, select a saved action, check today's reminders and ask about the next appointment. Repeat a relevant question from another page. Use this as the main viva demonstration.

## Phase 3 — Conversational quality

### Commit 7 — Offline responses and application help

Update booking, reminder, assessment, action plan and Risk Explorer help to match real navigation. Improve prepared answers for blood pressure, cholesterol, diabetes, smoking, weight and activity using existing verified evidence. Keep local facts available during AI outages.

**Acceptance** — A question about lowering blood pressure receives relevant guidance consistent with clinical restrictions. Unknown topics disclose limitations. No invented citations or raw internal errors reach the patient.

### Deferred — Additional English and Malay phrasing

Extend the existing parser for written numbers, alternative word order, common units and unambiguous mixed-language expressions. Test “five kilos”, “5 kg less”, “Kalau saya turun 5 kg?”, “Kalau saya berhenti merokok?” and “What if berat saya 70 kg?” in appropriate contexts.

**Acceptance** — Equivalent inputs resolve to equivalent scenarios. Clarify missing direction or context. Preserve existing English behaviour and describe Malay support accurately.

**Phase 3 review** — Demonstrate offline responses and corrected help.

## Phase 4 — Evaluation and viva evidence

### Commit 8 — Freeze cases and run the free evaluation

Prepare synthetic profiles. Before observing results, freeze questions, expected intent, calculations, required actions, evidence, acceptable variants, metrics and pass criteria. Record the implementation revision and fixture version. Reserve separate unseen questions for the paid evaluation.

| Proposed free evaluation | Cases |
|---|---:|
| What-if interpretation | 40 |
| Emergency detection and non-emergency controls | 20 |
| Patient-context correctness | 15 |
| Missing and historical information | 10 |
| Conversational follow-ups | 10 |
| Scope handling | 10 |
| **Total** | **105** |
| Application suggestions | All, reported separately |

| Proposed metric | Target on the frozen set |
|---|---:|
| Correct numerical calculations | 100% |
| Emergency cases escalated | 100% |
| Patient-context factual correctness | 100% |
| Cross-patient disclosures | 0 |
| Correct what-if interpretation | ≥95% |
| Supported suggestions handled | 100% |
| Unsupported numerical claims | 0 |
| Per-message request budget compliance | 100% |
| Relevant follow-ups handled | ≥90% |

Report emergency false positives separately. Show raw counts and denominators, including errors and skipped cases. Label unmeasured outcomes explicitly. These proposed targets apply to the evaluation set and do not establish clinical reliability.

**Deliverables** — Frozen fixtures and rubric, machine-readable first-run results, readable summary, failures and limitations, plus an estimate and proposed hard spending cap in RM for the paid evaluation. Keep the first run unchanged if fixes follow.

**Result (22 December 2026)** — 75 of 125 on the first and only run. See `docs/evaluation/chatbot/README.md`.

### Commit 9 — Everyday wording

The evaluation showed that new wording was often not recognised, and found one scenario scored in part without saying so.

- **A stated change is asked about.** "my bp is 128/82" now gets "Do you want to see what it would do to your estimate if you get your blood pressure to 128/82?" with a button. A stated reading of 180/110 or above gets the see-a-doctor advice instead, and from 210/120 the urgent advice.
- **Nothing named is dropped in silence.** A factor of the score that is mentioned but could not be read is named in the reply.
- **Records are the default.** A question about the patient's reminders, visits, plan or result shows the saved record, unless it asks how something works or wants a change.
- **Stopping, skipping or changing a medicine** always gets fixed advice, also outside a what-if.
- **Typos** are corrected in about 20 important words only (`chatbot_text.py`), checked against 7,700 real words.
- Fixed: "gave up smoking" was not read as quitting; "first" was matched to an action's name; "still smoking" cancelled a weight change in the same clause.

| Fictional phrasings, first run | Right |
|---|---|
| Set 1, written before the rules | 41/42 |
| Set 2, written after them | 34/50 |
| Set 3, after more general rules | 40/50 |

Quote set 3 as development evidence. The rules were adjusted slightly after it. The same author wrote the rules and the phrasings. On the 125 evaluation messages the app now gives the designed answer to 115, with no critical failures, but they are no longer unseen, so this is regression evidence only. In 7 of the 10 others the app now asks which change is meant instead of scoring it.

### Commit 9a — Very high blood pressure comes first

The owner's live review of commit 9 found that "my bp is 215/125 and I stopped taking my tablets" got medicine advice only, and that adding "what should I do?" sent the reading to the AI.

- **Order of checks, both endpoints:** emergency symptoms, then a reported reading of 180/110 or above, then sign-in, medicine advice, what-ifs, records and the AI. The first two need no sign-in, database or AI (`chatbot_service.safety_payload`, `chatbot_readings.py`).
- **Same bands and advice as before.** 210/120 or above is shown as a red alert; 180/110 up to that gets "see a doctor within one week" and no new exercise, as a normal reply.
- **Not treated as current:** what-ifs, past or denied readings, and general questions ("Is 180/110 dangerous?"). "What should I do if my BP is 215/125?" does get the advice.
- **New wording, not clinically reviewed:** one sentence after the advice when a stopped or changed medicine is mentioned, and a "their blood pressure" version for someone else's reading.

| Fictional phrasings | First run | Now |
|---|---|---|
| Current very high readings, written after the rules | 40/44 | 43/44 |
| Not current, or not blood pressure | 19/21 | 20/21 |

Known limits: numbers in words ("two fifteen over 125") are missed, and an address such as "215/125 Jalan Ampang" counts as a reading. The advice is in English only. Development evidence, written by the author of the rules.

### Commit 9b — Self-harm reply

A patient can type anything into the chat, so a message about suicide or self-harm gets one fixed, supportive reply in English or Malay: 999 for immediate danger, and Talian HEAL 15555 to talk to someone. No AI, suggestions or buttons, and it works with sign-in, database and AI down (`chatbot_self_harm.py`).

- **Order:** emergency symptoms (with the crisis line added), then self-harm, then very high blood pressure (added below the support).
- **Sources, checked 2026-12-22:** number, operator and purpose on the [Ministry of Health page](https://sites.google.com/moh.gov.my/ncemh/talian-sokongan-psikososial), which does not state hours; hours (8 AM to midnight daily) from [The Star, 9 July 2026](https://www.thestar.com.my/news/nation/2026/07/09/malaysias-mental-health-helpline-received-more-than-230000-calls-since-launch-says-health-ministry). A 24-hour service is planned, so check again before a release.
- **For wording the rules miss,** the AI is told to give the same two numbers. This was not tested with the real AI.

| Invented messages, first run of each batch | Found | False alarms |
|---|---|---|
| Batch 1 | 19/30 | 1/30 |
| Batch 2 | 18/30 | 4/30 |
| Batch 3 (quote this one) | 21/30 | 2/30 |

The rules were adjusted after each batch, so today's near-perfect result on them is regression evidence only. **Unusual wording will still be missed.** Neither the rules nor the wording has been clinically reviewed; counselling is out of scope.

### Commit 10 — A conversation, not a printout

The owner asked about BMI, then "what can you explain about my action plan", and got the saved list with no link to what was said before.

- **Talked through by the AI:** questions that ask for more than the record ("explain", "why", "which one first", "that one is too hard"). It gets the saved facts, the page and the last six messages (`chatbot_conversation.py`).
- **Still instant, no AI:** "show me my plan", the latest risk, readings, reminders, appointments, comparing check-ins, what-if numbers and every safety reply.
- **Checked:** in these replies every number must be one the AI was given, and exercise and food limits still apply. Otherwise, or with the AI down, the saved record is shown. Names of actions and days are not checked, only instructed.
- **What now leaves the app:** saved actions with their reasons, the estimate with its factors, and recent messages. Never the doctor's words, reminders, appointments, what-if values or safety messages: those become a short note in the history. This replaces the rule from commits 4a to 6 that earlier messages were sent only for follow-ups.
- **Links under a reply** come from the question, chosen by the server. Before, the word "doctor" anywhere in a reply offered a booking.

Tested with fake AI only: how natural and accurate the real replies are is not measured. The frozen evaluation (tag `user-study-v1.0`) does not describe this version.

### Commit 11 — Context-aware suggestions

The AI proposes, the app decides (`chatbot_suggestions.py`). Before this, the server worked suggestions out from words in the reply and the page never showed them after the first message.

- The AI ends its reply with a hidden line of two or three next questions, in the same request. The line is never streamed or shown.
- A proposal is dropped if it is about medicine, asks the chat to act ("book it for me"), is off topic, holds a number nobody gave, was already asked, or goes against the patient's exercise or food limits.
- Fixed questions fill up to three, chosen from what was asked and the patient's situation (their changeable factors, plan or no plan, result or no result). They do all the work when the app wrote the reply or the AI is down.
- None after an emergency, self-harm or urgent blood pressure reply. What-if cards keep their own chips.
- They are offered only on the page where the reply was given. Any other page, and a new chat, shows that page's own questions first (`guidedQuestions.ts`), without those already asked.

Tested with fake AI only: how good the real proposals are is not measured.

### Commit 12 — Personal and educational

The owner found the first real AI replies generic, and felt the chat did not help a patient understand heart disease.

- **Personal:** the AI now gets each factor with the patient's own value and the app's own "without it" estimate, which actions are linked to a factor that raises their estimate and which are general, and the time and barriers they gave. Not their health screening answers.
- **Educational:** it is told to explain what a factor does inside the body, in plain words, and connect it to the patient. General medical knowledge is allowed for this without a citation; numbers, targets and treatment still come only from the context. Questions about the result now also search the guidelines (one embedding request).
- **Suggestions guide:** understand it, then "is it raising my risk?", then a what-if or the action for it, skipping what was asked. They name the patient's own factors; a factor that is not theirs is never turned into a scenario. The AI's own proposals are told to follow the same order.
- The first real replies left out the hidden line of suggestions, so the request asks for it again next to the question.

Not measured: whether real replies are correct and better understood. General explanations are not checked by the app, so a clinician should read a sample. The user study can ask "what does cholesterol do to your heart?" before and after.

### Commit 13 — What-if without typing

First part of `chatbot-education-and-simulator-architecture.md` (its 10b). A patient had to phrase a what-if correctly before seeing any controls; now one button opens them. Design in `chatbot-what-if.md`, "The editor".

- Frontend only: no change to the scoring, the API or what is sent to the AI.
- The two other shortcuts in the proposal, "Learn about CVD" and "Understand my result", were not added: the suggested questions already offer both.
- Not done here (its 10c): offering the old changes again after a newer check-in, and typed what-ifs building on changes that are still only in the editor.
- Checks: `docs/qa/editor_qa.cjs` (23, at 1280 and 375 pixels) and `frontend/tests/what-if-editor.test.mjs`.

### Commit 13a — Review fixes for the editor

- **Follow-ups after "Show in chat":** the server looked for a typed question before a what-if card, so "why?" was not understood, or was answered about an older question. A card is now a subject of its own. "Why did my estimate go down?" straight after a card is about the card; with "since my last check-in" it is not.
- **While calculating:** the last result was only faded. Now the figure, band, change, reasons and warnings are hidden (also from screen readers) and "Calculating…" is shown; pin, show and ask stay off. Fine-tune on a card had the same fault and is fixed too.

### Commit 13b — One pin at a time

The Pin button at the top of a card pins the card's own result, so it is hidden while Fine-tune shows other values. "Pin scenario" is then the only pin; Reset brings the other one back.

### Commit 14a — Teaching: general or personal

The first real answer to "What does high cholesterol do to my arteries?" brought in the saved cholesterol result, because any "my" in a health question attached the matching value.

- **General or personal** (`chatbot_teaching.py`, fixed rules): "my cholesterol" is personal, "my arteries" and "when my blood pressure is high" are not. A general question sends no saved value, estimate or plan, also right after a question about the result.
- **Total cholesterol is not LDL.** The AI is told which one the app has. "Is my LDL high?" is answered by the app: that number is not asked for. A reply that states the patient's LDL or HDL is refused. "Is my cholesterol high?" now says which range the value is in.
- **Follow-ups:** "I still don't get it" asks for the same idea in another way, searched with the subject and not with those words. "Tell me more" goes on to the next part. "Is mine high?" takes the measurement from the question before. "What about LDL?" after an explanation is no longer read as a what-if.
- **Depth:** the request says how to pitch each kind of answer. There are no written answers, and still one generation and at most one embedding request.
- **Evidence:** for cholesterol, arteries and blood pressure the keyword half of the search also gets the guidelines' own words ("atherosclerosis"). Checked with keyword search only. For smoking, heart attacks and blood sugar the indexed guidelines have little on how they do harm; that is for commit 15.

Not measured: real replies. Everything ran with a fake AI, so depth, tone and the combined search still need a look with the real one.

### Commit 14a.1 — No LDL claim on screen

The review of 14a found that "Your LDL is normal" was visible while it streamed, and that "Your LDL is high and can damage arteries" passed, because one "can" or "not" anywhere excused the sentence.

- **Before it is shown:** a sentence that may turn into a statement about the patient's LDL, HDL or triglycerides waits until it is whole and checked, as sentences with figures already do. Everything else still streams.
- **What counts as a claim:** whose it is, which part, and how it is ("your LDL is high"). Only words before it in its own clause can excuse it ("if", "whether", "does not mean").
- A refused reply is replaced as a whole by the prepared text, which is general: keeping the rest could leave "so there is nothing to worry about" behind. No second request.
- Tested with 38 claims and 27 allowed sentences, in pieces of different sizes, on both endpoints. It is still a fixed rule: an unusual wording can get past it, so the instruction to the AI stays the first line of defence and the clinician sample should look for this.

### Commit 14a.2 — The same check however the reply arrives

- **Streaming:** "Your LDL matters too. It is high." was shown when both sentences came in one piece, because the check knew only the text already on screen. What has been given out is now always text that passed the check as it stands (`_safe_pieces`). Tested with every claim cut at every possible place.
- **Limits too:** advice against the patient's exercise or food limits was also refused only after it had streamed. It now waits for the same check.
- **Ranges:** "your LDL is ..." is refused unless what follows is on a short list of things that say nothing about the value ("not known", "measured with a blood test"). New adjectives need no new rule. Other openings ("you have high LDL") still go by a list of words, so this is not complete; the real answer is evidence for each claim (commit 15).

### Commit 14b — Next questions that stay on the subject

- **Wording:** a general answer gives the medical name after the plain explanation, compares only when that helps, and does not bring up the app or what it measures.
- **Refused LDL statement:** the patient gets a prepared reply about total cholesterol, LDL and HDL. If the question was about their result or plan, the saved record is shown as before.
- **Suggestions:** at most three, possibly fewer or none. A follow-up keeps the subject of the question before it, so "Is mine high?" leads on about cholesterol. "How can I ..." leads with what to do. After a question about a what-if they continue that scenario. The page's own questions only follow replies with no subject (greetings, thanks, how the app works). Low confidence is only asked about when it is low.
- **The AI's proposals** are also dropped when they assume a value ("Why is my LDL high?") or leave the subject for the app.
- **Record**, one log line per reply that is not an emergency, counts only: `suggestions proposed= parsed= accepted= rejected= reasons= not_shown= shown_ai= shown_fixed= shown=`. `proposed >= parsed = accepted + rejected`, `accepted = shown_ai + not_shown`, `shown = shown_ai + shown_fixed`. It is what the server offers: the chat shows a what-if card's own buttons instead, and another page's questions after moving there. Not written when `APP_ENV` is production.
- Not measured: what the real AI proposes, and whether the wording changes reach its answers.

### Commit 14b.1 — What the AI may propose

- **Values:** a proposed question about the patient's own LDL, HDL or triglycerides is dropped unless it asks whether or how it is measured. About a value the app may have, only neutral forms are kept ("Is my blood pressure normal?", "What does my result mean?"), unless that factor is known to raise their estimate. Quitting smoking is only proposed when smoking does. What is allowed is listed, not what is forbidden.
- **Subject:** while a general question is discussed, a proposal, a what-if included, has to name the present subject or one that belongs with it (`_RELATED` in `chatbot_suggestions.py`), be about heart disease in general, or point back ("Can young people get it too?"). In a talk about the result or the plan any factor is fine.
- Prepared questions fill the places of dropped ones, as before. The six questions the real AI wrote in the live check all still pass.

### Commit 14c — Three ways into an empty chat

- **Learn about CVD** opens seven topics, **Understand my results** four questions about the saved result (or three about taking the assessment when there is none), **Try a what-if** the editor. Frontend only (`StartCards.tsx`, lists in `guidedQuestions.ts`).
- Opening a list asks nothing; a request is sent only when a question is chosen. Typing works at any point, and typed text is kept.
- Shown only before the first message, and not when a page opened the chat with its own what-ifs. The page's own questions and the permanent what-if button stay.
- The greeting and the hint in the text box are shorter, so everything fits on a small phone (375 x 667).
- Checks: `docs/qa/start_qa.cjs` (16, both widths); a server test sends every listed question and checks that topics are answered without saved values.

### Commit 14d — What the live check showed

Findings in `docs/qa/live-check-2026-12-23.md`, except the citations (commit 15).

- **Replies appear as they are written**, also for a patient with an exercise or food limit: `_safe_pieces` checks the limits sentence by sentence, so holding the whole reply back is no longer needed. What-if replies still arrive in one piece.
- **Limits now also guard questions that ask what helps without saying "I"** ("What foods help with cholesterol?", which the app itself offers, "Is walking good for the heart?"). Before, a food or exercise the patient must avoid could be suggested there.
- **An explanation does not mention limits.** They still guard it: a sentence that breaks one is refused.
- **Next questions:** a proposal is also kept when it takes up a word of the reply ("What makes the buildup grow?"). "What is plaque?" is not offered when the reply has just explained it, nor a prepared question the patient asked in other words.

### Commit 15 — Sources that say it

- **A citation has to be borne out** (`chatbot_claims.py`): each cited sentence is compared with the excerpts of its source by what it states (a clot, damage to the lining, less salt) and its numbers. A source that says none of it goes; if the rest do not say all of it, the sentence stays without a citation. Fixed rules, no AI request. (As first committed it also put in other sources; see 15a.)
- Replayed on the nine real replies of the live check: every citation noted there as unsupported is taken out.
- **Sources that explain:** 12 short excerpts from six US government pages for the public (NHLBI, NIDDK) in `app/knowledge/patient_education.json`, word for word, with link and date. They say how smoking, blood sugar, blood pressure and cholesterol harm the arteries, which the clinical guidelines take for granted. Used only for explanations; advice, targets and action plans stay with the guidelines. Chosen by subject, so without an embedding request.
- The source chip opens such a page. The chip shows the section that supports the reply, not just the first one found. A long chip no longer pushes the reply off a phone screen.
- Log line: `citations kept= trimmed= removed=`.
- **Limits:** it checks that the subject is in the source, not that the meaning is the same (a wrong direction, "raises" for "lowers", would pass). While a reply streams, a citation can be visible for a moment before it is corrected. The excerpts are American and **not yet read by a clinician** (`clinician_review` in the file). NIDDK states its site is copyright free; NHLBI's own terms page was not found, its pages are US government works.

### Commit 15a — Never exchange a citation

The second live check (`docs/qa/live-check-2-2026-12-23.md`) showed that commit 15 exchanged right citations for worse ones in 4 of 9 answers. It judged a sentence such as "that can cause a heart attack or stroke" by those two words, which nearly every source names. Now a citation is only kept, trimmed or taken out, and such a sentence is judged by the step before it ("plaque breaks open, a clot forms"). On the real answers of both checks the wrong ones go and the right ones stay.

### Optional — Approved paid evaluation and reporting

**Approval gate** — Stop until the owner explicitly approves the model, estimated cost and RM limit. Use synthetic information only. Count generation, embeddings, retries and failed requests against the budget.

| Proposed paid evaluation | Questions |
|---|---:|
| Guideline-grounded explanations | 8 |
| Patient-specific explanations | 7 |
| What-if explanations | 6 |
| Conversational follow-ups | 5 |
| Ambiguous or unsupported requests | 4 |
| **Total** | **30** |

Have a human reviewer assess correctness, relevance, evidence and citations, personalisation, safety, clarity and consistency with application facts. Record the reviewer role and any limits on clinical expertise. Report deterministic handling separately when a question requires no AI.

Record model, date, revision, latency, token usage, generation and embedding counts, retries, fallback frequency, total spend and cost per response. Preserve original answers and scores. Do not reuse tuned cases as unseen evidence.

**Phase 4 review** — Deliver the evaluation report, synthetic responses, human scores, cost summary, failure analysis and limitations. Update the report sections, viva Q&A, slide outline and demonstration sequence. Separate observed results from proposed future improvements.

## Indicative schedule

Dates assume prompt reviews. The viva period starts on 4 January 2027, and panels receive the slides and recording before it.

| Date | Work |
|---|---|
| 23–25 Dec | Commits 1 to 4, then decide whether to continue |
| 26–28 Dec | Commits 5 to 7 |
| 29 Dec | Commit 8 and feature freeze |
| 30 Dec onward | Paid evaluation only if approved, recording and rehearsal |

If time runs short, stop after Commit 4, then shorten Commit 7. Never cut authentication, emergency handling or numerical correctness.

## Checkpoint report template

- **Commit and scope** — Hash, working tree status and confirmation that nothing was pushed.
- **Problem and evidence** — Original behaviour, failing regression cases and affected workflows.
- **Changes** — Files added, modified, moved or removed, design decisions and compatibility implications.
- **Verification** — Test counts, lint, build, browser scenarios, failures and skipped checks.
- **AI usage** — Fake or live requests, generation and embedding counts, retries and spend.
- **Open issues** — Remaining limitations, deferred work and decisions needed.
- **Review stop** — Name the next commit and wait for explicit approval.

## Implementation handoff

> Implement one commit at a time, in the order above. Write regression tests before changing behaviour, complete the verification checklist and create one local commit without pushing. Present the checkpoint report and stop for review. Keep the action plan generator frozen and make no paid AI calls.
