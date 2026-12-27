# Linking clinicians and patients through the action plan

**Shared care plan: design and work split for Subtitle 1 (clinician) and Subtitle 2 (patient)**
Prepared 20 November 2026 · Yen Hua Shen and Heng Wen Yang

---

## 1. Why we are doing this

At AP1 the panel said the clinician module and the patient module are only weakly linked. Right now they don't connect at all:

| | Clinician module (Yen, `revamp/fasterrisk`) | Patient module (Wen Yang, `dev-wy`) |
|---|---|---|
| Who | Domain expert / clinician | General user (patient) |
| Patient identity | `patient_cases` record created by the clinician | `auth.users` login |
| Risk result | `prediction_results`: clinician-measured inputs, estimated 10-year CVD risk, clinical review with action taken and follow-up date | `assessments`: self-reported or estimated inputs |
| Plan | Clinical review only (`clinical_action`, `follow_up_on`) | LLM action plan (`action_plans`, `action_items`) with rule-based fallback, and reminders |
| Link between them | **None**: no column ties a `patient_cases` row to a patient login | |

The action plan is the natural bridge. It already turns a risk result into concrete steps, with a status and a way to measure each one.

## 2. The idea in one paragraph

The action plan becomes a **shared care plan**. A patient links their app account to their clinician's record with an invite code and explicit consent. The clinician sets one to three goals after signing off an assessment. The goals appear at the top of the patient's plan, and the LLM writes the everyday steps for them. The follow-up date becomes a reminder. The patient's progress and home readings flow back to the clinician's patient page.

The clinician decides what to work on, the AI explains how, and the patient reports how it is going.

```mermaid
sequenceDiagram
    participant C as Clinician (Yen's module)
    participant S as server-api + Supabase
    participant P as Patient (Wen Yang's module)
    participant L as LLM

    C->>S: Create invite code for patient record
    C-->>P: Gives code (in clinic / printed report)
    P->>S: Enter code + tick consent
    S-->>C: "Linked to app" shown on patient page
    C->>S: Sign off assessment + set goals + follow-up date
    S->>L: Generate plan steps (goals are fixed input)
    L-->>S: Steps per goal + AI suggestions
    S-->>P: Plan: "From Dr X" goals, AI steps, follow-up reminder
    P->>S: Check-ins, item status, home BP readings
    S-->>C: Goal progress + self-reported readings on patient page
```

## 3. Design principles

1. **Consent first.** Nothing is shared until the patient enters the code and agrees. The patient can stop sharing at any time. This matters under Malaysia's Personal Data Protection Act 2010.
2. **Clinician goals outrank AI.** Clinician goals are fixed. The LLM writes steps for them but never changes, removes or contradicts them. The existing prompt rule against recommending medication stays.
3. **Source is always visible.** Every item shows where it came from: "From Dr X", "AI suggestion" or "Suggested plan" (the rule-based fallback). This is the same idea as the `Goal` and `CarePlan` resources in HL7 FHIR, the health-record standard, which record who set each goal and who wrote the plan.
4. **One risk number per screen.** Once an account is linked, the patient sees the clinician's latest signed-off estimated 10-year CVD risk, with its date, as the main figure. Their own check is shown separately as "your own check". This avoids a patient seeing 8% at home and 19% from their doctor with no explanation.
5. **Nothing is deleted.** This follows the clinician module's rule: goals are stopped or marked achieved, links are revoked, and everything stays for audit.
6. **No free chat.** Goals and short structured notes only. Free chat implies doctors will reply quickly and adds liability.
7. **Same wording on both sides.** Say "estimated 10-year CVD risk", not "risk score", following the AP1 panel comment. "Score" is only for the FasterRisk points card.

## 4. Features

### 4.1 Account linking (prerequisite)

**Clinician side (Yen)**
- The patient page gets an **Invite to app** button. It shows a 6-character code (no ambiguous characters such as 0/O or 1/I), valid for 7 days and single-use. The code also prints on the clinical report.
- The patient header shows the link status: *Not linked* / *Invite sent (expires …)* / *Linked since …* / *Patient stopped sharing on …*.
- The clinician can end the link, with a reason.

**Patient side (Wen Yang)**
- A **Connect to my clinician** screen with a code field and a consent checkbox. Suggested consent text: "I agree to share my action plan progress and the readings I log with Dr X at [clinic]. I can stop sharing at any time in Settings."
- After linking, the screen shows the clinician's name and the date linked, with a **Stop sharing** button.

**Rules**
- One active link per patient account and per patient record (enough for the FYP).
- Allow 5 wrong code attempts per account per hour, then block further attempts.
- Archiving a patient on the clinician side automatically ends the link, and the patient is told: "Your clinic has closed this record."
- After the patient stops sharing, data already shared stays in the clinician's record for audit. Nothing new is shared after that.

### 4.2 Clinician goals in the plan

**Clinician side (Yen)**
- When reviewing or signing off an assessment, the clinician can add one to three goals from templates:

| Category | Example goal text | Optional target |
|---|---|---|
| Blood pressure | Keep BP below 140/90 | 140 / 90 mmHg |
| Smoking | Stop smoking | 0 cigarettes/day |
| Activity | Walk 30 minutes, 5 days a week | 150 min/week |
| Weight | Lose 3 kg | kg |
| Cholesterol | Lower total cholesterol | mmol/L |
| Glucose | Keep fasting glucose in range | mmol/L |
| Medicines | Take BP medicine every day as prescribed | – |
| Other | Free text (max 120 characters) | – |

- Each goal stores who set it, the assessment it came from, an optional due date and a status (`active` / `achieved` / `stopped`).

**Patient side (Wen Yang)**
- Goals appear at the top of the plan with a "From Dr X" label and a lock icon. The patient can't delete or edit them, only check in on them.
- If an account is linked but has no goals yet, show the plan as it works today, with: "Your clinician hasn't set goals yet."

### 4.3 AI writes the steps for each goal

- **Change to `generate_action_plan` (Wen Yang):** for linked patients, load the active goals and add them to the prompt.
- **Prompt rules to add:**
  - "The following goals were set by the patient's clinician. Treat them as fixed. For each goal, write one to two items with a next_step, specific_examples and a measure that support it. Never change, weaken or contradict a clinician goal."
  - "Do not set numeric clinical targets yourself; use only the targets given."
- **Linking items to goals:** each AI item supporting a goal stores that goal's ID. Items not tied to a goal are labelled "AI suggestion".
- **Regenerating the plan replaces only AI items.** Clinician goals live in their own table (`care_goals`, see below), so regenerating the plan never removes them.
- **Safety check after generation:** drop any item that mentions medication changes, keeping the current rule. If the LLM fails, the rule-based fallback still shows the goals and adds template steps.

### 4.4 Follow-up becomes a reminder

- When the clinician sets `follow_up_on` on a linked patient's review, create a reminder in `public.reminders` for the patient. Suggested title: "Follow-up with Dr X". Set `linked_item = 'follow_up:<result_id>'`.
- Wen Yang's reminder and email processor then handles it as usual.
- If the clinician changes the date, update the same reminder; don't create a second one.

### 4.5 Progress back to the clinician

**Patient side (Wen Yang)**
- A check-in on each goal: *Done / Partly / Not this week*, an optional number (for example, walks completed) and an optional short note.
- Home readings (BP, weight, optionally glucose) go to `patient_measurements` with `source = 'self_reported'`. The clinician's pre-fill already labels where each value came from and flags old values.

**Clinician side (Yen)**
- A **Care plan** panel on the patient page shows each goal, its status, the latest check-in, and adherence over the last 4 weeks (for example, "9 of 12 check-ins done").
- Self-reported readings appear in the Readings table tagged *Self-reported*.
- Optional, if there is time: the overview page shows "Linked patients with no check-in in 14 days".

## 5. Database changes (one new migration)

```sql
-- Link a patient login to a clinician's patient record, with consent.
create table if not exists public.patient_case_links (
  link_id uuid primary key default gen_random_uuid(),
  patient_case_id uuid not null references public.patient_cases(patient_case_id),
  patient_user_id uuid not null references auth.users(id),
  consent_text_version text not null,
  linked_at timestamptz not null default now(),
  revoked_at timestamptz,
  revoked_by uuid,                -- patient or clinician
  revoke_reason text
);
create unique index if not exists uq_active_link_case
  on public.patient_case_links(patient_case_id) where revoked_at is null;
create unique index if not exists uq_active_link_user
  on public.patient_case_links(patient_user_id) where revoked_at is null;

create table if not exists public.patient_link_invites (
  invite_id uuid primary key default gen_random_uuid(),
  patient_case_id uuid not null references public.patient_cases(patient_case_id),
  code text not null unique,
  created_by uuid not null references public.user_profiles(user_id),
  expires_at timestamptz not null,
  used_at timestamptz,
  used_by uuid references auth.users(id)
);

-- Goals set by the clinician; kept separate so plan regeneration never removes them.
create table if not exists public.care_goals (
  care_goal_id uuid primary key default gen_random_uuid(),
  patient_case_id uuid not null references public.patient_cases(patient_case_id),
  source_result_id uuid references public.prediction_results(result_id),
  set_by uuid not null references public.user_profiles(user_id),
  category text not null check (category in
    ('blood_pressure','smoking','activity','weight','cholesterol','glucose','medication_adherence','other')),
  goal_text text not null,
  target_value numeric,
  target_unit text,
  due_on date,
  status text not null default 'active' check (status in ('active','achieved','stopped')),
  status_reason text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.care_goal_checkins (
  checkin_id uuid primary key default gen_random_uuid(),
  care_goal_id uuid not null references public.care_goals(care_goal_id),
  patient_user_id uuid not null references auth.users(id),
  result text not null check (result in ('done','partly','not_done')),
  value numeric,
  note text check (char_length(note) <= 280),
  checked_in_at timestamptz not null default now()
);

-- AI items can point at the clinician goal they support; label where each item came from.
alter table public.action_items
  add column if not exists care_goal_id uuid references public.care_goals(care_goal_id),
  add column if not exists source text not null default 'ai'
    check (source in ('ai','rule_based'));
```

Every link, unlink, goal change and check-in should also go to `activity_logs`, as the clinician module already does.

## 6. API endpoints

| Owner | Method and path | Purpose |
|---|---|---|
| Yen | `POST /api/clinician/patients/{id}/invite` | Create or refresh an invite code |
| Yen | `POST /api/clinician/patients/{id}/unlink` | End the link (reason required) |
| Yen | `GET` / `POST /api/clinician/patients/{id}/goals` | List and add goals |
| Yen | `PATCH /api/clinician/goals/{goal_id}` | Mark a goal achieved or stopped (reason) |
| Yen | `GET /api/clinician/patients/{id}/care-plan` | Goals, check-ins, adherence |
| Wen Yang | `POST /api/patient/link` | Redeem a code with consent |
| Wen Yang | `POST /api/patient/link/revoke` | Patient stops sharing |
| Wen Yang | `GET /api/patient/care-team` | Linked clinician, active goals, next follow-up |
| Wen Yang | `POST /api/patient/goals/{goal_id}/check-in` | Log progress |
| Wen Yang | `POST /api/patient/readings` | Home readings to `patient_measurements` |
| Wen Yang | `POST /api/action-plans/generate` (changed) | Include active goals in the prompt |

**Known limitation:** today the API trusts the `clinician_id` / `user_id` sent by the frontend. For these endpoints, at least check that the user's role matches the endpoint. Ideally, read the user from the Supabase login token (JWT) on the server. If that isn't done in time, say so at the viva as future work.

## 7. Edge cases

| Situation | Behaviour |
|---|---|
| Patient not linked | Plan works exactly as today |
| Code expired, already used or wrong | Clear message; 5 tries per hour |
| Patient record archived | Link ends automatically, active goals are stopped, and the patient is told |
| Assessment the goals came from is later marked "entered in error" | Goals stay (they belong to the patient) but show a warning so the clinician can review them |
| Clinician stops a goal | It disappears from the patient's plan, with a note "Stopped by Dr X" |
| Patient stops sharing | No new check-ins or readings are shared; past data stays for audit |
| LLM fails | Rule-based fallback; clinician goals still shown with template steps |
| Patient's own check differs from the clinician's | Show the clinician's signed-off risk as main, labelled with its date; patient's check labelled "your own check" |

## 8. Work split and order

**M0: merge preparation (both, first).** The two branches' migrations clash:
- `dev-wy` has two files numbered 004, two numbered 005 and two numbered 006.
- `dev-wy` 007–011 and `revamp/fasterrisk` 007–013 use the same numbers for different changes.

Agree one order, renumber, then merge both branches into `main`, before anyone adds the new migration.

| Milestone | Yen (clinician) | Wen Yang (patient) | Done when |
|---|---|---|---|
| M1 Linking | Invite code, link status, unlink | Code entry, consent, stop sharing | A test patient links and unlinks; both sides show the right status |
| M2 Goals | Goal templates in the review form, goal list | Goals at top of plan, locked | A goal set by the clinician appears in the patient plan |
| M3 AI steps | – | Prompt with fixed goals; items tied to goals; regenerate keeps goals | Regenerating 5 times never changes or removes a clinician goal |
| M4 Follow-up | Create or update the reminder on review save | Reminder shows and sends | Changing the follow-up date updates one reminder |
| M5 Progress | Care plan panel, self-reported readings tag | Check-ins, home readings | A check-in and a BP reading show on the clinician page |
| M6 Tests and demo | API tests for invite, goals, care plan | API tests for link, check-in, prompt input | Both test suites pass; demo script runs end to end |

## 9. Demo script for the viva (about 3 minutes)

1. The clinician opens a patient, signs off an assessment (estimated 10-year risk 19%, high), adds the goals "Keep BP below 140/90" and "Walk 30 min, 5 days a week", sets a follow-up in 3 months, and clicks **Invite to app**.
2. The patient enters the code, ticks consent, and sees the plan: two "From Dr X" goals at the top, AI steps under each, and a follow-up reminder.
3. The patient logs two walks and a home BP of 138/86.
4. Back on the clinician page: the care plan panel shows progress, and the home BP appears as *Self-reported*. The next assessment's pre-fill offers it, labelled with its source.

This answers the panel's "weak link" comment directly, and shows human-in-the-loop AI: the clinician sets the goals and the AI only explains them.

## 10. Decisions we need to make together

1. **Should the clinician approve AI items before the patient sees them?**
   - Safer, and a stronger human-in-the-loop story.
   - But patients without a linked clinician still need to see their plan straight away.
   - Suggested compromise: no approval step, but the clinician can **hide** an AI item, and the patient then sees "Hidden by your clinician".
2. **One clinician per patient, or more?** Suggest one for the FYP.
3. **Which home readings?** Suggest BP and weight first; glucose only if time allows.
4. **Goal template list:** is the list in 4.2 enough? Worth checking with Dr Nor Ashikin.
