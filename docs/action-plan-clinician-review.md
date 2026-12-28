# Action plans: clinician review and standing instructions (stage 5)

Patients generate their own action plans (rules → AI → quality checks → assembly; see
`server-api/app/services/action_plan_*.py`). This stage lets the patient's doctor improve those plans in two ways:

1. **Standing instructions** (`patient_care_directives`): limits the doctor sets once per patient. Every plan
   generated afterwards follows them.
2. **Review** (`action_plan_reviews`, `action_item_feedback`): the doctor approves, edits, removes or adds items on
   one plan, with a reason code for each change. The reason codes are the ground truth for measuring plan accuracy.

Plans stay decision support for self-management. A review means "a doctor looked at this plan", not a diagnosis
or a prescription.

## Who is the patient's doctor

The doctor is the one in `doctor_patient_assignments` (migration 017, the same table appointments use). Every
clinician endpoint checks that the signed-in doctor is assigned to the patient.

Opening the doctor's Patients page gives each assigned app patient a clinical record (`patient_cases`, matched by
`linked_user_id`), so they are listed there too (`_add_app_patients` in `services/clinical.py`).

**Known limitation:** that record starts with the patient's name only. Their own check-ins are not copied into it, and
a record the doctor had already typed in for the same person is not merged with it.

## Data (migration `018_action_plan_review.sql`)

| Table / column | Purpose |
|---|---|
| `patient_care_directives` | One row per patient: `exercise_clearance` (`moderate` / `light` / `none`), `acknowledged_safety_flags`, `max_minutes`, `max_sessions`, `clinical_diet_tags`, `foods_to_avoid`, `diet_focus`, `topics_include`, `topics_exclude`, `follow_up_timing`, `doctor_note` |
| `action_plan_reviews` | One row per review: plan, doctor, `status` (`reviewed` / `reviewed_with_changes` / `please_book_visit`), `note_to_patient`, `reviewed_items_snapshot`, `reviewed_at` |
| `action_item_feedback` | One row per item decision: `verdict` (`ok` / `edited` / `removed` / `added`), `reason_codes` (`wrong_factor`, `wrong_number`, `unsafe`, `doesnt_fit`, `too_generic`), `comment`, `before_json`, `after_json` |
| `action_items.source`, `.locked` | `ai` / `template` / `doctor`; locked items can't be swapped or removed by the patient |
| `action_plans.review_status`, `.modified_since_review`, `.review_requested_at`, `.review_flags` | Current review state and why the plan is in the doctor's queue |

Each regeneration already inserts a new `action_plans` row (old plans are kept), so a review always points at one
plan version. The snapshot records exactly what the doctor approved, because swap and remove change items in place.

## Precedence when a plan is generated

Applied in `build_constraints` (`action_plan_constraints.py`), most important first:

1. **Acute safety override:**
   - **Very high BP:** the assessment's reading is 180/110 or higher (rules `exercise.no_exercise`). Result: no exercise.
   - **New "yes" answer:** a safety question answered "yes" that is not in `acknowledged_safety_flags`. Result: light activity only.

   If the doctor had cleared exercise (`moderate` or `light`), the clearance is **suspended**
   (`clearance_suspended`). With any directive in place, the plan goes back into the doctor's queue
   (`review_flags`: `very_high_blood_pressure`, `new_safety_answer`).
2. **Doctor's exercise clearance:**
   - `none`: no exercise actions.
   - `light`: light activity only, with no "ask your doctor which activity is safe" item, since the doctor already decided.
   - `moderate`: lifts the high-estimate restriction and the acknowledged "yes" answers.
3. **Doctor's caps:** `max_minutes` and `max_sessions` are ceilings. The plan uses the lower of the doctor's cap and the cap from the patient's own time and readiness answers.
4. **Rules and patient answers** (unchanged): readiness, time per day, diets, barriers.

**Diet:**
- `clinical_diet_tags` map to food and wording lists in `action_plan_rules.yaml` (`clinical_diet_tags`):
  `high_potassium`, `grapefruit_statin`, `insulin_hypoglycemia`, `fluid_restriction`.
- These lists and `foods_to_avoid` are checked in **every** item, whatever its pillar (`clinical_food`).
- The AI gets the lists and the checks block them.
- Template items lose matching examples, and a template is dropped if its main text matches.
- Potassium-based salt substitutes are blocked in every plan (`diet.always_forbidden_terms`), because the app
  cannot tell who has kidney disease or takes medicines that raise potassium.

**Topics:**
- `topics_exclude` removes a modifiable factor or everyday topic from the plan.
- `topics_include` makes sure an item for that factor or topic is in the plan, but only if it already applies to the patient. It never adds strength training when BP is high, or exercise when exercise is off.
- Safety items (`high_risk`, `bp_urgent`, `activity_safety`, `medicine_adherence`) can be neither excluded nor
  forced.

**Follow-up:** `follow_up_timing` replaces the guideline timing from the reading, except at 180/110 or higher, where "within one week" always stays.

**Never loosened:**
- Standing instructions never relax the checks on AI text: no medicine names, no diagnosis wording, no
  heart-rate targets, no alcohol as a benefit, no unsupported figures, no forbidden foods.
- The active directive is copied into `generation_metadata.care_directive` with each plan, for audit.

## Review flow (phases 2–3)

- **Review queue:** plans with `review_requested_at` set and status `not_reviewed`, ordered urgent BP, then high estimated risk, then the rest.
- **Item edits:**
  - A doctor-edited item gets `source = doctor` and `locked = true`, and its AI citations are cleared.
  - Its text gets structural checks only (see "Doctor edits" below); the AI text checks don't apply.
- **Locked items:**
  - The patient can't swap or remove them.
  - They carry over into each regenerated plan, count towards pillar coverage, and are never dropped by the item cap.
- **Patient changes after a review:** swapping or removing an unlocked item keeps the review and its snapshot, and sets `modified_since_review`.
- **Before any review:** patients see the plan straight away, labelled "Draft · Not yet reviewed by a doctor".
  "Ask my doctor to review" is idempotent. A patient without a doctor chooses a clinician first (same rule as booking).

## Phase 2 behaviour (implemented)

**Endpoints:**
- **Patient**
  - `POST /api/action-plans/{id}/request-review`
  - The plan response gains `review` (status, `reviewed_by`, `reviewed_at`, `note_to_patient`, `doctor_note`, `modified_since_review`, `clearance_suspended`), and each item gains `source` and `locked`.
- **Clinician** (`routers/clinician_action_plans.py`)
  - `GET /api/clinician/action-plans?status=`
  - `GET /api/clinician/action-plans/{id}`
  - `POST /api/clinician/action-plans/{id}/review`
  - `POST`, `PATCH` and `DELETE /api/clinician/action-plans/{id}/items[/{item_id}]`. For removals, reason codes go in the query string.
  - `GET` and `PUT /api/clinician/patients/{patient_id}/care-directives`

**Queue:**
- Shows only the latest plan per assessment.
- Order:
  1. `urgent`: the plan carries the `very_high_blood_pressure` flag, or exercise was turned off for very high BP, or the doctor's clearance is suspended
  2. `high_risk`: high estimated risk
  3. `routine`
- Within each group, the longest-waiting request comes first.

**Review:**
- Saves `reviewed_items_snapshot` and resets `modified_since_review`.
- With `reviewed` or `reviewed_with_changes`, items the doctor left untouched are logged as `ok`, so "approved
  unchanged" can be counted. `please_book_visit` logs no `ok` rows (asking for a visit says nothing about each item).
- An item that already has a feedback row on the plan is not logged again, so re-reviews don't double-count.

**Doctor edits:**
- Edited and added items get `source = doctor` and `locked`, and their citations are cleared.
- Only structural and acute-safety checks run: title, first step and goal not empty; a known pillar and factor;
  no exercise action (or activity instruction) while the reading is 180/110 or higher. A rejection returns 422
  with the issues.
- The AI-only checks are skipped (guideline-figure matching, heart-rate targets, medicine names and doses,
  diagnosis wording, salt substitutes, the doctor's own food limits): they guard against AI errors, not the
  doctor's clinical judgement.
- A "Helps with" tag the new text doesn't support is dropped, not rejected.

**Patient changes:**
- Locked items can't be swapped or removed (403).
- Swapping or removing an unlocked item after a review sets `modified_since_review` and keeps the review.

**Ask my doctor:**
- A patient without a doctor sends the clinician they chose as `doctor_id`, which is saved as their doctor (`appointments.assign_doctor`, same rule as booking). It returns 409 if the choice is missing or that clinician isn't taking new patients.
- A plan that is already waiting keeps its first request time.
- A reviewed plan is queued again only if the patient changed it since the review.

**Carry-over:**
- Regenerating copies the previous plan's locked items into the new plan, as written and with their schedules.
- They count for their pillar and are never cut by the item cap or "Start small". The one exception: a doctor's
  exercise item is left out while exercise is off for BP of 180/110 or higher.

**Food limits:**
- If the doctor's food limits block every template for a pillar, a neutral item that names no food fills it
  ("Follow your doctor's food advice"), so no pillar is left empty.

**Exercise clearance:**
- `acknowledged_safety_flags` is saved exactly as sent: the review screen shows the patient's "yes" answers as
  checkboxes and the doctor ticks the ones they know about. An unticked "yes" answer still suspends a clearance.
- The safety answers live in the action plan questionnaire, not the risk assessment, so that is where they are read from.
- Clearance `none` below 180/110 gives `restricted_reason = doctor_instruction` (the patient's no-exercise note
  names the doctor); at 180/110 or higher the reason is `very_high_blood_pressure`.

**Doctor limits on the patient's plan:** `constraints.doctor` also carries the doctor's caps (`max_minutes`,
`max_sessions`) and `why`, the doctor's lines of `constraints.why` (clearance, caps, diet tags, foods, follow-up),
so the app can show them under "From your doctor". These three fields are left out of the AI's context
(`PROMPT_EXCLUDE`).

## Phase 3 UI (implemented)

**Clinician (`frontend/src/pages/domain-expert/reviews/`, API client `reviewsApi.ts`):**
- `/reviews`: queue with tabs Waiting / Reviewed / With changes, in server order (max-w-6xl, like the patient pages); flags in plain
  words. Sidebar item "Plan reviews" with the waiting count; a "N plans waiting" card on Home.
- `/reviews/:planId`: patient context (estimate, inputs, risk factors with SHAP rank, "yes" safety answers with
  acknowledgement state, preferences, standing-instruction summary) and the plan by pillar.
  - Edit / Add dialog (title, first step, goal, why, "if it gets hard"); reason codes required on edit and remove,
    optional on add; 422 issues shown inline. Remove sends reason codes in the query string.
  - "Finish review": saved as `reviewed`, or `reviewed_with_changes` when any item was edited, added or removed
    since the last review; optional note. The "ask the patient to book a visit" outcome was removed from the UI
    (server-api still accepts `please_book_visit`; the patient page still shows it with "Book appointment").
  - Standing instructions slide-over: all directive fields, explicit acknowledgement checkboxes, "Cleared on"
    (the row's `updated_at`), guard against closing with unsaved changes.

**Patient (`frontend/src/pages/patient/action-plan/`):** review status line in the plan header (draft + "Ask my
doctor to review", waiting, reviewed by, visit requested + "Book appointment", changed since review + "Ask for
another review"); suspended-clearance notice; "From your doctor" card (review note, standing note); doctor lines
grouped under "Why these limits?"; locked doctor cards without Swap/Remove; no-exercise note by reason.

## Auth

- **Patient endpoints:** every `/api/action-plans` endpoint takes the identity from the bearer token (`services/auth.py`). A `user_id` sent by older clients must match the token (403 otherwise).
- **Clinician endpoints:** they will also require `DOMAIN_EXPERT` and an assignment to the patient (`ensure_assigned_doctor`).

## Measuring accuracy (phase 4)

- **Doctor-judged accuracy:**
  - share of AI items approved unchanged
  - edit and removal rates per reason code, factor and pillar
- **Eval script:** `scripts/eval_action_plans.py` gains must-include and must-not-include rules per case, and compares three runs:
  - baseline
  - plus standing instructions
  - plus the rule and prompt fixes chosen from the most common reason codes
