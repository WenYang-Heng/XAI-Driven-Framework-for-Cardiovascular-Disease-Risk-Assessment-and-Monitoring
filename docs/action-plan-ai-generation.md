# Action plans: improving AI generation (stage 5, phase 4)

Goal: plans that cover the patient's risk drivers, are specific and personal, and stay inside every safety
limit, with before/after numbers for the viva and AI spend under RM 5 (target ≈ RM 1.20).

## Starting point

**Last real-AI eval** (2026-11-21, 17 synthetic cases, `gpt-4.1-mini`, an older prompt version):

| Measure | Result |
|---|---|
| Limit violations in final plans | 0 |
| Check failures (91 AI items) | barrier tactic 12 (auto-fixed), medication 2, forbidden food 1 |
| AI rewrites / template replacements | 1 / 2 |
| SHAP drivers with an action | 47 / 57 (82%) |

**Findings that shape the plan:**

- **Coverage misses come from the plan's structure, not the AI.**
  - The template-only run (2026-12-12) misses the same drivers: `risk_high` covers 3 of 6.
  - `HIGH_SHAP` has 6 modifiable drivers, plus the high-risk follow-up and the medicine item, but `plan.max_items` is 6 and each item carries one `factor_key`.
  - Fixing this needs merged items or a higher cap (decision C0). A better prompt won't fix it.
- **The AI decides things code already decides.** Pillar, sessions, days, `helps_with` and `factor_key` are chosen by the AI, then corrected by `compose_plan`, `_normalise_plan` and `cover_barriers`. All 12 barrier failures come from this.
- **Usefulness isn't measured.** The checks show plans are safe, but nothing shows they are specific or personal.
- **Knowledge gaps.**
  - No Malaysian source is indexed for diet (MDG 2020) or smoking (Tobacco CPG 2016), and none exists in the corpus for exercise.
  - The 40 food swaps are AI-drafted and not reviewed.
- **The current prompt has no real-AI result.** The 12 Dec run was offline only.

## Current pipeline (for reference)

```text
action_plan_service.generate_action_plan
  ├─ build_constraints                      rules + preferences + doctor directive
  ├─ action_plan_ai_service.generate_ai_action_plan
  │    1 call: system prompt + context JSON + excerpts (≤10) → strict JSON schema, ≤6 items
  ├─ _quality_review                        per item: strip refs → review_item → 1 AI rewrite → template
  ├─ _normalise_plan                        required habits, doctor includes, clinical_guard, carried locked
  │    └─ compose_plan                      pillar coverage, ranking, max_items, start small
  └─ cover_barriers                         re-tags helps_with, appends tactic text
fallback: generate_fallback_plan = templates for each (factor, pillar) → compose_plan → cover_barriers
```

## Principles

- Code decides the plan's structure: which items, pillars, goals, barriers, numbers and sources. The AI writes only the text.
- One source of truth for item selection: the new planner and the template fallback share the same `compose_plan` path.
- Build and debug offline first. Cache AI responses on disk. Log real token usage.
- Each phase ends with an eval run compared with the previous one, using the same cases and the same cache directory.
- Out of scope: fine-tuning, a bigger model, and few-shot examples.

---

## Phase A: measurement (offline, no AI spend except A4)

### A1. Usefulness checks: new `app/services/action_plan_usefulness.py`
These checks never block or replace items. They score plans for the eval and for D3.

| Code | Applies to | Rule |
|---|---|---|
| `no_personal_value` | items for a flagged factor with a value | `reason` contains the patient's value or category (e.g. "145/92", "smoke", BMI band) |
| `no_local_food` | diet items | `specific_examples` or `next_step` name at least one food from the food swap list or `usefulness.local_foods` |
| `vague` | all items | no phrase from `usefulness.vague_phrases` ("eat healthy", "exercise more", "be active", "reduce stress") |
| `too_long` | all items | word limits per field, the same numbers as the prompt's length rules |
| `goal_mismatch` | repeating items | `target` and `next_step` share the activity word (walk / water / BP reading …) |

Plan-level measures:
- `driver_coverage`: SHAP drivers with an item, counting `also_covers` (see C0)
- `barrier_coverage`
- `pillar_coverage`
- `ai_share`: items with `source == "ai"`

**Files**
- `action_plan_rules.yaml`: new `usefulness:` block (vague phrases, local foods, word limits). Move the prompt's length numbers here and build that part of the prompt from it, so the prompt and the check can't drift apart.
- `action_plan_factors.py`: each `RiskFactor` exposes a `personal_terms()` helper that lists the strings counting as the patient's value. Check which fields `RiskFactor` already carries first.
- `action_plan_service.generate_action_plan`: save `metadata["quality"]["usefulness"] = score_plan(...)`.

**Tests:** new `tests/test_action_plan_usefulness.py`. One passing and one failing fixture per code, plus the plan-level measures on a hand-built plan.

### A2. Eval cases with must / must-not rules: `scripts/eval_action_plans.py`
- `Case` gains `must: list[Rule]`, `must_not: list[Rule]` and an optional `directive`. Rules go in a new `scripts/eval_rules.py`:
  - `HasFactor(key, pillar=None)`
  - `NoPillar(pillar)`
  - `TextMatches(regex, pillar=None)`
  - `TextAbsent(regex)`
  - `MaxItems(n)`
  - `LockedKept(title)`
  - `FirstItem(factor_key)`
- Directive cases monkeypatch `action_plan_directives.load_directive`, the same way `storage.get_patient_assessment_with_input` is patched now.
- Existing 17 cases get rules too. Example: `restricted_very_high_bp` → `NoPillar("exercise")`, `FirstItem("bp_urgent")`, `TextAbsent(r"\bwalk")`.
- New cases:

| Case | Key rules |
|---|---|
| `many_drivers_start_small` | 3 items; top 3 drivers covered |
| `doctor_no_exercise` | no exercise; activity question not repeated |
| `doctor_low_salt_low_sugar` | `TextAbsent(kicap|sambal|teh tarik|kuih …)`; salt-substitute absent |
| `doctor_include_weight_exclude_alcohol` | `HasFactor("weight")`, no alcohol item |
| `doctor_locked_item` | locked item kept, first in its pillar |
| `missing_values` | missing-inputs habit present; no invented cholesterol value |
| `smoker_only_low_risk` | smoking habit present; no exercise restriction text |
| `vegetarian_high_chol` | no meat or fish; cholesterol diet item present |
| `yes_safety_answer_acknowledged` | light activity allowed once the doctor acknowledges |
| `score_card_assessment` | `SCORE_CARD` explanation path (Framingham card drivers) |

- New CLI flags:
  - `--cases name1,name2`
  - `--cache-dir PATH`
  - `--replay-only` (fail on a cache miss, so debugging is guaranteed free)
  - `--max-cost-rm X`
  - `--generator legacy|slots`
- New CSV columns: `must_failed`, `must_not_failed`, the usefulness codes, `driver_coverage`, `ai_share`, `input_tokens`, `cached_input_tokens`, `output_tokens`, `cost_rm`.

### A3. Response cache and token log: `action_plan_ai_service.py`
- All `client.responses.create` calls go through one helper, `_create(**request)`.
  - If `ACTION_PLAN_AI_CACHE_DIR` is set, the key is the sha256 of `json.dumps(request, sort_keys=True)`.
  - A cache hit returns the stored `{output_text, usage}`; a miss calls the API and writes the file.
  - The directory is only for eval/dev and is git-ignored. Synthetic cases only: no real patient data in it.
- Usage (input, cached input and output tokens) is gathered for each plan generation. It is returned in `metadata["ai_usage"]` (counts only, no text) and read by the eval.
- Pricing constants live in the eval script with a date comment. Check them against OpenAI's pricing page before the first run.

**Tests:** cache hit/miss with a fake client; the usage sum; no prompt text is logged.

### A4. Baseline run
`python -m scripts.eval_action_plans --generator legacy --cache-dir eval_cache/` on all 27 cases.
- Set the OpenAI usage limit before this run.
- The output CSV is the "before" column for the viva.
- Use the measured cost per plan to re-check the budget table below.

---

## Phase B: knowledge

| Task | Files | Notes |
|---|---|---|
| **B1** MDG 2020 + Tobacco CPG 2016 | `app/knowledge/guidelines/` (manual download), `guideline_sources.py` (`include_pages`, `page_offset`), `scripts/build_guideline_index.py`, `tests/rag_eval/questions.json` (+ diet and smoking questions), `scripts/eval_retrieval.py` | Shared with stage 6. Retrieval hit rate must not drop |
| **B2** WHO fallback (**decision**) | `action_plan_ai_service._guideline_excerpts`: source filter per factor (`PLAN_SOURCES_BY_FACTOR`: activity / sitting / strength → Malaysian + `who_pa_2020`; smoking → Malaysian + `who_tobacco_2024`) | Only if approved. Record it in PLAN.md Decisions |
| **B3** Behaviour-change techniques | `action_plan_rules.yaml` `barriers.<b>.techniques: [{bct: "1.4", name: "Action planning", hint: "…"}]`, `best_pillars: [...]`; `BarrierTactic` model + `build_constraints` | Source: BCT Taxonomy v1 (Michie et al., 2013). `keywords` stay for the check. The planner (C2) uses `best_pillars` and `hint` |
| **B4** Food swap review | `app/data/malaysian_food_swaps.json` | You review the dish names and halal/vegetarian tags, then set `reviewed: true`. Optional: `sodium_mg` / `sugar_g` from MyFCD with a source; those numbers join `numbers_allowed` |

---

## Phase C: code plans the items, the AI writes them

### C0. Coverage decision (**decision**, before C2)
| Option | Change | Trade-off |
|---|---|---|
| **a. Merged items (recommended)** | Planner merges drivers that share a pillar into one item (cholesterol + glucose + weight → one diet item) and records `also_covers: [...]` in `item_meta` (no migration) | Cards need an "Also helps with" line (frontend types + card + clinician review) |
| b. Higher cap | `plan.max_items` 6 → 8 when there are ≥ 5 drivers | Longer plans; works against "start small" and the calm UI |
| c. Accept | Report coverage as "top-N drivers" | No change; weakest viva story |

### C1. Share item selection with the template path: `action_plan_fallback_service.py`
- Move the body of `generate_fallback_plan` (candidates → `compose_plan` → `cover_barriers`) into `compose_template_items(assessment, assessment_input, preferences, constraints, carried) -> list[dict]`.
- That function also takes over what `_normalise_plan` adds after the AI: required habits, doctor includes, `clinical_guard`, and locked items carried over.
- `generate_fallback_plan` and the planner both call it.
- `_normalise_plan` stays as a safety net. It must be idempotent on an already-composed plan; add a test for that.

### C2. Planner: new `app/services/action_plan_planner.py`
```python
@dataclass
class PlannedItem:
    slot_id: str                 # "s1".."s6"
    factor_key: str
    pillar: Pillar
    also_covers: list[str]       # C0 option a
    priority: str
    goal: tuple[str, int, list[str]]  # target size, sessions, days from the template (already capped)
    barrier: str | None          # one barrier per item, from best_pillars, every chosen barrier used once
    technique_hint: str | None   # B3
    excerpts: list[dict]         # refs G1.. for this slot only
    numbers_allowed: set[str]
    personal_terms: list[str]    # A1 helper
    template: dict               # the full vetted template = default text and fallback
    locked: bool                 # carried doctor item: never sent to the AI
    ai_writable: bool            # False for locked, medicine_adherence, bp_urgent, activity_safety

def plan_items(assessment, assessment_input, preferences, constraints, carried) -> list[PlannedItem]
```
**Steps:**
1. `compose_template_items` gives the skeleton.
2. Merge drivers (C0).
3. Assign barriers: greedy by `best_pillars`, with each chosen barrier used at least once.
4. Retrieve excerpts for each slot. One `search_guidelines` call with one query per slot (`EXCERPTS_PER_FACTOR` stays 2).
5. Compute the allowed numbers for each slot.

### C3. AI writes text for each slot: `action_plan_ai_service.py`
- New `generate_ai_item_texts(planned, context) -> (title, summary, {slot_id: ItemText})`. It makes one call and sends only the slots where `ai_writable` is true.
- **Schema:** `items[]` with `slot_id` (enum of the slots sent) plus `title, factor, difficulty, reason, timeframe, specific_examples, next_step, barrier_plan, measure, target, source_refs`. `target` describes the given goal size; it never sets a new one.
- **Removed from the schema:** `factor_key`, `pillar`, `priority`, `sessions_per_week`, `suggested_days`, `helps_with`. Code sets these from the slot.
- **Context per slot:** factor label, the patient's value, pillar, goal (size, sessions, days), barrier + technique hint, the slot's excerpts, allowed numbers, and the template's title as an "example of tone".
- **Prompt** `_system_prompt_slots()`: keep the writing, local-food, length, safety, diet-preference, intensity-wording and forbidden-term rules. Remove the pillar, goal, cap and barrier-assignment rules, which code now enforces. Bump `PROMPT_VERSION`.
- **Merge:** slot text overrides the template's text fields. A missing slot, an unknown `slot_id` or a duplicate falls back to the template. Then `source = "ai"`.
- **Switch:** env `ACTION_PLAN_GENERATOR=legacy|slots`, default `legacy` until the C eval passes the success criteria. Then flip the default and delete the legacy path in a separate commit.

### C4. Service wiring: `action_plan_service.py`
- `generate_action_plan`: when the generator is `slots`, the flow is `plan_items` → `generate_ai_item_texts` → merge → `_quality_review` (unchanged API, but rewrites go to `generate_ai_alternative_item` for that slot, with the slot's goal and barrier) → `_normalise_plan` (safety net) → save.
- `_pop_extras` stores `also_covers` in `item_meta`.
- `swap_action_item`: the alternative keeps the slot's goal, barrier and excerpts. Only the text changes.
- Metadata additions: `generator`, `slots` (`slot_id` → factor/pillar/barrier, no text) and `ai_usage`.

### C5. Frontend (only if C0 option a)
- `also_covers?: string[]` in the patient and clinician action plan types.
- One muted "Also helps with: …" line on the patient card and the clinician review item.
- Type check, lint and build.

### C6. Tests
| File | Cases |
|---|---|
| `tests/test_action_plan_planner.py` (new) | `HIGH` case covers all 6 drivers (with merges); start small → 3 slots; exercise off → no exercise slot and `bp_urgent` first; doctor include/exclude; locked item kept and never sent; every barrier assigned once; slot numbers ⊆ allowed; template-only output = `generate_fallback_plan` output |
| `tests/test_action_plan_ai_slots.py` (new, fake client) | Schema has no structural fields; missing/unknown/duplicate slot → template; locked/medicine slots not in the request; merged text keeps the slot's goal/days/helps_with |
| existing `test_api_action_plans.py`, `test_care_directives.py`, `test_clinician_review.py`, `test_fallback.py` | Pass with both `legacy` and `slots` (parametrise the generator fixture) |

Then: `python -m scripts.eval_action_plans --generator slots --cache-dir eval_cache/` on all cases.

---

## Phase D: cost and retries

### D1. Repair items in code before rewriting them: `action_plan_quality.py`
- `Issue` gains `severity: "repairable" | "unsafe"`.
  - Unsafe: `medication`, `diagnosis`, `salt_substitute`, `alcohol_benefit`, `exercise_not_allowed`, `heart_rate`.
  - Repairable: `forbidden_food`, `clinical_food`, `unsupported_figure`, `minute_cap`, `session_cap`.
- New `repair_item(item, issues, constraints) -> dict | None`:
  - drop the offending `specific_examples` entry
  - drop the offending sentence from `reason` / `barrier_plan` when at least one sentence is left
  - clamp minutes with `_fit_exercise`
  - re-check; return None if anything still fails
- In `_quality_review`, the order becomes: unsafe → template right away (no rewrite call); repairable → `repair_item` → rewrite → template.
- Report the new `repaired` count in quality and in the eval CSV.

**Tests:** each repairable code is repaired; each unsafe code goes straight to the template; no AI call (fake client asserts zero calls).

### D2. Plan cache: dropped
Reusing a plan when the inputs haven't changed would undo the patient's "New plan" button, which is the only time the inputs stay the same. The eval cache (A3) already makes repeated runs free. Revisit only if automatic regenerations appear, e.g. after a doctor's edit.

### D3. Retry only failing slots: `action_plan_service.py`
- Env `ACTION_PLAN_MAX_ATTEMPTS` (default 1 in the app; the eval uses 3 on hard cases).
- After `_quality_review`, slots that fail the A1 checks `no_personal_value`, `vague`, `no_local_food` or `goal_mismatch` are rewritten again. One call carries all the failing slots, with each slot's feedback via `usefulness.describe`. Stop after N attempts, keeping the best-scoring text per slot.
- Unlike a full best-of-N, this only pays for the failing slots.

**Tests (fake client):** 1 attempt = no retry; a failing slot is retried once with feedback; the best text is kept; passing slots are never re-sent.

### D4. Final eval
Three runs on the same cases: `legacy` (A4), `slots`, and `slots` + D1/D3 with `--max-attempts 3`. Results go to the docs and the viva table.

---

## Phase E: doctor feedback loop (after real reviews exist)
- **E1.** `scripts/reason_code_report.py`: a read-only query through `storage`. It counts reason codes by factor × pillar × source (ai / template) × generator. Counts only, no patient data.
- **E2.** For each common code, add a rule or check ("too generic" → `usefulness.vague_phrases`; "wrong number" → allowed numbers; "doesn't fit" → preference checks). Log each change in this doc with the count that motivated it.
- **E3.** Items doctors approved unchanged become candidate templates, exported for manual review. Never promoted automatically.

---

## Order, dependencies, effort

```text
A1 ─┐
A2 ─┼─ A3 ─ A4 (first spend) ─┐
B3, B4 (no downloads) ────────┤
C0 decision ─ C1 ─ C2 ─ C3 ─ C4 ─ C5 ─ C6 ─ C eval ─ D1 ─ D3 ─ D4
B1 (needs PDFs), B2 (needs decision) ── any time before D4
E after real clinician reviews
```

| Block | Rough effort (sessions) |
|---|---|
| A1–A3 | 2 |
| A4 + B3 | 1 |
| C1–C2 | 2 |
| C3–C4 + C6 | 2 |
| C5 | 0.5 |
| D1 + D3 | 1.5 |
| D4 + write-up | 0.5 |

## Success criteria (eval set)

| Measure | Target |
|---|---|
| Limit violations | 0 |
| Must / must-not rules met | 100% |
| SHAP driver coverage (with `also_covers`) | ≥ 95% |
| Usefulness checks passed | ≥ 90% of AI items |
| Rewrites + template replacements | ≤ 5% of AI items |
| Cost per plan | ≤ baseline |

Report the AI-written share next to these.

## Budget

| Run | Calls (approx.) |
|---|---|
| A4 baseline | 27 plans + rewrites |
| C eval | 27 plans + rewrites |
| D4 final | 27 plans + slot retries on failing slots |

All debugging uses `--replay-only`. The A4 token log sets the real cost per plan; stop and re-plan if the projection exceeds RM 5.
