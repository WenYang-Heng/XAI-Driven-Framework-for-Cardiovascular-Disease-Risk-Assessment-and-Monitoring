# Chatbot what-if (replaces the What-If Simulator page)

Status: phases 1–4 done 2026-12-13 (parser, chatbot wiring, chat UI, simulator page removed); phase 5 (evaluation) next. Replaces the standalone simulator page from `lifestyle-simulator-redesign.md`; the scoring backend stays unchanged.

> **Since 2026-12-30 what-ifs run on the clinicians' Tehran model** (`server-api/app/services/tehran_what_if.py`). What differs from the text below, which describes the 8-rule card:
> - Can be tried: quitting smoking, blood pressure (only the top number counts), total cholesterol and fasting glucose, both as exact readings. HDL, medicine and diagnoses are used but fixed.
> - Weight, activity, diet, alcohol and the number of cigarettes are not in the model: the chat gives advice and says the number stays.
> - There are no cut-offs, so the estimate moves gradually. There is no "best achievable", because no targets have been agreed with a clinician.
> - No what-if without a percentage (earlier heart disease or stroke, or under 30); the chat says why. A check-in from the old card needs a new assessment first.
> - The chatbot evaluation and the live checks were made on the 8-rule card and do not describe this version.

## Why

The simulator page repeats the Risk Explorer (each changeable factor card already shows "if this changed, your estimate would be about X%") and leads nowhere: saved scenarios stay in the browser, and nothing reaches the action plan, goals or check-ins. Patients already ask the assistant "what if…" questions. Answering them in the chat, with numbers from the same score, makes the what-if part of a conversation that can go on to guidance and the action plan.

## Principles

1. **Numbers come from the score, never from the AI.** server-api runs the what-if through the existing simulator service (8-rule card via server-ml) and returns the result as structured data. The AI only explains it in words.
2. **One AI call per message** (existing chatbot decision). The what-if is worked out *before* the AI call and passed into it as context. No tool calling.
3. **Same rules as the simulator:** only the 5 changeable card rules can change; age, sex and diagnoses are fixed; smoking can only stop; safety warnings and "with your doctor" wording are reused.
4. **The patient's values are loaded on the server** for the signed-in user, never taken from the message or page context.
5. **Absolute risk only:** whole percentages, change in percentage points, a natural frequency ("About 30 out of 100 people"). No relative reductions.

## What changes for the patient

| Today | After |
|---|---|
| What-If Simulator page (sliders, presets, Compare) | Removed from the navigation |
| Risk Explorer: factor cards with a single-change estimate | Adds **best achievable** ("Best you could reach on this score: 9%", with "with your doctor" where relevant) and an "Ask what if…" button that opens the chat with chips |
| Guidance cards (salt, DASH, alcohol, activity, sleep, stress, mQuit) on the simulator | Moved to the Action Plan page ("How to reach your targets"), still marked as not scored |
| Chatbot answers in text only | Chat can show a **what-if card** with the estimate and change |

## Flow

```text
Patient taps a chip or types "What if I quit smoking and lose 5 kg?"
  → frontend POST /api/chatbot/stream (session token attached)
  → server-api chatbot_service
       1. what_if_parser: message → {smoking: quit, weight: -5 kg} (or none)
       2. if parsed and signed in: load latest assessment input for the token's user
       3. simulator.simulate(baseline, scenario) + simulation_safety  (2 server-ml calls, no AI)
       4. one AI call: message + guideline excerpts + a short "what-if result" block
  → SSE `delta` text, then `done` with reply, sources, suggested questions and `what_if`
  → chat shows the AI text and the what-if card under it
```

If the message is not a what-if, the chatbot works as today.

## Parser (`services/chatbot_what_if.py`)

Rule-based (regex and keyword lists), no AI. Output: changes for the 5 levers, plus anything recognised but not scored.

| Lever | Understood | Becomes |
|---|---|---|
| Smoking | quit / stop / give up smoking, become a non-smoker | smoking off (only if the patient smokes) |
| Weight | lose N kg, lose N%, weigh N kg, reach BMI N, get to a healthy weight | weight in kg (or weight group when no height is saved) |
| Blood pressure | BP 130/85, bottom/lower number N, diastolic N, top number N, reach my target | systolic/diastolic; "my target" = CPG target (`targets.ts`) |
| Cholesterol | cholesterol N mmol/L, below 5.2, normal (N mg/dL is still understood) | exact value or category, matching how it was entered; replies and buttons are in mmol/L, saved values in mg/dL (×38.67) |
| Blood sugar | blood sugar normal / out of the diabetes range | category (not offered with diagnosed diabetes: "manage with your doctor") |
| Best achievable | best I could reach, lowest possible, everything | all changeable rules below their cut-offs (existing `best_achievable`) |
| Not scored | exercise, walking, salt, diet, alcohol, sleep, stress | no number; listed in `unscored` so the reply gives guidance instead |

- Several levers in one message are combined into one scenario.
- Values outside what the API accepts, or a change that is not possible (start smoking, change age), produce a short clarification with chips instead of a number.
- Vague wording ("lose some weight") gets clarification chips ("Lose 5 kg", "Reach BMI 25", "Reach BMI 23").
- Follow-ups ("and if I also quit smoking?") build on the previous what-if: the client sends back the previous `what_if.levers` (lever values only) with the next message; the server re-validates them.
- What is denied ("I don't quit"), about someone else ("my dad"), about medicine, or not used by the score (LDL, HDL, HbA1c, body fat, vaping) is taken out before numbers are read, and the reply says why (`chatbot_what_if_meaning.py`).
- "By 10%" or "10 lower" changes the saved reading. Without a saved reading, or when the direction, the number meant or the total is unclear, the chat asks.
- English only in this phase; a small Malay keyword list is an open question.

## Response contract

`ChatbotMessageResponse` and the stream's `done` payload gain an optional field (Pydantic model and the frontend type updated together):

```text
what_if: {
  levers: {...}                         # parsed changes, re-sent by the client for follow-ups
  baseline_percentage, scenario_percentage, best_achievable_percentage   # whole %
  baseline_band, scenario_band, best_band
  change_text                           # e.g. "55 percentage points lower" (from the shown whole %)
  natural_frequency                     # "About 30 out of 100 people"
  changes: [{lever, label, from, to, change_text, rank}]   # "where to start" order
  with_your_doctor: [...], small_crossings: [...], warnings: [...]   # from the simulator
  unscored: [...]                       # recognised habits the score does not use
  card_version
} | null
```

Errors: server-ml down → `what_if: null`, and the reply says the estimate can't be worked out right now (no number, no fallback formula). Not signed in or no assessment → a reply that asks the patient to sign in or take the assessment, with a chip.

## AI prompt

> Changed 2026-12-22 (stage 8, commit 4): the block no longer carries any risk figure. The app writes the number sentence, the AI only explains, and its text is checked and shown in one piece. Clarifications, refusals, unsafe scenarios and unchanged scores make no AI call. Since commit 4b the app also states which changes moved the score, and the AI gives advice only. The example below is the original design.

A short block is added to the single existing call:

```text
WHAT-IF RESULT (from the risk score; quote only these numbers): now 85%, with these changes 30%,
55 percentage points lower; best achievable 9% (blood pressure and blood sugar with your doctor);
where to start: 1 blood pressure, 2 stop smoking, 3 weight; warnings: none; not scored: walking.
```

Rules added to the system prompt: quote only numbers from the block; no relative percentages; for unscored habits explain that the score does not measure them and give guideline advice with citations; for danger warnings do not present the scenario as a goal. When OpenAI is unavailable, a template reply is built from the same block (the card still shows the numbers).

## Chat UI

- **What-if card** (`what-if/WhatIfCard.tsx`, redesigned 2026-12-23): what was tried, the estimate now and with the changes as bars out of 100%, the difference in percentage points and one reason, then a small control for each of one or two changes. Warnings and the note on higher risks are always in view; **Why** and **More** open on request. The reply under it leaves out what the card says (`replyText.ts`). **How do I get there?** is only offered for a healthier, safe scenario.
- **Chips** from the patient's own score: one per changeable rule that applies ("What if I quit smoking?", "What if my bottom BP number dropped below 100?"), plus "What's the best I could reach?". After a card: "Also stop smoking?", "Which change should I start with?", "How do I get there?".
- Later phase: "Add to my plan" on a card sends the targets to the action plan.

### The Lifestyle Simulator (2026-12-23, replaces the editor and pinning; layout redesigned 2026-12-24)

- **Try a what-if** under the message box opens it on every patient page (`what-if/LifestyleSimulator.tsx`). It fills the chat panel; the conversation, the typed text and the keyboard position are as they were on the way back. Hidden next to emergency advice.
- One line per factor with the saved and the tried value; tap to change it, undo each one, Reset. The controls stay under the finger, and a warning is always on screen.
- Two or more changes: each change by itself, from the same scoring answer (`ScenarioBreakdown.tsx`, closed until asked for since 2026-12-24). The single effects are never added up.
- **Compare another scenario** makes Scenario B from the check-in. Each scenario has its own changes and result, so editing one can't change the other, and switching asks nothing. **Compare** on a card opens it with the last two different results of the chat. It says which estimate is lower, never which one to choose, and names an unsafe one instead.
- Every change is scored by `/simulate`: no chat message, no AI, nothing saved. **Show in chat** adds the chosen scenario as a card that follow-up questions build on.
- Kept while closed, not after a reload, a new chat or a newer check-in (which is explained). Signed out, no check-in, an older score and scoring down each say so and show no number.
- Left out by the owner's decision: ready-made presets (only the suggestion buttons), a third scenario, duplicating a scenario.
- `isWorse` (`fineTune.ts`) and `health_direction` (server) decide together what is worse; both are tested on `server-api/tests/worse_cases.json`.

## Moves and removals

- Remove: simulator route, nav item, `SimulatorPage.tsx`, Compare view and saved scenarios (`localStorage` key `cardioxai.simulator.scenarios.v1:*` cleared once), presets and tracks.
- Keep: `POST /api/patient-assessments/simulate` (used by the chat and the Risk Explorer's best achievable), `simulator.py`, `simulation_safety.py`, all their tests.
- Move: guidance cards → Action Plan page; shared display helpers → `patient/risk-display.ts`.
- Risk Explorer best achievable: one `/simulate` call with baseline = scenario on load (no schema change).
- Chatbot auth: the chatbot endpoint is currently unauthenticated. The what-if path needs the session token (same `verified_actor` as action plans); without it the chatbot answers as today with no what-if.

## Safety and privacy

- Fixed inputs, smoking-only-stop and the API's value limits are enforced on the server (existing `PatientSimulationRequest` validation).
- Logs record only lever keys and timings, never values or message text (CLAUDE.md rule 8).
- Wording stays "estimate", "chance of a heart attack or stroke", "with your doctor"; the card shows the score's disclaimer.

## Phases

1. Parser + tests (phrase table, including vague and impossible requests). No UI.
2. Chatbot wiring: token on the what-if path, load assessment, simulate, prompt block, `what_if` in `/message` and `/stream`, template fallback. Endpoint tests (numbers only from the simulator, one AI call, server-ml down, no assessment).
3. Chat UI: what-if card, score-based chips, follow-ups.
4. Remove the simulator page; move guidance cards; best achievable on the Risk Explorer.
5. Evaluation: parser accuracy on ~40 phrasings (target ≥ 95% exact lever match, 0 wrong numbers); add what-if questions to the chatbot eval; browser check (same 5 groups as the simulator check, through chat).

## Requirements (canonical SRS numbering)

| ID | Priority | Requirement | Where | Evidence |
|---|---|---|---|---|
| FR-06-01 | Must | Create a what-if scenario by changing modifiable factors | Chat parser (5 changeable rules), chips, stacking, removable changes | Parser eval 98% exact, 0 wrong numbers; QA groups 1, 3, 4, 5 |
| FR-06-02 | Must | Compare several lifestyle scenarios | Lifestyle Simulator: Scenario A and B next to the estimate now, from the simulator or from two results in the chat; each change by itself in one table | `what-if-factors` tests; `docs/qa/editor_qa.cjs` at 1280 and 375 px |
| FR-06-03 | Should | Warn about unrealistic or unsafe changes | Danger/caution banner at the top of the card (unsafe scenarios get no "+" changes and a neutral change pill); its title also next to the controls | Endpoint tests; QA group 4 |
| FR-06-04 | Must | Estimate the projected risk for a scenario | server-api `simulator.py` on the 8-rule FasterRisk card; no fallback (server-ml down → retry card, no number) | Simulator + endpoint tests; QA group 5 (outage) |
| FR-06-05 | Must | Show current vs projected risk side by side | `WhatIfCard`: bars for now and with the changes, percentage points; Risk Explorer best achievable | Endpoint tests; QA groups 1, 2 (Risk Explorer parity) |
| FR-06-06 | Should | Show which change lowers the risk the most | Reason on the card, "What each change does" in the simulator | Simulator ranking tests; QA group 4 |

## Evaluation (phase 5, 2026-12-13)

- Parser (`scripts/eval_what_if.py`, offline, $0): 45 fictional phrasings on the first run gave 40/45 = 88.9% exact (5 parser gaps fixed: "BMI goes under", "cut down on salt" read as cutting down smoking, "smoke half as much", "lose a bit of weight", advice questions with "if my"); after the fixes and 5 fresh phrasings: 49/50 = 98.0% exact, 0 wrong numbers, clarification rate 12%. Known miss: "What if I only smoke 2 sticks?" is not recognised (answered as a normal question, no number).
- Reply guard (no relative %, no number that is not on the card): 0 problems on 29 template replies scored offline and on 13 card replies recorded in the browser QA. A test checks that the guard catches relative and ungrounded numbers.
- Chatbot retrieval eval (38 questions): hit@k 1.000, MRR 0.904, out-of-scope pass rate 1.000, unchanged from stage 6 (the what-if rules change the prompt, not retrieval).
- Browser QA through the chat (Playwright, in-memory API, real server-ml, outage via a switchable proxy): 33/33 checks across the 5 groups.

## Open questions

- Malay phrasing in the parser (keyword list, or English only for the prototype)?
- Should "Add to my plan" be in this stage or wait for the action-plan generator default (stage 5)?
