# CardioXAI work plan

Single running plan for the FYP. Read this at the start of every session ("continue with PLAN.md") and update it at the end.
Percentages are rough estimates of remaining work, not measurements.

Last updated: 2026-12-13 · Branch: `dev-wy` (includes the merge; pushed to `origin/dev-wy`)

## Overall progress: ~88%

| Stage | Status | Progress |
|---|---|---|
| 0. Merge `main` (Framingham clinician revamp) | Merged on `merge-main`, tests pass | 90% |
| 1. Fix local environment | Done | 100% |
| 2. Reminder notifications | In-app notifications done; email repeats fixed for local timezones; email processor not deployed | 80% |
| 3. Lifestyle simulator on Framingham | Backend, tests and eval done; page UI superseded by 3b; CPG `VERIFY` items and report section outstanding | 96% |
| 3b. Chatbot what-if (replaces the simulator page) | Phases 1–5 done: parser, chat wiring, chat UI, page removed, eval + browser QA | 100% |
| 4. Appointments backend | Phases 1–3 coded: frontend on the real API (mock off by default), legacy demo reminders deleted; manual browser check and hours-editor UI pending | 90% |
| 5. Action plan accuracy (clinician review) | Phases 1–3 coded and tested (UI not yet clicked through in a browser); phase 4 A1–A3, B3, C0–C6 done offline (slots generator behind `ACTION_PLAN_GENERATOR`, default legacy); live A4 + slots eval next | 88% |
| 6. Chatbot guideline corpus | Hybrid search + eval done; 6 PDFs missing | 85% |
| 7. Viva preparation | Slides exist (untracked `.pptx`) | ? |

## General plan

Finish the patient-side features on top of `main`'s Framingham model, keep every feature's evidence measurable (eval sets with before/after numbers) for the viva, and keep the three layers separate (see `CLAUDE.md`).

## Stages and checklist

### 0. Merge `main`
- [x] Commit pending work on `dev-wy` (3 commits)
- [x] Merge `origin/main` on `merge-main`, resolve 12 conflicts
- [x] Re-add doctor Schedule page as `/schedule` in `ClinicianApp`
- [x] Fix schema name clash in `server-ml/app/schemas.py` (renamed to `Framingham*`)
- [x] Tests: server-api 374 passed, server-ml 34 passed, frontend lint/type check/build pass
- [x] Fast-forward `dev-wy` to `merge-main` (not pushed)
- [x] Browser check with a test session: all patient, clinician (incl. `/schedule`) and admin pages render, no crashes or blank pages
- [x] Browser check with real logins (3 test accounts, live DB): every page for all roles loads with real data; no crashes or console errors
- [x] Squash the branch's 12 migrations into `015_patient_engagement.sql` (verified in a throwaway Postgres: same schema as the 12 originals, safe to re-run)
- [x] Live DB backed up (CSV of all 21 public tables, `Documents/CardioXAI-backups/2026-12-12`) and migrated in one transaction: shared 004–006 (never applied before), `main`'s 9, then `015_patient_engagement.sql`. Schema identical to a reference built from the repo; no rows lost
- [x] Test accounts for all three roles created and verified (see `docs/test-accounts.md`); `DOMAIN_EXPERT` set on the two existing clinician accounts

### 1. Local environment
- [x] Supabase database host does not resolve: project was paused; restarted 2026-12-12
- [x] Replace expired OpenAI API key: new key works (2026-12-12); chatbot answers with guideline citations. Action plans use the same key/model but not yet tried (test patient has no assessment)
- [x] ~~Download Kaggle `cardio_train.csv`~~: not needed. Only the patient What-If Simulator uses it, and it goes away with the stage 3 redesign
- [x] FasterRisk install: already covered by `requirements-fasterrisk.txt` + `pip install --no-deps fasterrisk==0.1.10` (server-ml README). It cannot go in `requirements.txt` (pins old pandas/scikit-learn). Needed at runtime only when a `fasterrisk` model artifact is missing and gets retrained. server-ml 34 passed

### 2. Reminder notifications
- [x] Reminder CRUD, email via Resend, `POST /api/reminders/process-due`
- [x] pg_cron functions (now in `015_patient_engagement.sql`) + Edge Function `process-reminders` (functions not yet in the live DB)
- [ ] Deploy Edge Function (now with `schedule.ts`), set secrets (optional `REMINDER_DEFAULT_TIMEZONE`) and Vault values, run `schedule_reminder_email_processor`
- [x] In-app notifications while the app is open: toast card + optional browser notification when the tab is in the background (frontend only, `reminders/ReminderNotifier.tsx`); type check, lint, build and a due-logic script pass
- [x] Browser check (test patient, live DB, Malaysia timezone): one-time and every-minute reminders show a card when due; background tab gets a browser notification; reload shows nothing twice; "View reminders" opens the page; no console errors. Test reminders deleted
- [x] Email repeats follow the patient's timezone (server-api processor and Edge Function): `reminders.timezone` (migration `016_reminder_timezone.sql`, applied to the live DB), sent by the browser; emails show local time. 18 new server tests + 15 Edge Function cases pass; live check: Monday 07:00 MYT stays on Monday. Existing repeating reminders checked: none had drifted
- [x] Repeats no longer fall behind: after sending, the next time skips any occurrences already past (fast repeats and reminders missed during a pause send one email, not a backlog). Same fix in `storage.py` and `schedule.ts`; 6 new server tests, Edge Function tests now committed (`schedule.test.ts`, run with `node --test`); server-api 398 passed

### 3. Lifestyle simulator (redesign)
Design: `docs/lifestyle-simulator-redesign.md` (backend); UI superseded by stage 3b. FR-06 status: `docs/chatbot-what-if.md`.
- [x] ~~Reuse main's what-if endpoint~~: it no longer exists on `main` (checked 2026-12-13)
- [x] Compared the clinician card at 6 vs 8 rules on the test set (local, no API; `docs/fasterrisk-card-size-comparison.md`): 8 rules add smoking 10+/day (+2) and BMI ≥ 25 (+2); test AUC 0.735 vs 0.722 (difference not significant, CI −0.010 to +0.036), CV 0.757 ± 0.016 vs 0.748 ± 0.030, sensitivity at 20% 0.30 vs 0.24. Both over-predict in the high band (~34% vs ~24% observed)
- [x] Decided: 8-rule card on patient pages only (Risk Explorer + simulator); clinician view stays on 6 rules (separate team module)
- [x] Decided (Option A, dataset-only): controls only for the 5 modifiable card rules; diet, salt, alcohol, exercise, sleep, stress are guidance cards that change no number. Blood sugar counts as removable in best achievable risk ("with your doctor")
- [x] Glucose confirmed as casual serum glucose (NHLBI BioLINCC Framingham Teaching Dataset Documentation, p.3): UI label "blood sugar"
- [ ] Verify in PDF (Malaysian Hypertension CPG 2018): salt −7.8/2.7 mmHg (section 4.2, not in the index; left out of the guidance card), general < 140/90 (used, marked `VERIFY` in `simulator/targets.ts`) and age 80+ < 150/90 (not used) targets
- [x] server-ml checkpoint 1: 8-rule CVD card exported to `score_cards/framingham.json` by `train_framingham_score.py` (now trains on the clinician split; identical to the compared card, test AUC 0.735); bands derived from 10%/20% (low 0–10, moderate 11–13, high 14+); score groups 0–5, 6–10, 11–13, 14+ (test 1.8%, 6.8%, 14.8%, 23.8%) in the card and `/framingham/score-card`; server-ml 39 passed
- [x] server-ml: `POST /framingham/simulate` scores up to 20 named input sets per call (same fields as `/predict`)
- [x] server-api checkpoint 2: intake → 8-rule card inputs (cholesterol exact/category, diastolic exact else missing, BMI from height + weight else weight category); new factors (cholesterol, diastolic BP, weight); `card_version` in the explanation; history adds `score_card_version` (method names unchanged); diastolic 100+ merged into the `blood_pressure` factor (action-plan driver); BP category not missing and never counted as 100+. Frontend: trend and "previous" compare only the same card version (old-card results tagged "Older score" with card bands), outcome label from the card, icons/labels for cholesterol and weight. Real server-ml check: 200, no 422. server-api 741 passed; frontend type check, lint, build pass
- [x] server-api checkpoint 3: simulator scored only by the card (`services/simulator.py`, 2 server-ml calls per scenario); response keeps the old fields and adds `baseline_risk`, `scenario_risk`, `best_achievable_risk` + `best_achievable.with_your_doctor`, `delta_pp`, `small_crossing(s)` (BMI ±1, diastolic ±5, cholesterol ±10), `card_lines`, `unscored_changes`, ranked changes (points, then distance to cut-off, then fixed order); diagnoses fixed in scenarios; 503 `SCORING_UNAVAILABLE` for simulator and assessment save (screening formula `patient_risk.py` deleted). Checked end to end against a real server-ml
- [x] Checkpoint 4 frontend (coded; type check, lint, build pass; not yet clicked through in a browser): sticky risk hero (now vs scenario, band pills, `delta_pp` in percentage points, natural frequency, best achievable + "with your doctor" sub-label, high-band calibration caveat); locked fixed factors (sex, age, hypertension diagnosis, diabetes history); 5 tracks with clinical goal + score milestone (smoking quit/keep only, BMI goal 23 / milestone 25 or weight group without height, diastolic goal from CPG / milestone 100, cholesterol slider when exact else steps, blood sugar steps or "manage with your doctor"); small-crossing notes; presets only for lines that apply (stage 2 BP "with your doctor"); collapsible guidance cards (CPG figures, salt without the unverified mmHg figure); factor warnings inline, general warnings as a hero badge; ranked "where to start" in percentage points; Compare re-scores old saved scenarios via `normaliseInputs`; Kaggle copy and SHAP chart removed. New payload shapes checked against a real server-ml
- [x] Removed the Kaggle patient model (`non_domain_dataset.py`, `non_domain_model.py`, train/tune scripts, `/predict/non-domain*`, `NON_DOMAIN_MODEL.md`, README section, `ml_client` simulate call, 6 tests)
- [x] Checkpoint 5 tests: 14 new simulator tests (category inputs, diabetes, baseline = assessment card inputs); live Risk Explorer = simulator baseline on 9 intakes; frontend payloads checked against server-api's request model. server-api 774 passed, server-ml 36 passed
- [x] Offline action-plan eval on the 8-rule card: score-card cases now scored by the real card (+4 card cases, 31 total); all rules met, driver coverage 0.793 → 0.804, no regressions (results in `docs/lifestyle-simulator-redesign.md`)
- [x] FR-06-01 to FR-06-06 status recorded (canonical SRS numbering, `docs/chatbot-what-if.md`)
- [x] Browser check (Playwright, test patient, real server-ml, server-api in memory so no live DB writes): 38/38 checks pass across complex high-risk patient, small crossings, light smoker, band caveat, missing/category inputs, warnings, ranking, Compare + pre-redesign saved scenario, 375 px layout and server-ml down (503 message, no number). Fixed on the way: track labels overlapping (goal label now above the bar, milestone below), whole percentages on simulator and Risk Explorer with the change worked out from the shown figures, mobile bar band, "At goal" shown on unsafe values, Risk Explorer CHD wording on 8-rule results, React key-spread error in the check-in chart
- [ ] Report section (patient 8-rule vs clinician 6-rule card boundary)

### 3b. Chatbot what-if (replaces the simulator page; `docs/chatbot-what-if.md`)
- [x] Phase 1: rule-based parser `chatbot_what_if.py` (intent gate, 5 levers, best achievable, unscored habits, cut-down → clarify, impossible requests, follow-up merging, client lever validation), scenario builder, personalised clarification chips; `patient_targets.py` mirrors `targets.ts` (parity test with the card file and the frontend). 100 tests; server-api 874 passed
- [x] Phase 2: chatbot wiring: optional sign-in (`optional_actor`: no token → normal chatbot, bad token → 401, auth outage → signed out); latest assessment loaded on the server (current card only); `simulate()` + safety warnings awaited in the async route before streaming (no `asyncio.run`); `what_if` card (whole %, percentage points, natural frequency, best achievable, `assessment_id`) and `what_if_turn` (status, chips, unscored, salt substitute) in `/message` and `/stream`; prompt block with number-quoting and 2-3 sentence rules, one AI call; template fallback; unscored-only turns skip the simulator. 24 endpoint tests + live check on uvicorn with real server-ml; server-api 900 passed, `test_chatbot.py` unchanged
- [x] Phase 3: chat UI coded: shared `risk-display.tsx` (whole %, percentage points, natural frequency, band pills with icon); chatbot sends the session token (401 → refresh once → signed-out reply with a note) and the last card's levers (scoped to `assessment_id`; 422 → drop and ask again); `WhatIfCard` (safety banner on top, removable lever chips, pin, Now/New/Best bar, one-tap changes on the latest card only with spinner, Where to start / Details drawers), status cards (Healthy Habit Guide, clarify chips, no/older assessment → Risk Explorer, unavailable → retry, no change), Pin & Compare (≤3, dock + panel), skeleton, scroll that follows only near the bottom. Type check, lint, build pass; Playwright smoke 17/17 at 1440 and 375 px (in-memory API, real server-ml)
- [x] Phase 3 reviewed by the user in the browser (approved phase 4). The running server-api had stopped auto-reloading after phase 1; restarted
- [x] Phase 4: simulator page and its files removed (nav, page, chatbot page context, saved scenarios cleared once per browser); Risk Explorer best achievable card (one `/simulate` call) with "Ask what if…" opening the chat with chips from the score lines that apply; guidance cards + `targets.ts` moved to the Action Plan ("How to reach your targets", not scored, "For you" from the latest assessment); chatbot app-help and copy updated; docs: simulator UI marked superseded, FR-06 table updated (FR-06-02 = in-chat Pin & Compare; numbering to check against the report). Type check, lint, build pass; server-api 900 passed; Playwright check at 1440/375 (in-memory API)
- [x] Phase 5: parser eval `scripts/eval_what_if.py` ($0): first run 88.9% exact (5 gaps fixed), then 49/50 = 98.0% exact, 0 wrong numbers, 12% clarification; reply guard 0 problems (29 offline + 13 browser replies); retrieval eval unchanged (hit@k 1.000, MRR 0.904); browser QA 33/33 across 5 groups (found and fixed: unsafe scenarios offered "+" changes and a green change pill). server-api 911 passed
- FR-06 coverage (canonical): 01 create scenario ✓, 02 compare (Pin & Compare) ✓, 03 unsafe-change warnings ✓, 04 projected risk (8-rule card, no fallback) ✓, 05 current vs projected ✓, 06 biggest change first (Where to start) ✓

### 4. Appointments backend
Phases: 1 schema + slot engine, 2 server-api endpoints, 3 frontend switch-over.
- [x] Migration `017_appointments.sql` (doctor profiles, booking rules, weekly rules, exceptions, permanent patient→doctor assignment, appointments with a no-overlap constraint). Checked in PGlite: safe to re-run, 30 constraint checks pass
- [x] Applied 017 to the live DB (2026-12-12) after read-only checks found no name clashes; verified tables, RLS, constraints, triggers, `btree_gist` 1.7 in `extensions`
- [x] Python slot engine `services/appointment_slots.py` (port of `slots.ts`): 41 tests; 3,000 random cases give the same slots as the TypeScript
- [x] `routers/appointments.py` + `services/appointments.py`: 13 endpoints under `/api/appointments`, token auth (identity never from URL/body), Postgres or in-memory, one transaction per request; 409 `SLOT_TAKEN` from the slot re-check and from the no-overlap constraint (23P01)
- [x] Auto-assignment to the first doctor accepting new patients, saved on first booking; default profile + hours created on a clinician's first use
- [x] Reminders created/moved/deleted by server-api in the same transaction as book/reschedule/cancel and clinic status changes
- [x] Editor endpoints: clinic details, hours + booking rules, preview of affected bookings, add/remove time off
- [ ] Restore the hours & time-off editor UI (removed in `9f6f438`) as a panel on Schedule, plus a Clinic details section
- [x] `appointmentsService.ts` calls all 13 endpoints (token from `sessionHeaders()`, `{code}` errors → `AppointmentError`, 401 → `UNAUTHENTICATED`); schedule page loads one bundle; `listMyPatients`/`resetDemoData` removed; mock mode only with `VITE_USE_MOCK_APPOINTMENTS=true`. Frontend no longer creates/moves/deletes appointment reminders. Type check, lint, build pass
- [ ] Manual end-to-end browser check (cold start, cross-browser booking, reschedule dropping a reminder, clinic cancel, mock fallback)
- [x] Counted live reminders linked to demo appointments: 4 (2 users), all dated Nov 2026 (past), email off
- [x] Deleted them from the live DB (2026-12-12, approved; exactly the 4 previewed, 0 left)
- [x] Endpoint tests: `test_appointments_api.py`, 48 in memory; same file passes against Postgres (PGlite) via `APPOINTMENTS_TEST_DATABASE_URL`, incl. a race caught by the constraint. server-api 487 passed, 2 skipped

### 5. Action plan accuracy: clinician review and standing instructions
Design: `docs/action-plan-clinician-review.md`. Phases: 1 backend core, 2 review endpoints, 3 UI, 4 eval.
- [x] Accuracy defined by doctor reason codes: wrong factor, wrong number, unsafe, doesn't fit, too generic
- [x] Phase 1: migration `018_action_plan_review.sql` (directives, reviews, item feedback, item source/locked, plan review state). Checked in PGlite: re-runnable, constraints reject bad values, backfill marks old template plans. Applied to the live DB 2026-12-12 after read-only checks (no name clashes; 30 plans / 89 items kept, 2 items backfilled as `template`)
- [x] Phase 1: token auth on `/api/action-plans` (identity from the token; a sent user_id must match, else 403); frontend sends the session token. Type check, lint, build pass
- [x] Phase 1: standing instructions in `build_constraints`, acute override (BP ≥ 180/110, unacknowledged "yes" answers → clearance suspended, plan queued for review), clinical diet tags + doctor foods blocked in every pillar (AI checks and templates), salt substitutes always blocked, doctor follow-up timing, topic include/exclude, directive snapshot in plan metadata. 30 tests in `test_care_directives.py`; server-api 518 passed; offline eval 0 violations
- [x] Phase 2: clinician endpoints (queue: urgent → high risk → oldest; detail; review with snapshot; add/edit/remove items with reason codes; standing instructions with PAR-Q acknowledgement), locked doctor items (no patient swap/remove; carried over on regeneration, kept under "Start small", dropped only while exercise is off), `modified_since_review`, idempotent "Ask my doctor to review" with auto-assignment. Phase 1 edge cases locked down (clearance "none" + new "yes" stays off; a pillar whose templates all break the doctor's food limits gets a neutral item). 19 tests in `test_clinician_review.py`; server-api 537 passed; offline eval 0 violations; new SQL checked against the live schema with EXPLAIN (read-only)
- [x] Phase 2 edge cases: doctor items get structural/acute checks only (no AI-only checks); `ok` verdicts only for `reviewed`/`reviewed_with_changes`, never twice; `acknowledged_safety_flags` saved as sent; clearance `none` below 180/110 confirmed as `doctor_instruction`. `constraints.doctor` gains `why` + caps (kept out of the AI prompt). 6 new/updated tests; server-api 542 passed; offline eval 0 violations
- [x] Phase 3 UI coded: `/reviews` queue (tabs, sidebar count, Home card) and `/reviews/:planId` (patient context, edit/add/remove with reason codes, finish review, standing instructions slide-over with unsaved-change guard); patient review status line + "Ask my doctor", "From your doctor" note, doctor lines in "Why these limits?", locked cards, no-exercise note by reason. Type check, lint, build pass
- [ ] Phase 3 browser check (doctor + patient test accounts, live DB): request review → queue → edit/add/remove → finish → patient sees status, note, locked card; standing instructions → regenerate; 409 with no doctor
- [ ] Phase 4 (budget RM 5, target ≈ RM 1.20, `gpt-4.1-mini` only): measure, then improve generation
  - [x] A1 usefulness checks, score only (`action_plan_usefulness.py`: personal value, local food, vague, word limits, goal/step match; driver/barrier/pillar coverage, AI share); prompt length rules built from the same limits (prompt hash unchanged)
  - [x] A2 27 eval cases (17 existing + 10 new) with must/must-not rules (`scripts/eval_rules.py`); flags `--cases`, `--cache-dir`, `--replay-only`, `--max-cost-rm`, `--generator`, `--model`; database blocked in the script
  - [x] A3 one path for AI calls with a disk cache (also caches guideline retrieval; off in production) and token counts per plan (`metadata.ai_usage`, counts only); prices checked 2026-12-13
  - [ ] A4 baseline run with the real AI (user runs it)
  - [x] Template gaps found offline: activity examples dropped from non-exercise templates when exercise is off (smoking "short walk"), and the exercise-off check now also reads examples; BP home check and light-only weight/activity items quote the patient's value
  - [x] Word limits loosened in the rules file (title 10, next step 18, barrier plan 35, examples 18) for the usefulness check and the slots prompt; the legacy prompt keeps its original limits so its requests stay unchanged
  - [x] B3 behaviour-change techniques per barrier (BCT Taxonomy v1 codes, hints, best pillars) in the rules file and `BarrierTactic`; kept out of the legacy prompt
  - [x] C0 merged items: `also_covers` on items, stored in `item_meta` (no migration); doctor-excluded drivers left out of driver coverage
  - [x] C1 one item-selection path: `compose_template_items` / `finalise_items` (template plan and `_normalise_plan` share it; normalising a finished plan changes nothing)
  - [x] C2 planner `action_plan_planner.py`: slots, merged drivers, barrier + technique per item, excerpts and numbers per item, `ai_writable` (same rule as `ai_share`). Not used by generation yet (C4)
  - [x] C3 slot writer `generate_ai_item_texts`: one call for the writable slots (none → no call), fixed schema with no structural fields and a fixed slot_id list (prompt-cache safe), per-slot context (values, merged drivers, goal, barrier + technique, excerpts, numbers, tone example); bad, unknown or duplicate slots keep the template; own prompt version `action-plan-slots-2026-12-13`
  - [x] C4 wiring: `ACTION_PLAN_GENERATOR=legacy|slots` (default legacy); slots = plan → write → check (rewrites and replacements keep goal, barriers, merged drivers) → normalise → save; swap on slots plans keeps the structure; metadata `generator`, `slots` (structure only), `ai_usage`; barriers placed most-constrained first
  - [x] C5 "Also helps with" line on the patient card and the clinician review card
  - [x] C6 tests: fake-client slots tests; action plan, care directive, clinician review and fallback tests run for both generators (6 legacy-AI stub tests legacy only); eval `--generator slots`
  - [ ] Live runs (user): A4 legacy baseline, then `--generator slots` on the same cases; switch the default to slots only if it passes

### 6. Chatbot guideline corpus
- [x] Hybrid BM25 + dense retrieval, citations, app-help knowledge, streaming UI
- [x] 38-question eval: hit rate 84.2% → 100%, MRR 0.789 → 0.904
- [ ] Download manually (sites block automated download): Malaysian Tobacco CPG 2016, Malaysian Dietary Guidelines 2020, ESC 2021, ESC 2024, ACC/AHA 2019, AHA 2021
- [ ] Set `include_pages`, rebuild index, re-run eval

## Decisions
- Chatbot: when Malaysian and other guidelines disagree, name both. No extra LLM calls per message. Action plans use Malaysian sources only.
- Clinician side follows `main`'s Framingham model and routed `ClinicianApp`; patient side keeps its separate patient model until the simulator redesign (stage 3).
- Stage 3 (2026-12-13): patient pages use an 8-rule FasterRisk card (10-year CVD); the clinician 6-rule card is not changed (separate team module; 8 rules there is future work). Option A (dataset-only): only the card's 5 modifiable rules are interactive; lifestyle habits are guidance that changes no number. Tracks show the clinical target as the goal and the card's cutoff as a milestone. No fallback formula: patient scoring returns an error when server-ml is down.
- Approved 2026-12-13 (phases 1–3; page removal after review of phase 3): replace the What-If Simulator page with what-if questions in the chatbot (`docs/chatbot-what-if.md`): numbers from the same simulator service, rule-based parser, one AI call per message; best achievable moves to the Risk Explorer, guidance cards to the Action Plan. Reason: the page repeats the Risk Explorer and is not connected to the rest of the system.
- Branch-only Framingham score-card schemas renamed `FraminghamCardItem/Line/ScoreToRisk` to avoid clashing with `main`'s FasterRisk schemas.
- Merge done on a separate `merge-main` branch, so `dev-wy` stays safe until verified.
- Patient profiles use role `GENERAL_USER` (shared migration 004); `storage.py` no longer writes `PATIENT`. The 3 live `PATIENT` profiles were renamed.
- In-app reminder notifications run in the browser, not the server: due times are worked out from the list the dashboard already loads (no polling; one reload when the patient returns to the tab) and each occurrence shows once (shown keys in `localStorage`, shared across tabs) if it fell due in the last 10 minutes. Independent of email; `notification_channel = 'none'` turns both off. Browser notifications need a click on "Turn on" (Reminders page) and show only when the tab is in the background.
- Reminders store the browser's IANA timezone. Daily/weekly/weekday/day-interval repeats are worked out on that local clock; minute/hour intervals as elapsed time. Rows without a timezone use `REMINDER_DEFAULT_TIMEZONE` (default `Asia/Kuala_Lumpur`). Same rules in `storage.py`, the Edge Function's `schedule.ts` and the frontend's `reminderDisplay.ts`.
- Email processor runs every 5 minutes (emails up to ~5 min late; `'* * * * *'` is an option, still within the free plan). Missed occurrences are skipped, never sent late.
- Phone reminders: Telegram bot preferred (free); SMS (local gateway ~RM 0.10–0.13, Twilio ~USD 0.26–0.34) and WhatsApp (~RM 0.056 utility message, needs Meta approval) considered. Not started.
- Appointments: a patient without a doctor is auto-assigned to the first doctor accepting new patients when they first book (changed from "patient picks" on 2026-12-12); the assignment is permanent (admin deletes the row to move them). API errors return `{code, message}` with the codes in `errors.ts` (SLOT_TAKEN 409, CANCEL_TOO_LATE 400, NOT_FOUND 404, NOT_ALLOWED 403, INVALID_INPUT 422); response fields follow `types.ts`, DB columns follow 017. Doctors use `main`'s clinician patient list (no separate My Patients page). Appointment reminders are managed by server-api. Weekdays 0 = Sunday as in the frontend. Doctor accounts with appointment history cannot be deleted (`on delete restrict`).
- Appointments frontend: real API by default; demo mode creates no reminders (avoids orphan reminders). The doctor schedule may span 400 days (it always includes today), patient slot queries 120. New patients currently go to `test.clinician@cardioxai.test` (only doctor profile, accepting).
- Action plan doctor input (stage 5): the patient's doctor comes from `doctor_patient_assignments`, not `patient_cases.assigned_clinician_id`. Precedence: acute safety (BP ≥ 180/110, a "yes" answer the doctor hasn't acknowledged) > doctor's instructions > rules and patient answers; instructions never loosen AI text checks. Doctor minutes/sessions are ceilings (never above the patient's own time/readiness). "Include" only applies to factors/topics that already fit the patient and the safety rules. Doctor follow-up timing wins except at ≥ 180/110. Salt substitutes are blocked for everyone. Diet-tag term lists in the rules file need clinical review.
- Doctor-written plan items (stage 5): only structural and acute-safety checks (non-empty text, known pillar/factor, no exercise at ≥ 180/110). The AI checks guard against AI errors and don't apply to the doctor's own words. Reason codes required for doctor edits/removals (accuracy data), optional for additions; "Looks good" is saved as `reviewed_with_changes` automatically when items changed since the last review. Exercise acknowledgements are explicit checkboxes, never filled in from the patient's answers. "Ask the patient to book a visit" removed from the review UI (2026-12-12, user decision); `please_book_visit` kept in the API and patient display for existing data.
- Generator improvements (2026-12-12): no fine-tuning (cost ≈ US$50–130, too little reviewed data; report as future work). Improve with deterministic planning, best-of-N with a rule-based scorer, prompt/rule fixes from the eval set and doctor reason codes. AI budget RM 5; set an OpenAI usage limit.
- Branch migrations squashed into one file after `main`'s; `main`'s migrations left untouched because teammates may have applied them. Deliberate exception to "don't edit applied migrations".

## Known issues and blockers
- Offline eval (31 cases, 5 scored by the 8-rule card): legacy and slots give identical results (without the AI both use the same templates): 31/31 cases meet every rule, personal value 100%, word limits 88%, driver coverage 80%. The slots gains (merged drivers, barrier techniques) only show with the AI; the planner alone covers 84/87 drivers.
- Planner: with start small (3 items) and many drivers, the only habits slot is the high-risk check-up, which takes no merges, so smoking/alcohol can stay uncovered (4/6 in `many_drivers_start_small`). In `medicine_yes` the required smoking habit loses its slot to the medicine item (existing compose behaviour); the planner merges smoking into the BP habit instead.
- Stage 5 phase 3 UI not yet clicked through in a browser (server-api was not running this session).
- "Cleared on" in standing instructions shows the directive's `updated_at` (last save), not a separate clearance date; no column for it.
- Supabase was paused; restarted and fully migrated 2026-12-12 (plus `016_reminder_timezone.sql` later that day). There is no migration history table: migrations are applied by hand, so check the live schema before applying new ones.
- Risk Explorer and simulator share the 8-rule card. Unentered diastolic/weight show "Not entered" and are sent as unknown until the patient moves the slider. Clinician (6 rules) and patient (8 rules) estimates differ by design. With server-ml down, assessments and the simulator return 503 (no fallback); the simulator shows the API message.
- Simulator BP goal uses the general < 140/90 target (marked VERIFY in `simulator/targets.ts`); age 80+ < 150/90 not used until verified in the CPG PDF.
- The general chatbot system prompt gained what-if rules: re-run the chatbot eval in phase 5.
- `index.css` has an unlayered `button { font: inherit }` that overrides Tailwind text/weight classes on buttons app-wide; new chat components put typography on inner spans. Not changed globally (would restyle clinician views).
- Chatbot fallback (used only when OpenAI is unavailable) answered "How can I lower my blood pressure?" with text about the check-in questions; no sources shown.
- Action plan "Tailor your plan" dialog looked clipped on the left at step 5 (1440px wide); not yet confirmed by hand.
- Admin monitoring shows hard-coded demo numbers for ~10 s while the real data loads (labelled only "Loading"); should show a loading state instead of fake values.
- In-app reminder notifications only work while the app is open in a tab (no service worker / web push). Changes made on another device appear only after the patient returns to the tab or reloads.
- Login Enter-key fix committed (form submit runs the action; type check, lint, build pass) but not yet tried in a browser: check Enter on login, a wrong password, register and password reset.
- Test clinician and patient have no data yet, so patient/assessment detail pages were not exercised.

## Next actions
1. Stage 5: run the A4 baseline (`python -m scripts.eval_action_plans --cache-dir eval_cache` from server-api; set an OpenAI usage limit first), then the same with `--generator slots`; compare and decide the default; user review of phase 3 and its browser check (see checklist).
2. Stage 4: manual browser check of the real appointments flow; restore the hours & time-off editor UI.
3. Browser-check the Login Enter-key fix.
4. Click through the UI: chatbot, and generate an action plan for the test patient (needs an assessment first; also checks the token auth change).
5. Stage 2: deploy the reminder email processor.
6. Telegram reminders ("Connect Telegram" link, webhook Edge Function, `telegram` channel), if wanted.
7. Stage 3 close-out: verify the CPG figures; write the report section.
8. Stage 3/3b report section (patient vs clinician card boundary, chat what-if, FR-06 evidence in `docs/chatbot-what-if.md`); update the viva prep doc, which still describes the simulator page.
9. UI polish: patient Action Plan page simplified 2026-12-12 to a calm, minimal look: quiet status row (draft/review text, Safety-checked, ghost Edit preferences / New plan); one primary review button level with the title; "Tailored to" as inline text; doctor notes docked as an inset footer of the header card ("Review note from Dr. …", "Ongoing advice from your doctor"; hidden when there is no note); goal as one muted line (days · N of M done this week · Helps with); Swap/Remove in a ⋯ menu with confirmation; "Sources (N)" toggle; "Remind me to recheck"; lighter top bar. Checked with screenshots (1280px, 390px, clinician review screen) using fictional preview data; not yet seen with real data. Other pages not polished yet.

## Session log
- 2026-12-12: Recovered context, committed pending chatbot/UI work, merged `main` on `merge-main`, verified with tests and a smoke run. Created this plan. Browser check of all pages: no crashes; found the issues listed above; Supabase project domain no longer resolves.
- 2026-12-12 (later): Built in-app reminder notifications (stage 2), removed polling, browser-tested end to end; fixed weekday/daily email repeats to follow the patient's timezone (migration 016 applied live).
- 2026-12-12 (later): Compared reminder channels (Edge Function free; SMS/WhatsApp/Telegram costs). Fixed repeats falling behind / sending backlogs after a pause.
- 2026-12-12 (later): Stage 4 planned (assignment, editor, reminders, scope); phase 1 done: migration 017 (applied live after read-only checks), Python slot engine matching `slots.ts`, 41 tests (server-api 439 passed).
- 2026-12-12 (later): Stage 4 phase 2: appointment endpoints with token auth, auto-assignment, server-side reminders, editor endpoints; 49 tests (memory + Postgres via PGlite).
- 2026-12-12 (later): Stage 4 phase 3: frontend switched to the appointments API, client-side reminder calls removed, mock mode off by default; doctor schedule range raised to 400 days (server-api 488 passed). Legacy demo reminders counted, then deleted (4) after approval.
- 2026-12-12 (later): Stage 5 redefined as clinician review of action plans (design in `docs/action-plan-clinician-review.md`). Phase 1 done: migration 018 (applied live after read-only checks), token auth on action plans, standing instructions with acute safety overrides and clinical diet tags; 30 new tests (server-api 518 passed).
- 2026-12-12 (later): Stage 5 phase 2: clinician review/edit/directive endpoints, locked doctor items with carry-over, "Ask my doctor to review"; phase 1 edge cases tested; 19 new tests (server-api 537 passed).
- 2026-12-12 (later): Stage 5 phase 2 edge-case fixes (doctor items skip AI checks, `ok` verdict rules, explicit acknowledgements; server-api 542 passed) and phase 3 UI (clinician review queue/screen, standing instructions, patient review status, doctor note, locked cards); type check, lint, build pass. Browser check pending.
- 2026-12-13: Stage 5 phase 4 A1–A3: usefulness scoring, 27-case eval with must/must-not rules, AI response cache and token log; offline run found 3 template gaps (above). server-api 607 passed. No paid API calls.
- 2026-12-13 (later): Stage 5 phase 4 B3 + C0–C2: BCT techniques per barrier, merged drivers (`also_covers`), shared item selection, deterministic planner; fixed the walking example when exercise is off and templates without the patient's value. Legacy AI requests byte-identical (checked on all 27 cases). server-api 641 passed; offline eval 27/27. No paid API calls.
- 2026-12-13 (later): Stage 5 phase 4 C3–C6: slot writer, service wiring behind `ACTION_PLAN_GENERATOR` (default legacy), slots swap, "Also helps with" in the UI, dual-generator tests; found and fixed the patient's own values (e.g. the estimate %) missing from slot numbers. Legacy requests byte-identical. server-api 727 passed; frontend type check, lint, build pass. No paid API calls.
- 2026-12-13 (later): Stage 3 investigation: current simulator calls the Kaggle model (`/api/patient-assessments/simulate`); two different FasterRisk cards exist (patient vs clinician); card choice is the open decision. No code changed. B3/C0–C6 work still uncommitted.
- 2026-12-13 (later): Stage 3: compared the clinician FasterRisk card at 6 vs 8 rules locally (results in `docs/fasterrisk-card-size-comparison.md`); recommended the 8-rule card for every page; drafted the redesign phases. No app code changed.
- 2026-12-13 (later): Stage 3 redesign planned (`docs/lifestyle-simulator-redesign.md`): 8-rule card for patient pages only, three tiers, clinical goals with card cutoffs as milestones. Checked the plan's CPG figures against the index: weight loss, healthy eating, alcohol and the diabetes target verified; salt figure and two BP targets not found. No app code changed.
- 2026-12-13 (later): Stage 3 plan revised to Option A (dataset-only controls, guidance cards for habits); glucose confirmed casual by user; plan and doc updated. No app code changed.
- 2026-12-13 (later): Stage 3 checkpoint 1: 8-rule patient card trained and exported, bands and score groups derived, 5 new tests (server-ml 39 passed). server-api and UI not touched; server-api still sends only the old card's inputs.
- 2026-12-13 (later): Stage 3 checkpoint 2: patient assessments scored by the 8-rule card again (cholesterol, diastolic BP, BMI mapped; categories mapped to the card cut-offs); card version tagged, old 6-rule CHD results kept out of history comparisons. server-api 737 passed. Frontend, simulator, Kaggle files not touched.
- 2026-12-13 (later): Code review of checkpoints 1–2: fixed old-card results shown on the wrong bands, diastolic 100+ ignored by action plans, BP category counted missing, CHD label on CVD results; history compares by card version. server-api 741 passed; frontend type check, lint, build pass.
- 2026-12-13 (later): Stage 3 checkpoint 3: simulator backend on the 8-rule card (best achievable, percentage points, small crossings, tie-broken ranking), no fallback formula, Kaggle model removed. server-ml 36 passed, server-api 757 passed; end-to-end check against a real server-ml. Frontend not touched.
- 2026-12-13 (later): Checkpoint 3 review fixes: server-ml 4xx → 422, outage or malformed result → 503; confidence counts baseline and scenario stand-ins; "many changes" counts unscored habits; `simulatorApi.ts` sends diagnosis, cigarettes and unknown values, shows the API's error message. server-api 761 passed; frontend type check, lint, build pass.
- 2026-12-13 (later): Stage 3 checkpoint 4: simulator UI redesigned on the 8-rule card (risk hero, fixed factors, goal/milestone tracks, guidance cards, inline warnings, Compare kept); frontend type check, lint, build pass; payload shapes scored by a real server-ml. Browser check pending. server-ml/server-api not changed.
- 2026-12-13 (later): Stage 3 checkpoint 5: 14 new simulator tests, live and frontend-payload parity checks with the Risk Explorer, action-plan eval moved onto the 8-rule card (31 cases, all rules met, no regressions). server-api 774 passed, server-ml 36 passed. Browser check, CPG checks and report section left.
- 2026-12-13 (later): Stage 3 browser check with Playwright (38/38 after fixes); fixed track label overlap, rounding parity (whole %), mobile bar band, "At goal" on unsafe values, Risk Explorer outcome copy by card version, chart key-spread warning. Frontend type check, lint, build pass.
- 2026-12-13 (later): Stage 3b phase 1: what-if parser, scenario builder and chips (100 tests, server-api 874 passed); committed. Browser-check fixes from earlier still uncommitted.
- 2026-12-13 (later): Stage 3b phase 2: chatbot what-if wiring (optional auth, card and turn payloads, prompt block, fallback, chips); fixed a doctor note leaking from the best achievable into scenario replies; signed-out chat falls through to the normal chatbot. server-api 900 passed.
- 2026-12-13 (later): Stage 3b phase 3: chat what-if UI (card, status cards, pin & compare, auth/401 handling, scoped follow-ups); fixed scroll-follow after the skeleton swap and button font sizes. Playwright 17/17 at 1440/375. Paused for user review before phase 4.
- 2026-12-13 (later): Stage 3b phase 4: simulator page removed; best achievable + "Ask what if…" on the Risk Explorer; guidance on the Action Plan; docs and FR-06 updated. Viva prep doc (`docs/FYP_Viva_QA_Preparation_CardioXAI.doc`) still describes the simulator page (user's document, not changed).
- 2026-12-13 (later): Stage 3b phase 5: what-if parser eval (98.0% exact, 0 wrong numbers), reply guard, retrieval eval unchanged, browser QA 33/33; FR-06 table moved to canonical SRS numbering. Stage 3b complete.
