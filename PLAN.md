# CardioXAI work plan

Single running plan for the FYP. Read this at the start of every session ("continue with PLAN.md") and update it at the end.
Percentages are rough estimates of remaining work, not measurements.

Last updated: 2026-12-13 · Branch: `dev-wy` (includes the merge; pushed to `origin/dev-wy`)

## Overall progress: ~78%

| Stage | Status | Progress |
|---|---|---|
| 0. Merge `main` (Framingham clinician revamp) | Merged on `merge-main`, tests pass | 90% |
| 1. Fix local environment | Done | 100% |
| 2. Reminder notifications | In-app notifications done; email repeats fixed for local timezones; email processor not deployed | 80% |
| 3. Lifestyle simulator on Framingham | Old version works on separate patient model; redesign not started | 40% |
| 4. Appointments backend | Phases 1–3 coded: frontend on the real API (mock off by default), legacy demo reminders deleted; manual browser check and hours-editor UI pending | 90% |
| 5. Action plan accuracy (clinician review) | Phases 1–3 coded and tested (UI not yet clicked through in a browser); phase 4 A1–A3 (offline measurement) done, A4 baseline next | 80% |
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
- [ ] Move the simulator onto the Framingham FasterRisk card (same model as Risk Explorer), then remove the Kaggle patient model (`non_domain_dataset.py`, `non_domain_model.py`, `/predict/non-domain*`)
- [ ] Decide: reuse main's what-if endpoint (`POST /api/clinician/assessments/{id}/what-if`) for patients vs. keep the separate patient model
- [ ] Direct levers re-scored by the model: smoking, BMI
- [ ] Indirect levers with guideline-cited effect sizes: salt/exercise → systolic BP, diet → cholesterol (cite NICE NG136 etc.)
- [ ] Levers with no model input (sleep, stress): qualitative only, no number
- [ ] Tests for the simulator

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
  - [ ] Fix the template gaps found offline (after A4, phases C/D): smoking template suggests "a short walk" when exercise is off; templates break the AI's word limits (swap examples, titles, barrier plans with appended tactics); BP home check, weight-exercise and activity items don't quote the patient's value

### 6. Chatbot guideline corpus
- [x] Hybrid BM25 + dense retrieval, citations, app-help knowledge, streaming UI
- [x] 38-question eval: hit rate 84.2% → 100%, MRR 0.789 → 0.904
- [ ] Download manually (sites block automated download): Malaysian Tobacco CPG 2016, Malaysian Dietary Guidelines 2020, ESC 2021, ESC 2024, ACC/AHA 2019, AHA 2021
- [ ] Set `include_pages`, rebuild index, re-run eval

## Decisions
- Chatbot: when Malaysian and other guidelines disagree, name both. No extra LLM calls per message. Action plans use Malaysian sources only.
- Clinician side follows `main`'s Framingham model and routed `ClinicianApp`; patient side keeps its separate patient model until the simulator redesign (stage 3).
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
- Offline eval (templates, 27 cases): 25/27 cases meet every rule; the 2 failures are the smoking template's "short walk" when exercise is off (the exercise-off check only reads target and next step). Usefulness: word limits 5% pass, personal value 73%, driver coverage 79%. Not fixed yet.
- Stage 5 phase 3 UI not yet clicked through in a browser (server-api was not running this session).
- "Cleared on" in standing instructions shows the directive's `updated_at` (last save), not a separate clearance date; no column for it.
- Supabase was paused; restarted and fully migrated 2026-12-12 (plus `016_reminder_timezone.sql` later that day). There is no migration history table: migrations are applied by hand, so check the live schema before applying new ones.
- Risk numbers disagree between pages for the same patient: Risk Explorer 30% (Framingham FasterRisk card) vs What-If Simulator 66.7% (simulator calls the separate Kaggle patient model, which is not trained locally, so server-api falls back to a screening estimate). Downloading the Kaggle data would not fix it (still a different model); fixed by stage 3.
- Chatbot fallback (used only when OpenAI is unavailable) answered "How can I lower my blood pressure?" with text about the check-in questions; no sources shown.
- Action plan "Tailor your plan" dialog looked clipped on the left at step 5 (1440px wide); not yet confirmed by hand.
- Admin monitoring shows hard-coded demo numbers for ~10 s while the real data loads (labelled only "Loading"); should show a loading state instead of fake values.
- In-app reminder notifications only work while the app is open in a tab (no service worker / web push). Changes made on another device appear only after the patient returns to the tab or reloads.
- Login Enter-key fix committed (form submit runs the action; type check, lint, build pass) but not yet tried in a browser: check Enter on login, a wrong password, register and password reset.
- Test clinician and patient have no data yet, so patient/assessment detail pages were not exercised.

## Next actions
1. Stage 5: run the A4 baseline (`python -m scripts.eval_action_plans --cache-dir eval_cache` from server-api; set an OpenAI usage limit first); user review of phase 3 and its browser check (see checklist).
2. Stage 4: manual browser check of the real appointments flow; restore the hours & time-off editor UI.
3. Browser-check the Login Enter-key fix.
4. Click through the UI: chatbot, and generate an action plan for the test patient (needs an assessment first; also checks the token auth change).
5. Stage 2: deploy the reminder email processor.
6. Telegram reminders ("Connect Telegram" link, webhook Edge Function, `telegram` channel), if wanted.
7. Stage 3: simulator redesign.
8. UI polish: patient Action Plan page simplified 2026-12-12 to a calm, minimal look: quiet status row (draft/review text, Safety-checked, ghost Edit preferences / New plan); one primary review button level with the title; "Tailored to" as inline text; doctor notes docked as an inset footer of the header card ("Review note from Dr. …", "Ongoing advice from your doctor"; hidden when there is no note); goal as one muted line (days · N of M done this week · Helps with); Swap/Remove in a ⋯ menu with confirmation; "Sources (N)" toggle; "Remind me to recheck"; lighter top bar. Checked with screenshots (1280px, 390px, clinician review screen) using fictional preview data; not yet seen with real data. Other pages not polished yet.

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
