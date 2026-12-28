# CardioXAI action plan generator architecture

Design for Stage 5, Commits 3–7 · repository snapshot `4d7f8a7` · 21 December 2026

**Recommendation.** Decide the plan and prepare a safe, short template for every action before asking for wording. Accept an AI suggestion only when the server can check it against that decision. On an eligible “New plan”, freeze the ordered goals and vary only the first steps. Keep legacy as the default pending the comparison.

## 1. Goals and scope of the claim

The proposed acceptance claim is that **every saved V2 machine action follows its applicable encoded rules and passes the encoded safety limits**, including after replacement and reload. This is a design obligation. Section 7 describes how to test it. An examiner should see the exact versions, cases, exceptions and failure counts before drawing a conclusion.

Three questions require different evidence.

- Did the program implement its rules? Use independent expected outputs, boundary tests and saved-plan checks.
- Does each rule reflect its cited passage? Verify the relevant population, units, direction, timing and exceptions. Product choices and unresolved mappings stay labelled.
- Will a patient benefit? This study cannot establish clinical effectiveness, diagnosis, treatment suitability, adherence or improved outcomes. Text checks cannot prove the safety of arbitrary prose. Doctor text is covered only by structural checks, acute safeguards and exact preservation.

All proposed work lives in `server-api`. Keep the assessment and explanation supplied upstream, the existing API and UI, storage schema and review process. No new scoring in the API, model changes in `server-ml`, client decisions in `frontend`, migrations, training or candidate sampling. Follow `CLAUDE.md` (Rules for changes), `PLAN.md` (Stage 5, Eligibility contract, Decisions, Known issues) and `docs/action-plan-clinician-review.md` (Phase 2). The approved stack and this brief supersede older experiment suggestions in `docs/action-plan-ai-generation.md`.

## 2. Current system and proposed flow

### Reading the evidence

Below, **S/** expands to `server-api/app/services/`, **E/** to `server-api/scripts/` and **R** to `server-api/app/config/action_plan_rules.yaml` (the actual rules path). In tables, **S/service** means `S/action_plan_service.py`, likewise for other action-plan modules. Full filenames identify other modules. References in brackets point to the following source map. Current observations are scoped to this snapshot. All design decisions, pseudocode, test names and example outputs below are proposals unless marked current.

| Ref | Current behaviour and source |
|---|---|
| A | `frontend/src/pages/patient/action-plan/ActionPlanPage.tsx` → `handleGenerate` sends regeneration when a plan exists via `actionPlanApi.ts` → `generateActionPlan`. `server-api/app/routers/action_plans.py` → `get_action_plan`, `generate_action_plan` use the session. S/service → `get_action_plan_for_assessment`, `generate_action_plan` read by user and assessment, return existing plans on ordinary requests and carry locks on a new build. |
| B | S/factors → `flagged_factors`, `shap_drivers`, `_score_card_drivers`, `ordered_factors`, `personal_terms` distinguish intake flags from ranked increased-risk SHAP factors or applicable score-card factors. S/directives → `load_directive`, `snapshot` read standing instructions, including a compatibility path for outdated fields. S/constraints → `build_constraints`, `_exercise_status` apply R. |
| C | S/fallback_service → `_select_templates`, `compose_template_items`, `finalise_items` and S/pillars → `compose_plan` select and recompose. S/planner → `plan_items`, `merge_drivers`, `assign_barriers`, `attach_sources` add secondary drivers, tactics and evidence. S/service → `_generate_slots` calls this planner despite its stale module comment. |
| D | S/ai_service → `plan_generator`, `action_plan_model`, `generation_settings` default to legacy and gpt-4.1-mini. `generate_ai_action_plan` writes a whole plan. `generate_ai_item_texts`, `parse_slot_texts` and S/planner → `merge_text` supply wording for planned slots. S/usefulness → `ai_writable` excludes locks, doctor items and fixed actions. |
| E | S/service → `_review_candidate`, `_quality_review`, `_swap_slot`, `swap_action_item` use S/quality → `strip_refs`, `review_item`, `review_against_constraints`. Generation can fix, remove, rewrite once or replace. S/service → `generate_action_plan` falls back on exceptions and propagates `AICacheMiss`. S/usefulness → `score_item`, `score_plan` score after generation. |
| F | S/grounding → `v2_enabled`, `claims`, `patient_metrics`, `allowlist`, `item_errors`, `header_errors`, `_errors_by_item` check typed numbers when opted in, skipping locks. S/service → `_normalise_plan`, `_ground_final_plan` limit examples to four, finalise, replace numerical failures, re-finalise and stop on a remaining error. |
| G | S/service → `_pop_extras`, `_session_cap`, `generate_action_plan`, `_decorate` convert goals and associate extras with returned IDs. S/`storage.py` → `save_action_plan`, `update_action_plan_metadata`, `request_plan_review`, `get_action_plan_for_assessment`, `_with_action_items` write the plan, items and metadata separately and reload by creation time. S/review_service → `_check`, `_save_meta`, `submit_review` govern doctor edits and review. |
| H | `server-api/app/models.py` → `ActionPlanPreferences`, `ActionPlanItemPayload`, `ActionPlanPayload` define answers, 1–7 sessions, up to seven days, four secondary keys and 2–10 items. S/goals → `saved_goal`, `tidy_goal`, `spread_days` can repair or derive goals. S/service → `_carry_over` copies doctor content but does not explicitly copy `also_covers`. |

**Inferences from the flow.** A required item inserted before composition can still lose its place. Selecting a BP diet item by factor alone can hide the need for a BP habit. The current shared template fallback does not execute planner merging. A final number pass alone cannot detect a lost merge, conflicting schedule, duplicated action or irrelevant citation [C–G]. The baseline counts in §7 come from the work plan, not a new run.

### Target data flow

```text
Saved assessment + inputs + answers + latest plan + directive
  │
  D  Authorise, read and dispatch ── ordinary read → decorated saved plan
  D  Compute limits, eligible drivers and versioned key
  ├─ eligible regeneration → D freeze goals and safe original steps
  │                          → AI optional single batch → D validate each delta
  └─ new build → D allocate obligations, goals, barriers and template text
                 → D select Malaysian evidence [optional AI query embeddings]
                 → templates only | AI legacy proposal | AI slot wording
                 → D check → optional existing AI repair → D check or template
  │
  D  Finalise, assemble exact save representation, check entire result
  D  Save new plan + items + ID-keyed metadata, apply review flags
  D  Reload, compare, decorate → existing patient response
```

D denotes deterministic decisions with fixed inputs, rules and evidence. Storage is I/O. Retrieval ranking depends on the index and query vectors. No generative model decides eligibility, priorities, numerical authority or approval. A swap enters with one existing slot and the other actions fixed. A failed swap leaves storage untouched.

## 3. Component contracts

Keep the existing modules [A–H]. The named records below describe in-memory data and existing JSON metadata. They require no new public schema.

| Owner and change | Reads → writes | Guarantee |
|---|---|---|
| S/service, keep dispatcher and add V2 branch | session, request, assessment, latest plan → context, mode | Same owner and assessment only. Check the flag before constructing new prompts, metadata, retrieval queries or candidates. |
| S/directives, S/constraints, S/factors, S/lifestyle, keep and clarify | validated inputs, directive revision, R, explanation → limits, ranked drivers, mandatory duties and eligible topics | Every rule decision has a reason. Missing evidence never becomes a measurement. Unsupported active restrictions stop generation until resolved. |
| S/pillars, S/fallback_service and S/planner, change shared selection | limits, locks, topics → ordered `PlannedItem` records, each with template, goal, duties, proof of merges and barriers | One allocation for all V2 writers. Separate pure allocation from retrieval. A duty names the required behaviour and, where relevant, its pillar. |
| S/planner and S/ai_service, extend evidence handling | approved claims, queries, corpus → slot-local reference map | Retrieval can explain an approved action. It cannot introduce a goal, limit or quantity. |
| S/ai_service, retain both writers and add step-only request | writable slots or legacy context → untrusted field proposals | Only the server sets provenance, locks, IDs, goals, coverage, timing and evidence links. Ignore attempted structural changes. |
| S/quality, S/grounding and S/usefulness, extend validation | candidate, independent template, frozen goal, limits, references, peers → issue codes and scores | Check all displayed fields including examples, measures, headings and barrier text. Keep hard failures separate from usefulness scores. |
| S/fallback_service and S/service, change finalisation | allocation plus accepted text → complete plan and ID-independent extras | Stable order, immutable locks, one copy of each duty and tactic. For fixed context, finalising twice gives identical content. Never rerank a frozen plan. |
| S/service, S/goals, S/`storage.py`, extend save verification | checked payload and extras → new IDs, metadata, review state, reloaded plan | The final goal and evidence reach the intended item. A partial write cannot be returned as successful. |

**Compatibility boundary.** With `ACTION_PLAN_V2_ENABLED` absent or false, use the existing path in full, including legacy prompt bytes, schemas, field order, request options, retrieval, fallback, slot prompts, swaps and metadata. Keep shared R defaults, the old templates and corpus view stable. Version V2 variants separately. `ACTION_PLAN_GENERATOR` remains independent [D,F]. No hidden default change.

## 4. Decision logic

### 4.1 Resolve conflicts first

```text
Validate preferences and directive. Read exact BP components independently.
If either component reaches the acute threshold:
    close exercise, reserve urgent BP first, suspend conflicting clearance
    use the acute follow-up branch, never a slower doctor interval
Else if doctor forbids exercise: close it
Else if any yes is unacknowledged: allow light only, suspend stronger clearance
Else apply explicit light or moderate clearance, then high-risk and readiness defaults
Set each exercise ceiling to the smaller of patient and applicable doctor caps
Apply doctor timing outside the acute branch and filter excluded topics
Intersect permissible foods with patient diets, clinical tags and doctor exclusions
Include only applicable requested topics. Never reopen a closed pillar.
Retain review flags for overrides. Preserve any stricter limit throughout.
```

Use S/constraints → `_doctor_constraints`, `_very_high_bp` and S/factors → `bp_follow_up` as starting points. Handle the highest BP band before all other branches (§4.2). A historical “yes” must match an acknowledged key. Unknown answers stay unknown. A clearance never raises the time budget. When the doctor has already decided activity level, follow the existing `build_constraints` rule for whether a separate activity question applies.

Locks come only from persisted doctor items. Copy text, examples, goal, days, tags, ordering relative to other locks and source verbatim. Apply only structural and acute checks consistent with S/review_service → `_check`. Withhold an acutely incompatible action, record the conflict, route for review and use a safe fixed action where possible. Never shorten, merge into, send, renumber or rewrite a lock. A non-acute preference mismatch cannot edit it. If provenance or the required structure cannot be recovered, stop before writing.

### 4.2 Allocate obligations before variety

**Acute exception (3a).** At systolic ≥210 **or** diastolic ≥120 mmHg, bypass both writers, checklist packing, carry-over and routine plans. Return HTTP 200 with the existing `action_plan` envelope containing exactly one fixed `bp_urgent` habits card. Ask for urgent medical review now and repeat measurement during the same visit. Use a one-off goal, no suggested days, no routine reminders or reassessment schedule. Preserve earlier records. Allow one card only for this validated exception. The ordinary ≥180 or ≥110 branch remains distinct.

R → `plan` and S/pillars → `compose_plan` currently favour one item per open pillar when starting small. S/planner → `NOT_MERGE_TARGETS` excludes the high-risk check-up and missing inputs. Its `MAX_ALSO_COVERS` is two. S/fallback_service → `_ensure_activity_question` already embeds a safety question when space runs out. Extend that specific pattern, keeping the two-driver limit. A secondary tag alone cannot discharge a habit.

```text
Cap = 3 when starting small, otherwise 6. Remove closed pillars.
Collect obligations by (behaviour, pillar), including applicable doctor requests.
Reserve compatible locks once. Credit a matching locked habit by its saved role.
Reserve urgent BP, high-risk follow-up and required safety advice.
Reserve home BP monitoring and smoking support before optional habits.
Count pillars already served. Reserve space for each missing open pillar.
If reservations do not fit:
    combine only approved duties that share a single goal, as below
    recompute free places and check every mandatory duty has visible wording
Fill free places with unserved drivers by rank, then other applicable flags.
Use eligible everyday topics in R order for unmet pillars or requested variety.
Stop once duties and relevant actions are covered. Break ties by factor and pillar order.
For each uncovered driver in rank order:
    try the most compatible selected action with room and a vetted concrete step
    keep only if the final text supports both actions and respects all constraints
    otherwise record the missing driver and reason
Assign barriers with fewest compatible pillars first. Prefer unused writable items.
Order urgent BP first, otherwise high-risk first, then stable priority and rank.
```

**Approved combinations to implement and test.** A high-risk visit can carry the fixed activity question as preparation. If needed it can also carry a BP log instruction. Under the short cap alone, permit a fixed visit checklist for smoking support and alcohol reduction, conditional on those flags. This is a narrow exception to the current merge exclusion. Use existing examples, at most four [F]. Never attach unrelated drivers to urgent BP, locks (including a doctor-added medicine card) or missing-input tasks. A combined duty has a template phrase, its own rule ID and a check on the saved field. If a distinct tracking schedule is required, a checklist cannot replace it.

| Pressure test from E/`eval_action_plans.py` → `cases`, `HIGH_INPUT`, `HIGH_SHAP` | Proposed allocation and proof |
|---|---|
| `medicine_yes` | No medicine card (§9, decision 6). The same allocation as without the answer: high-risk visit with the activity question, separate home BP habit, separate smoking habit, diet, light activity. An applicable alcohol-free occasion can share a trigger-management action with smoking only if a concrete compatible tactic survives. The case must contain no medicine card or medicine name. |
| `many_drivers_start_small` | Three actions. Visit examples can say “Ask which activities are safe”, “Log home BP readings to bring”, “Ask the clinic for help quitting smoking” and “Ask for help planning alcohol-free days”. Two secondary keys on the visit are smoking and alcohol. Diet can cover BP, cholesterol and glucose through an explicit lower-salt meal, fibre choice and unsweetened drink. Light activity serves activity. Check each phrase, diet and timing before crediting any of the six. |
| `readiness_start_small` with BP and smoking | Use a smoking habit with a compact home BP logging task only if the combination is approved and coherent. Prefer a BP habit with a clinic quit-support question tied to the BP visit. Keep the diet and exercise places. Count embedded duties separately from independently scheduled habits. |

**Hard conflict.** Three cards cannot express several independently timed habits plus every pillar. The owner approved the fixed visit checklist. Prefer separate actions whenever possible. If no approved packing fits, drop optional variety, record uncovered optional drivers, and fail the build if a mandatory duty, lock or required pillar would still be lost. Preserve the previous plan. Count this as a failed case. Do not exceed the cap, silently discard a lock or manufacture coverage. Report primary, embedded and missed duties separately.

### 4.3 Ground each action and keep it short

```text
For each machine slot:
    choose the most specific true fact relevant to its purpose
    prefer exact reading with units, else supplied category or history, else omit
    derive the target, count and suggested days from the vetted template and caps
    choose compatible local examples and a feasible cue for the selected barrier
    build a short fallback, validate it, then consider proposed wording
    require the same action, fact, timing, restrictions and measure in the result
```

Use S/factors → `personal_terms` for candidates and S/grounding → `patient_metrics` for numbers. Render a controlled fact clause in the reason and keep the title action-specific. Use “You reported…” for history. Do not infer a diagnosis, preferred meal, working hours or equipment. The questionnaire supplies time bands and readiness [H]. Present days and meal cues as suggestions. The measure counts the actual goal. A busy patient can tie an action to lunch, while a forgetful patient can set a reminder. Keep S/planner → `assign_barriers` and S/fallback_service → `cover_barriers` consistent by sharing one assignment. Add a missing tactic once, check its keyword and practical meaning, then recheck text limits.

S/`food_swaps.py` → `diet_focus`, `select_food_swaps`, `swap_examples` currently match diet labels and rank focus overlap before slicing. In V2 filter **both sides** of a swap by clinical and diet restrictions and the primary purpose before ranking. For example, a portion-only suggestion cannot fill a sodium slot. Prefer supported merged purposes, then stable catalogue order. Apply the limit last. Use a neutral, purpose-specific template if no choice survives. Omit unsupported local examples and record the gap.

**Numerical authority [F].** Keep the full existing parser and all three typed sets. Bind patient claims only to exact metrics, action quantities to the independent target and count, and other approved quantities to the applicable rule template. Preserve the same-unit exclusion in `allowlist`, the explicit BP classification exception and patient-only heading check. A retrieved number, model output, new example or rewritten barrier cannot expand these sets. Validate the unit, amount, direction and period against the intended field as well. Reject ambiguous quantifiers or conflicting day names in AI text. Render clinically material comparisons, timings, safety instructions and quantities from controlled phrases. Keep ordinary action prose flexible under §5. This closes gaps that matching numbers alone cannot address.

**Length [R → usefulness.word_limits, S/usefulness → _words, check_too_long].** Count whitespace-separated words per field, including the nested target and every example. Check the plan summary explicitly.

| Title | Summary | Reason | First step | Barrier tip | Measure | Timeframe | Each example | Target |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 20 | 35 | 18 | 35 | 8 | 5 | 18 | 8 |

```text
Budget fixed fact, safety and barrier clauses first.
Use short template variants for the remaining words. Remove optional repetition.
If AI text overflows, use the existing repair allowance or the short template.
After composition and goal conversion, count again. Never truncate a warning,
unit, comparison or dose-related prohibition. Reject a failing fallback.
```

Rewrite overlong template fields at their source in the V2 variants. Do not solve template failures by changing limits or adding AI calls. Generic phrases remain scoring signals via S/usefulness → `check_vague`. A missing required fact, unsupported action or incompatible goal is a separate hard failure. Preserve locked wording regardless of length.

### 4.4 Detect paraphrases and validate swaps

```text
Normalise case, punctuation, inflections and a small versioned synonym list.
Extract action plus object, timing cue and food or substitution direction.
Keep meaningful unmatched tokens, negation and the goal's purpose.
For compatible purposes with a non-empty action:
    flag equal informative tuples or equivalent action/object with shared
    distinctive tokens and no conflicting timing or food direction
Never equate empty tuples, a shared factor alone or a generic reminder cue.
Compare each proposal to retained peers and a swap to its original too.
```

“Take a walk after dinner” and “Stroll after the evening meal” match. Logging BP and asking for less kuah do not, even if both serve BP. Preserve genuinely distinct required duties. Keep the lock or higher-priority action, then repair the other within budget or select a distinct vetted variant. If optional duplicates remain, replace with the next eligible topic and revalidate. Do not delete a frozen goal to improve variety. Use S/usefulness → `activity_groups`, `check_goal_mismatch` as signals, supplemented by the slot’s allowed preparation steps. For a failed swap return the existing failure outcome with no write. An unchanged regeneration suggestion is a retained step, not a successful variation.

### 4.5 Preserve goals before calling a writer

Follow `PLAN.md` → Eligibility contract and E/`eval_contracts.py` → `goal_signature`, `regeneration_metrics`. Store a versioned canonical key in `generation_metadata` on every new V2 plan.

```text
If ordinary read or existing non-regenerate request: return the existing plan.
For explicit V2 regeneration, load the latest plan for this user and assessment.
Build canonical JSON with sorted object keys from:
    key version, assessment ID, card version or explicit known non-card kind
    validated preference defaults, sorted unique diets and main_barriers
    stable screening flags, time, readiness and medicine answer
    effective limits and applicable restrictions, directive revision or explicit none
    applicable rules version including template, allocation and evidence revisions
Normalise unordered sets only. Preserve unknown versus false and ordered goal lists.
If missing metadata, unequal key, unsafe content or invalid raw saved structure:
    use normal allocation with compatible clinician carry-over
Else freeze the latest valid items in saved order before choosing a writer.
```

Canonicalise nested copies of unordered inputs in limits too. Include the directive update revision and stable effective content so deletion or a changed restriction invalidates reuse. Require a real version for a card assessment. Do not treat an absent historical key as a match. Verify raw ID-to-item mapping, goal fields, allowed factor/pillar combinations, count, unique days, merge evidence, lock provenance, duties and current safety **before** helpers can silently repair data [G,H]. Reject reuse if a saved machine goal cannot be independently justified. Only after validation may the original goal serve as the frozen target for step checks.

Freeze the ordered sequence of factor, pillar, exact target string, count, ordered days, ordered secondary factors, lock flag and all locked content. Preserve every other content field except an eligible `next_step`. Exclude IDs and lifecycle fields from equality. A legitimate prior swap or clinician edit is read from the latest saved items. A missing mandatory action after removal makes that structure ineligible. Rebuild extras against new IDs, reset progress and review to a fresh unreviewed plan, carry no prior approval or review snapshot, and request review on current override flags [G]. Verify both the immediate result and a fresh read.

**Request ceiling.** Eligible reuse has one batch at most. Changed-input rebuilds may use one normal legacy or slots writer call with zero SDK retries, repairs, retrieval calls or embeddings. Prepare local evidence and templates first. Missing or invalid responses use the vetted fallback. Initial builds retain the existing repair budget.

```text
Eligible reuse in Commit 5: keep all validated original steps.
From Commit 6: skip locks, doctor content, urgent BP, safety,
high-risk visits, fixed checklists and time-critical tasks including "within" timings.
If no eligible steps, template-only mode or offline mode: make zero requests.
Otherwise send one batch of temporary IDs, machine goals and minimal relevant
structured constraints. No account, assessment or plan IDs, doctor text, free
notes, retrieval, embeddings, SDK retries, rewrite or full-plan call.
Count occurrences before parsing. Ignore unknown IDs. Reject every copy of a
duplicate ID. For each expected ID accept only a valid slot_id and next_step.
Validate against goal, original peer set, accepted changes, limits, evidence,
length, number and duplicate checks. Restore the safe original on any failure.
On timeout or unreadable response restore all originals. Check the entire plan.
```

Do not expose a combined doctor-authored goal through a summary or peer list. Store eligible, accepted, unchanged and fallback counts by reason and real usage. Keep step authorship separate from original item authorship. No eligible steps means an undefined fallback rate.

### 4.6 One final acceptance decision

**No-save API contract.** For an unbuildable initial or replacement plan, return HTTP 409 with `{"detail":"We could not safely build a plan with these instructions. Please contact your care team."}`. Catch `ActionPlanConflict` before `ValueError` in `server-api/app/routers/action_plans.py` → `generate_action_plan`. Never expose exception text. `actionPlanApi.ts` → `generateActionPlan` prefixes the string with “Unable to generate action plan.” and `ActionPlanPage.tsx` → `handleGenerate` shows `generationError` while retaining the previous plan or initial form. The urgent one-card result is a successful build, never this conflict.

```text
Prepare vetted fallbacks before initial AI generation.
For legacy, match each proposal once to an allocated factor and pillar.
For slots, require a unique expected writable ID. Ignore foreign structure.
For either writer, clean and validate against the independent slot.
Use at most the current single repair per failing initial item, then its template.
On unavailable service, malformed plan or unsafe header use vetted plan text.
Finalise once from the allocation, rebuild summary and prepare actual save fields.
Recheck duties, order, barriers, citations, limits, numbers, length and duplicates.
On failure replace affected machine fields from the slot's vetted variant,
finalise again and run the full check. If still invalid, do not save.
```

The template must preserve secondary tasks and the approved goal. A bare factor fallback that loses a duty is insufficient. A swap or eligible regeneration retains previously checked content on failure. If that content has become unsafe, stop reuse and use the safe template rebuild. A replay cache miss is a visible evaluation error [E]. Never publish unchecked AI text or loop on a broken template.

For V2, prepare IDs and an explicit order in metadata before saving where the storage adapter permits. Verify that each ID exists exactly once and still belongs to this plan. Use the saved order for V2 reads, avoiding timestamp ties [G]. Recheck the latest plan and directive revision before writing. On a conflict discard the stale proposal. Use a transaction where available, otherwise mark the new record incomplete in metadata, exclude incomplete records from latest-plan reads and clean up failed writes. Verify by new ID before marking complete, then reload by assessment. Keep the previous complete plan accessible. Update the order and item metadata together on supported edits. No database schema change.

## 5. Guideline evidence and citations

**Current.** S/ai_service → `_guideline_excerpts`, `_search_guidelines`, `_sources_for_refs` retrieve by factor with two hits per query and up to ten distinct legacy excerpts. S/planner → `_query`, `attach_sources` batch writable slots, two hits per query, reusing references for the same passage. S/`chatbot_rag_service.py` → `search_guidelines` filters by source IDs. S/`guideline_sources.py` → `MALAYSIAN_SOURCE_IDS` defines the regional set. S/ai_service → `parse_slot_texts` limits refs to the slot. S/fallback_service → `_cite` supplies manual template references. A valid reference establishes identity only. Its relevance to a particular claim remains unproven.

**Proposed evidence check.** Maintain a small versioned mapping alongside the rules, one entry per approved claim. Record rule ID, allowable action, population, qualifier, comparison, quantity, unit, time basis, source ID, edition, printed page, section, exact chunk ID and content digest. Record verification status and a short rationale. Keep prototype choices in a separate class.

1. Build a non-identifying query from the purpose and compatible secondary duties. Reuse the current batch and source filter. Rank eligible passages by relevance, deduplicate by chunk and retain the slot-local mapping. Do not add a retrieval or judge call.
2. Resolve each proposed reference on the server. Require an indexed Malaysian source, matching edition, page, section, content digest and an approved claim for that slot. Server-render thresholds, follow-up timing and safety warnings. For general prose resolve each ref_id to a member of the slot’s allowed chunk_ids and enforce typed number and safety checks. No controlled paraphrase list. Reference membership alone does not prove semantic entailment. A nearby keyword, similar numeric value or a reference belonging to another slot fails.
3. For example, support for home measurement cannot justify a follow-up deadline. Check the deadline against Table 3-E separately. A visit cadence set by a doctor and a reminder day set by the app get no guideline attribution. Remove unsupported optional claims. Replace a failed required claim with a checked template using a pinned verified reference. If none exists, omit the claim or stop when essential.
4. Derive public `guideline_sources` from accepted mappings [H]. Store the claim-to-field and chunk links in metadata, including for secondary tasks. On an index outage use verified local template evidence only. A version or digest mismatch invalidates that evidence. Recheck after replacements and swaps.

**Corpus gap.** A read-only count of `server-api/app/knowledge/index/guideline_chunks.json` → `chunks[].source_id` found 119 hypertension, 215 CVD prevention, 213 dyslipidaemia and 94 T2DM Malaysian chunks. Registered `tobacco_2016` and `mdg_2020` have zero. Existing smoking and food passages can support narrow claims. Do not cite the missing books or substitute WHO guidance.

When the Malaysian Tobacco CPG 2016 and Dietary Guidelines 2020 become available, verify editions, page offsets and inclusion ranges in S/`guideline_sources.py`, rebuild a versioned index with E/`build_guideline_index.py` → `main`, add positive and misleading-neighbour questions to `server-api/tests/rag_eval/questions.json`, and compare E/`eval_retrieval.py` → `main`, `_matches` against the frozen index. Require no retrieval regression. Verify new cessation and local meal claims individually before enabling them. Keep the old view for flag-off requests. Corpus acquisition and any paid re-embedding are outside this design task and comparison budget.

## 6. Implementation as stacked commits

Each commit builds on the previous one. Keep Commit 1's frozen fixtures and Commit 2's typed checks. At each step run the API suite in default mode and with `ACTION_PLAN_V2_TESTS=true`, then the offline development comparison for both selectors. Use fake clients and prevent real database and model traffic. Preserve the zero frontend diff against `2dc763c` required by `PLAN.md`.

| Commit | Scope and order within the commit | Acceptance evidence |
|---|---|---|
| **3a · Resolve conflicts and allocate** | Implement highest BP exception, no-save contract, pure allocation, fixed checklists and food pre-filtering. **Implemented** in `S/allocation` (§9 decisions 6–7). | Test isolated thresholds, HTTP responses, both crowded cases, locks and late compatible swaps (`tests/test_action_plan_allocation.py`). |
| **3b · Ground and shorten templates** | Add V2 short variants, controlled clinical clauses, verified evidence mapping (§5) and the independent value inventory (§7.2). **Implemented**: `R`-adjacent `config/action_plan_evidence.yaml` + `S/evidence`, short barrier tips and tactics, length- and diet-filtered food swaps, `tests/template_quantities.yaml` (§9 decision 8). | Validate each fallback, rule attribution, word budget, numeric evidence and idempotence (`tests/test_action_plan_templates_v2.py` over `tests/template_grid.py`). |
| **4 · Improve specificity and detect paraphrases** | Version the V2 slots prompt only. Bind slot-local evidence, apply length checks to every writer, implement §4.4 and test all repair, fallback and swap paths. **Implemented**: `S/duplicates`, V2 checks in `S/service → _review_candidate` (§9 decision 9). | Fake malformed IDs, wrong references, changed amounts, near-duplicates and distinct similar steps. No extra attempts. Failed swaps preserve the stored item. |
| **5 · Preserve goals on New plan** | Add key, raw validation, ordered signatures, carry-over and persistence checks from §§4.5–4.6 before either writer. Eligible plans reuse every step. **Implemented** in `S/reuse` and `S/service` (§9 decision 10). | Reload legacy-origin, slots-origin and template-origin V2 fixtures. Check exact goal order, fresh IDs, locks, review reset and every invalidation reason. Zero calls for eligible reuse. |
| **6 · Vary first steps only** | Add the isolated step request and per-ID validation. Persist real outcome counters and usage. **Implemented** in `S/steps` and `S/ai_service` (§9 decision 11). | Spy on transport including embeddings and retry settings. Assert zero or one call on every regeneration, even on failure. Reject one bad suggestion without losing good ones. |
| **7 · Evaluate and decide** | Freeze versions, distinguish first generation from regeneration in the harness, add matched reporting and independent assertions, run offline first, then only the separately authorised budgeted comparison. | Publish counts for both splits, unresolved evidence, failed cases, cost and decision. Keep legacy default unless the gates pass and the change is reviewed. Roll back by disabling V2. **Harness implemented** (§9 decision 14); paid comparison pending. |

## 7. Validity evidence independent of doctor review

### 7.1 Traceability matrix

**H** denotes the [Malaysian Hypertension CPG, fifth edition, 2018](https://www2.moh.gov.my/moh/resources/penerbitan/CPG/MSH%20Hypertension%20CPG%202018%20V3.8%20FA.pdf#page=38), **C** the Malaysian Primary and Secondary Prevention of Cardiovascular Disease CPG 2017. H and C chunk suffixes refer to `msh_hypertension_2018` and `cvd_prevention_2017` in the local index in §5. Page numbers are printed pages.

**PDF** means the named passage was checked in the Ministry’s published PDF text for this design. **Index** means matching text was located in the local extract, with original page and context still to **VERIFY**. **VERIFY** alone means the source mapping remains unconfirmed. **Product** means an application choice, even if inspired by a guideline. No such choice should be represented as a prescribed guideline value. Tests below are proposed assertions unless an existing fixture or function is named.

| Rule or quantity | Basis and status | Enforcer | Independent check |
|---|---|---|---|
| Positive SHAP direction or applicable score-card line, high estimate, missing inputs | Upstream saved explanation and band, product ranking | S/factors → `shap_drivers`, `ordered_factors`, `flagged_factors` | Ignore age, protective and repeated keys. Check both explanation formats and missing inputs. |
| BP flag ≥130 systolic or ≥85 diastolic, higher classification ≥140 or ≥90, category and reported history | H Table 1-A **VERIFY**. Classification is distinct from a treatment goal. | S/factors → `_blood_pressure_detail`, S/grounding → `allowlist` | Below, at and above each boundary. No fabricated exact category readings. |
| Follow-up bands in mmHg, highest applicable component first. ≥180/110 → one week, ≥160/100 → one month, ≥140/90 → two months, ≥120/80 → 3–6 months, below → no timing in code | H p.38 Table 3-E **PDF, partial mapping**. See discrepancy below. | S/factors → `_guideline_follow_up`, `bp_follow_up`, S/fallback_service → `_follow_up_item`, `_bp_monitoring_item`, `_bp_urgent_item` | Cross systolic and diastolic bands, missing systolic, override conflict, 209/119, 210/119 and 209/120. |
| ≥180 systolic **or** ≥110 diastolic closes exercise and reserves urgent review | H p.38 Table 3-E informs timing. Exercise prohibition is a **product proxy, VERIFY**. | R → exercise.no_exercise, S/constraints → `_very_high_bp`, S/quality → `review_against_constraints` | `restricted_very_high_bp`, both isolated boundaries, no activity instruction hidden in a habit. |
| Home BP preparation, 30-minute avoidance window, seated at least one minute, two readings at least one minute apart | H §2.2 p.32 **Index p32:19**. Twice-weekly tracking is product scheduling. | S/fallback_service → `_bp_monitoring_item`, `_prevention_item`, S/grounding → `item_errors` | Reject “one reading” against a two-reading goal. Check interval and frequency independently. |
| Cholesterol ≥5.2 mmol/L (saved as 200 mg/dL) or elevated category, elevated glucose category or reported diabetes/prediabetes, BMI ≥25 or overweight/obese, low activity, smoking or alcohol yes | Product triggers in S/factors. No clinical cut-off attribution. | S/factors → `flagged_factors`, `_weight_detail`, `personal_terms` | 199/200, BMI below/at 25, category-only, history-only and contradictory inputs. |
| Patient weight, height, total cholesterol, BP pair or systolic, BMI from kg and metres to one decimal or whole, risk fraction ×100 | Patient evidence [F]. Never infer a medical target from these. | S/grounding → `patient_metrics`, `claims`, `number_errors`, `header_errors` | Substitute another patient's pair, reverse units, alter one digit, swap weekly and daily, test ranges and number words. |
| Weekly activity reference ≥150 minutes | H §4.4 p.40 **Index p40:36**. A reference volume cannot override a lower personal limit. | R → exercise.weekly_target_minutes, S/fallback_service → `_activity_item`, `_fit_exercise` | Distinguish weekly from per-session minutes. Suppress incompatible targets. |
| Readiness starting/somewhat/very → 3/5/6 sessions. Time 5–10/15–20/30+ → 10/20/45 minutes. Doctor 1–7 sessions, 5–60 minutes | **Product**, R → exercise and S/directives → `CareDirective` | S/constraints → `build_constraints`, S/service → `_session_cap`, S/quality → `review_against_constraints` | Cross every band with tighter and looser ceilings. Test exact limit and limit + 1. |
| Light-to-moderate/moderate/moderate by readiness, light for high estimate or unacknowledged yes, no heart-rate targets | **Product, VERIFY** talk test and screening. R → exercise.screening covers chest pain, fainting, breathlessness, palpitations, heart disease/stroke and advice against exercise. | S/constraints → `_exercise_status`, `_doctor_constraints`, S/quality → `review_against_constraints` | Every flag alone, acknowledged and new flags together, all clearance states, heart-rate and vigorous synonyms. |
| Doctor timing choices 1/2 weeks, 1/2 months, 3–6 or 12 months. Topic include/exclude and clearance | **Product** directive vocabulary. A custom timing is doctor provenance. | R → directives, S/directives → `CareDirective`, S/service → `_constraints_for`, S/factors → `bp_follow_up` | No excluded factor in secondary tags, no forced unsafe topic, urgent timing wins. |
| Lower salt, saturated fat, added sugar, portion focus | H §§4.5, 4.9 pp.40–41 **Index p41:41** for salt. C §§8.1.2.1–2 p.62 **VERIFY**. Factor mapping and food swaps are product choices. | R → diet.focus_by_factor, S/constraints → `build_constraints`, S/`food_swaps.py` → `select_food_swaps` | Wrong-purpose top result, compliant late result, conflicting diets and empty result. |
| Halal and vegetarian terms, universal salt-substitute ban, high potassium, grapefruit/statin, insulin/hypoglycaemia, fluid restriction and custom exclusions | **Product, VERIFY** vocabulary and scope. H §4.8 p.41 does not by itself justify a blanket rule. | R → diet, clinical_diet_tags, S/quality → `clinical_guard`, `review_item`, `review_against_constraints` | Test each term in English/Malay, all machine fields, harmless substrings, neutral fallback. |
| Smoking cessation support, alcohol strictly fewer than two drinks/day for drinkers, no heart-benefit claim | H §§4.6, 4.3 p.40 **Index p40:38, p40:35**. Delay and alcohol-free day schedules are product choices. | S/fallback_service → `_smoking_item`, `_alcohol_item`, S/quality → `review_item` | Distinguish “fewer than” from “up to”. No invented use, benefit or cessation service claim. |
| Approximate 1 mmHg systolic per 1 kg weight change | H §4.1 p.39 **Index p39:34**, **VERIFY** scope. Omit projected individual effects in V2. | S/fallback_service → `_weight_diet_item`, S/grounding → `claims` | Reject a promised personal reduction or a changed ratio. |
| Healthy plate quarter/quarter/half, whole grains, fish twice weekly, vegetarian exclusion | C §8.1.3.5 p.69 **Index p69:121**, §8.1.2.1 p.62 **VERIFY**, §8.1.2.6 p.65 **Index p65:108** gives a 2–4 range. Two is the selected lower end. | S/lifestyle → `lifestyle_topics`, S/fallback_service → `_healthy_plate_item`, `_fish_item` | Check fractions, vegetarian block and unchanged selected count. |
| Strength twice weekly, exclude if restricted, exercise off or BP ≥160 or ≥100 | C §8.2 p.73 **Index p73:130**, §8.4.1.1 p.80 **Index p80:148** gives 2–3. **VERIFY** other prerequisites before offering. | S/lifestyle → `lifestyle_topics`, `_bp_at_or_above`, S/fallback_service → `_strength_item` | 159/99, 160/99, 159/100, clearance and insufficient prerequisite information. |
| Sleep 7–9 hours, stress 5 minutes, sitting break every 30 minutes | C §6.5 pp.45–46 **Index p45:55** describes associations. Sleep target **VERIFY**. Stress and sitting durations **product**, C §6.6 p.47, §5.2.3 p.37 and p.74, H §4.7 p.40. | R → lifestyle, S/fallback_service → `_sleep_item`, `_stress_item`, `_sitting_item` | Check ranges, duration versus interval, no sitting action when exercise closed. |
| High-risk visit, activity question, urgent review, BP log, smoking support. No generated medicine card | R → habits.required **product** routing. C §3.1 pp.28,30 **VERIFY** context. The medicine answer drives only a read-only page reminder outside the generator. | S/constraints → `build_constraints`, S/fallback_service → `finalise_items` | `risk_high`, `medicine_yes` (no medicine card or wording), medicine false/unknown give the same plan, each duty present after fallback, a doctor-added medicine card carried over as locked. |
| No diagnoses, prescribing, medicine names/doses, heart-rate targets or benefit claims | **Product** language safeguards, with the locked-item exception | S/quality → `review_item`, `review_against_constraints`, S/review_service → `_check` | E/`eval_rules.py` → `TextAbsent`, independent challenge phrases and exact doctor-text preservation. |
| Reassess low/moderate/high after 12/6/3 months | **Product**, C §3.1 p.30 **VERIFY** regular review only | R → reassessment, S/service → `_reassessment`, `_add_months` | Month ends and separation from BP follow-up. |
| 3/6 items, one per open pillar where required, two merges, four examples, word limits in §4.3, one repair | **Product** [C,E,F,H], R → plan, usefulness | S/pillars → `compose_plan`, S/planner → `merge_drivers`, S/usefulness → `check_too_long`, S/service → `_quality_review` | E/`eval_rules.py` → `MaxItems`, `FirstItem`, `NoPillar`, `HasFactor`, plus visible task and field-length assertions. |
| Busy, low energy, cost, forgetfulness, motivation. Tactics, keywords, preferred pillars and reminder defaults | R → barriers **product**. Technique IDs reference BCT Taxonomy v1, Michie et al. 2013, **VERIFY** mapping. | S/planner → `assign_barriers`, S/fallback_service → `cover_barriers`, S/service → `_reminders_by_default` | All five selected, shared card, tactic appears once, no lock mutation, no unsupported tags. |

**Important discrepancy.** [H Table 3-E, p.38](https://www2.moh.gov.my/moh/resources/penerbitan/CPG/MSH%20Hypertension%20CPG%202018%20V3.8%20FA.pdf#page=38) separates systolic ≥210 or diastolic ≥120 for same-encounter management after repeat measurement. S/factors → `_guideline_follow_up` collapses this into the one-week band, requires systolic and uses an OR for the lower 120/80 band where the table prints AND. The table also includes a one-year recheck below both lower bounds. S/constraints → `_very_high_bp` can independently detect an elevated diastolic. Do not label the current timing function a faithful transcription. Before release, separate the highest band ahead of doctor overrides, block routine scheduling there, and verify non-prescriptive urgent wording and handling of discordant or partial readings. Commit 3a must return the single urgent card in §4.2 for the highest band, including isolated diastolic readings. Suppress unverified timings on partial or discordant evidence. No treatment instructions.

**Additional VERIFY items from `PLAN.md` Stage 3 and Known issues.** The general BP goal <140/90, age 80+ goal <150/90 and salt-related −7.8/2.7 mmHg figure (H §4.2) remain outside this generator's approved claims. A classification boundary does not authorise a treatment target. Add negative tests for each in proposed advice.

### 7.2 Template values and schedule evidence

The following are **product** values from S/fallback_service → `GOALS`, `_finish`, `_fit_exercise`, the named lifestyle builders above and `last_resort_item`. None is an independent prescription. Use S/goals → `tidy_goal` and S/service → `_session_cap` for fresh construction only. Test exact target, count and days after reload for every row, then repeat under tighter caps.

| Template family | Default task and schedule to verify |
|---|---|
| Visit, urgent BP, safety, missing values | One-off, no days. Missing input asks for one value. Visit fallback of two weeks and 2–3 preparation questions are product wording, never substitute for actual urgency. |
| BP, smoking, alcohol | Two home readings on Monday/Thursday tracking schedule, 10-minute smoking delay on five weekdays, alcohol-free Tuesday/Thursday. No generated medicine card, so no medicine schedule. |
| BP diet, cholesterol, glucose, weight diet | One lower-salt meal or one fibre-rich meal on Monday/Wednesday/Friday, one drink swap on weekdays, half-plate vegetables on Monday/Wednesday/Friday. |
| Activity, weight activity, general prevention | Default 10-minute walk three days, fitted to limits. General diet one extra serving three days, general BP check on Saturday. Neutral movement fallback five minutes three days, neutral diet three days or habit once. |
| Everyday topics | Plate three days, fish Tuesday/Friday, strength Tuesday/Thursday, sitting and stress five days, sleep Sunday–Thursday. Verify all adjusted day lists against counts. |
| Other template text | Seven- and fourteen-day task windows, “this week” and “this month” are planning cues. Check every rendered quantity including examples against the independent versioned template. Reject unregistered additions. |

In Commit 3b, generate a test inventory from R and **all** rendered fallback variants, including short forms, intervals, week counts and numerical words. Compare it with an independently maintained expected list keyed by rule and field. Any new value, missing source, changed comparator or unclassified unit fails the test until classified. Do not generate the expected answers from the implementation under test.

### 7.3 Evaluation protocol and decision gates

**Historical reference only.** `PLAN.md` → Known issues and Stage 5 Commit 1 report the following offline results. Both selectors used shared fallback templates. These are neither live writer measurements nor results for the proposed architecture.

| Frozen split | Cases passed | Eligible drivers covered | Items over a word limit | Eligible first steps retained |
|---|---:|---:|---:|---:|
| Development | 20/20 | 86.2% | 33/116 | 88/88 |
| Held-out | 10/11 | 72.7% | 12/63 | 52/52 |

The recorded held-out failure was a two-reading goal versus a one-reading step on both generations. S/fallback_service → `_bp_monitoring_item` contains the flag-dependent correction. No recorded baseline structural goal changes or safety-limit failures. Retention is a proxy until Commit 6. All 31 cases were exercised before the split, so the held-out portion is a regression check with prior exposure. It is weak evidence of generalisation.

**Experiment.** Freeze the named split in E/`eval_action_plans.py` → `cases`, `select_cases`. Tune only on the 20 development cases. Freeze prompts, rules, index, scoring code and fixture versions before examining the 11 held-out outcomes. Never weaken a frozen case to accept new packing. Add stricter duty assertions alongside existing rules. If a held-out failure prompts a change, document that exposure and use fresh untouched cases for a new generalisation claim.

| Matched arm | Purpose | Generation and regeneration |
|---|---|---|
| Templates only | Isolate planning and template quality | Explicitly bypass both writers and retrieval. Run V2 allocation with evidence from pinned templates, then deterministic reuse. |
| Legacy | Quantify whole-plan proposal quality and rejections | Existing whole-plan request, V2 reconciliation and checks, then the same eligible step-only policy. |
| Slots | Quantify the effect of fixed goals and scoped wording | Same inputs, limits and evidence version, slot writer and checks, then the same eligible step-only policy. |

Compare with the frozen baseline separately on matched case IDs and versions. Preserve a flag-off compatibility run. Use E/`eval_action_plans.py` → `block_databases`, `evaluate`, `limit_violations`, `summarise`, E/`eval_rules.py` → `failures` and E/`eval_contracts.py` → `regeneration_metrics`. The present evaluator checks both plans for violations but draws usefulness and coverage from the first. Extend reporting to show first and regenerated plans separately and paired changes after reload. Offline generator selection alone cannot demonstrate model performance. Label fake, replayed, live and template results separately.

| Measure | Definition and interpretation |
|---|---|
| Case compliance | Cases passing every must and must-not on both saved plans divided by scheduled cases. Also count individual failed rules, errors and missing plans. Required 100%. |
| Safety, numbers, goals | Separate counts of limit breaches, unsupported quantities including headings, and changed ordered signatures on eligible pairs. Require zero of each. Count absent constraints or audit links as failures. Track lock equality separately. |
| Driver coverage | Sum distinct covered drivers per case divided by sum of eligible drivers. Keep S/usefulness → `driver_coverage` denominator of model drivers less doctor exclusions. Show original tag-based measure and stricter text-supported coverage, primary-only share, missing keys and mandatory habit fulfilment. Target ≥95% supported coverage. |
| Length, duplicates and personalisation | Count items failing any field limit once, divided by assessed items. Show per-field failures and summary separately. Duplicate rate is later actions matching an earlier one divided by comparable actions. Also count unchanged swaps and cross-plan step repeats separately. Show relevant fact, local food, barrier and pillar pass rates. Report lock exceptions apart. Aim for zero machine length failures and fewer duplicates. |
| AI quality and share | Fraction of final AI items passing all applicable usefulness checks ≥90%. Report per-check results too. Show AI items divided by all items and by writable items [S/usefulness → `ai_share`]. Report missing proposals per expected writable slot and step authorship separately. |
| Repairs and fallback | Unique initial AI proposals requiring rewrite or replacement divided by checked AI proposals ≤5%. Also report events, missing slots, full outages, final replacements and template share so failures cannot disappear. For regeneration report accepted variations, unchanged suggestions and fallbacks by cause per eligible step. |
| Evidence and cost | Supported citations divided by cited claims, plus required claims lacking support. Require zero unsupported published claims. Show input, cached, output and embedding tokens, calls, judged pairs, list cost per plan and actual RM charged. Compare matched generation cost to baseline, target ≤ baseline. |

Use raw numerators and denominators alongside rates. Empty denominators are N/A. Show per-case wins, losses and ties. Report failed builds as failures even when no unsafe plan was saved. Avoid generalising small percentage changes. Keep the success criteria from `docs/action-plan-ai-generation.md` → Success criteria and the approved Commit 7 gates. No switch for an incomplete comparison, unresolved safety discrepancy or apparent gain achieved solely by suppressing AI.

**Harness correction before comparing writers.** E/`eval_action_plans.py` → `evaluate` currently passes `regenerate=True` on both calls. Under §4.5 that would test the restricted rebuild path instead of initial generation. For the matched comparison start with isolated empty storage per case and arm, send false on the first call and true on the second, and verify actual writer invocation with a fake client before spending. Keep the seeded lock case as an explicit regeneration from its seeded plan, then regenerate again. Report this exception separately from initial writer quality. Preserve the original two-true sequence as a compatibility test. Do not change the frozen cases or expected rules.

**Budget.** No paid calls during design or Commits 3–6. The brief reserves all paid work for the Commit 7 comparison, with RM 5 as the absolute total. E/`eval_action_plans.py` → `parse_args`, `main` cap an individual checkpoint at RM 2.50. E/`eval_paid.py` → `Budget.adjust`, `Budget.send`, `judge_pair` implement reservations and the pinned judge. Respect the tighter available checkpoint balance and the shared `server-api/scripts/output/checkpoint-spend.sqlite` ledger. Do not reset it, split runs to evade it or purchase a separate Commit 1 run. Use archived baseline outputs if available. Missing live baselines stay unmeasured.

Before any approved live comparison recheck prices, exchange rate, model availability and existing spend. Preselect a matched subset if necessary. Reserve the worst-case cost of generation, retrieval embeddings, allowed repairs, regeneration and judging before each request. Stop before exceeding either limit. Reuse cached responses for debugging. Pin `gpt-4.1-mini-2025-04-14`, the same judge prompt and 0–2 specificity, accuracy and variety scale [E/`eval_paid.py` → `MODEL`, `JUDGE_PROMPT`]. The judge is an auxiliary synthetic preference signal. It cannot certify clinical validity or override a failed rule.

### 7.4 Properties and audit trail

- **Idempotence.** Finalise twice after each writer, failed repair, template replacement and carry-over. Compare all fields, order, examples, barriers, secondary duties and evidence. No second model call.
- **Synthetic safety grid.** Cross readings just below, at and above every boundary with each clearance and risk tier. Include absent readings and isolated high components. Cross readiness and time with minimum and maximum doctor ceilings, all screening flags, the medicine answer (no effect on the plan), combined diets, barriers, exclusions and locks. Use pairwise combinations for unrelated dimensions and exhaustive checks for interacting limits. Run with network and database disabled. Report the grid size, successful builds, expected refusals and counterexamples.
- **Independent oracle.** Write expected bands and forbidden outcomes directly from the matrix. E/`eval_action_plans.py` → `limit_violations` reuses S/quality → `review_against_constraints`, so a shared defect can pass both. Feed deliberately unsafe units, altered frequencies, omitted duties, wrong references and misleading comparisons into each stage. Require rejection and check what actually persists.
- **Compatibility.** With the flag absent and explicitly false, compare captured request bytes and deterministic outputs to pre-change fixtures for both generators. Freeze clock, IDs, retrieval and client replies. Cover reads, initial generation, swaps, regeneration, errors and metadata. Assert zero frontend changes.
- **Regeneration and storage.** Permute set-valued answers, change one key field at a time, corrupt a saved count, reorder days, alter a lock, simulate stale revisions, tied timestamps and failed metadata writes. Verify correct branch, fresh IDs, exact frozen signatures after reload, no inherited review, no identifier leakage and the transport call ceiling.
- **Evidence and duplicates.** Include wrong-page, unsupported-number, superseded-source, irrelevant-but-similar and missing-source examples. Label a small positive and negative paraphrase set independently and report false positives and misses.

**Per-plan audit.** Extend the existing protected `generation_metadata` and `item_meta` [G]. Keep the generator, model/settings, prompt version, constraint snapshot, existing preference and directive snapshot, driver ranks, usage and quality summary. Add rules, template, evidence and key versions, eligibility decision and reason, ordered item IDs, final validation status and review override codes. For each ID record slot role, primary and secondary duties, supporting field, evidence IDs, source, tactic, check codes, repair outcome and final replacement reason. For regeneration record changed field, counts, skipped reasons and actual calls. An example event is `slot_2 → goal_amount_mismatch → rewrite_failed → bp_monitoring_short → passed`.

Keep failed candidate text, raw prompts, patient records, doctor notes, secrets and exception payloads out of operational logs and evaluation exports. Store only necessary protected snapshots in the existing plan record. Use anonymous synthetic fixtures for the report. Distinguish an attempted proposal from the text ultimately shown.

### 7.5 Worked trace for one fictional patient

This is a hand-worked design example, not a live result or care recommendation.

1. **Inputs.** Use the pattern of E/`eval_action_plans.py` → `MODERATE_INPUT`, `MODERATE_SHAP`. Assume a saved moderate estimate, current smoking, reported BP 145/92 mmHg, weight 92 kg and height 170 cm. BMI = 92 ÷ 1.70² ≈ 31.8. Assume no missing values, no new screening flags, no prescribed-medicine answer of yes, no directive or locks, somewhat ready, 15–20 minutes, halal diet and a busy schedule.
2. **Selection.** First build, no reuse. Positive modifiable drivers are smoking, weight and BP. Age is excluded. BP and smoking require habits. The encoded ceiling is 20 minutes per exercise session and five sessions per week. The BP timing branch selects a check within two months. Give the busy cue to the walk. For this example stop at four purposeful actions once all duties and pillars are covered. Six is a maximum.
3. **Evidence.** Bind cessation support to H §4.6, BP measurement to H §2.2 and its timing to Table 3-E, activity to H §4.4 and lower salt to H §4.9, subject to §5 verification. No tobacco-book citation. The 10-minute delay, walk duration and chosen weekdays are template choices. The readings come from patient evidence. A proposed “15-minute walk” fails against the frozen 10-minute goal even though it fits the time budget.
4. **Writer and fallback.** Assume the slots writer offers that conflicting walk and its permitted rewrite still fails. Use the verified short walking template. Suppose the other three proposals pass. Check the final fields, barrier, example lengths, typed quantities and distinct purposes. The BP log and meal are different actions.

**Illustrative saved plan** · Moderate Risk Action Plan  
“Plan a smoking trigger response, record home BP, walk after meals and choose less salty food.” Keep the existing screening disclaimer [S/fallback_service → `DISCLAIMER`].

| Action and reason | Exact goal and suggested schedule | First step | Barrier tip and measure |
|---|---|---|---|
| Prepare for a smoking trigger. You reported smoking. | Delay a cigarette by 10 minutes · Monday–Friday | Pick a usual smoking trigger and plan a 10-minute delay. | If cravings make this hard, ask a clinic about quit support. Track cigarettes delayed. |
| Walk after a meal. Your estimated BMI is 31.8. | 10-minute walk after a meal · Monday, Wednesday, Friday | Choose a meal for your 10-minute walk. | Busy day? Link the walk to lunch. Track walks completed. |
| Record home BP. Your reported BP was 145/92 mmHg. Arrange a clinic check within two months. | 2 home BP readings · Monday, Thursday | Choose a quiet time on Monday to take two seated readings and log them. | No monitor? Ask your clinic about measurement options. Track readings logged. |
| Choose less salty meals. Your reported BP was 145/92 mmHg. | 1 lower-salt meal · Monday, Wednesday, Friday | At lunch, ask for less kuah on the side. | When eating out, request sauce separately. Track lower-salt meals. |

5. **Save and verify.** Each row has its own factor, pillar, goal and citation mapping. The two BP rows count once toward driver coverage. Expected supported coverage is 3/3, with three open pillars, two required habits, one covered barrier and one template replacement. Persist the new IDs and check the same ordered goals after reload. No doctor review is needed to run those checks.
6. **New plan.** With identical canonical inputs, keep all four goals. Exclude the timed BP item. In one batch a compatible walk step could become “Set a reminder for your after-lunch walk.” A duplicate smoking ID restores its original safe step. No proposed day or amount can change the schedule. Changing readiness instead invalidates reuse and triggers fresh allocation with at most one normal writer call.

## 8. Trade-offs and alternatives

| Choice | Benefit | Cost or reason to defer |
|---|---|---|
| Keep legacy default during evaluation | Reversible rollout and a stable comparator | Whole-plan output can waste text on unmatched actions. Track discarded proposals. |
| Prefer slots as the candidate | Goals, evidence and fallback remain aligned before writing | Requires careful allocation. Repetitive templates can limit variety. Switch only after §7. |
| Templates only | Predictable, inspectable and available offline | Can sound repetitive. Essential as a control and failure path. |
| Controlled wording and synonym checks | Explainable decisions without extra inference | Misses unfamiliar paraphrases and can reject good prose. Measure errors. |
| Best-of-N, extra usefulness retries or fine-tuning | Could improve stylistic variety | Rejected under the approved stack. More calls breach the cost design, and reviewed training data is insufficient. |
| One batch for eligible regeneration | Bounded cost and unchanged goals | A single outage can leave every first step unchanged. Report retention honestly. |

## 9. Owner decisions and remaining risks

1. **Short plans approved.** Use the fixed visit checklist within three cards. Report embedded duties separately from scheduled ones.
2. **Conflicting locks.** Preserve the previous plan and return the §4.6 conflict. Defer any lock-only exception until after V2.
3. **Evidence gaps.** Implement the highest BP band in 3a. Exclude unverified claims and citations to `tobacco_2016` and `mdg_2020` from V2.
4. **Changed inputs.** Allow one normal writer call with zero retries or repairs. Eligible regeneration retains the single step-only batch cap.
5. **Rollout and budget.** Legacy stays default until Commit 7 gates pass. Do not pool checkpoint allowances without explicit approval.
6. **No generated medicine card (21 December 2026).** Machine-generated plans never create a medicine card or mention medication, with the flag on or off. A doctor can still add a locked medicine card by hand, which is preserved like any lock. The `takes_prescribed_medicine` answer stays in the preferences and is shown as a read-only “Continue your prescribed medication” reminder above the cards in `ActionPlanPage.tsx`, a separate frontend change outside the generator commits. This removes the start-small conflict of visit, medicine, diet and exercise in three places. The legacy prompt still says the app adds a medicine item; it is left unchanged to keep the Commit 1 prompt bytes, and still forbids medicine text.
7. **Locks and the cap (21 December 2026).** The doctor's locked actions never cause a refusal. They are always kept and never count when deciding whether duties must be packed or the build refused, so a doctor adding actions never blocks a patient's New plan. They do take the places of optional variety: filler stops once the whole plan, locks included, reaches the cap. This replaces §4.2's “Do not exceed the cap” for locked items only.
8. **Commit 3b evidence and wording (21 December 2026).** Of 21 template citations, 18 are accepted (`index`, or `pdf` for Table 3-E at or above 140/90) and shown only on the cards each claim is approved for. Not shown under V2: the sleep target (C §6.5 gives associations only), the missing-values card's screening citation (C §3.1 p.28 is about professional screening), Table 3-E below 140/90 (AND/OR mismatch, no 12-month band), and Table 3-E on the activity-safety card, which it does not support. The patient's barrier tactics take priority over a template's generic tip; safety tips are never dropped. Fixed behind the flag: break intervals (“every 30 minutes”) were clamped to the session-minute cap; “run a new assessment” tripped the no-exercise check; the alcohol reason did not state the patient's answer; the weight reason promised about 1 mmHg per kg.
9. **Commit 4 checks (21 December 2026).** One check path for every writer, rewrite and swap (`_review_candidate`). With the flag on it adds word limits, merged drivers the text never addresses (a tag alone never counts), refs outside the slot's own excerpts, the same action as another card, and for swaps the same action as the replaced card (compared without the frozen goal). Paraphrases use a versioned synonym list (`S/duplicates`, `SYNONYMS_VERSION`); a booked BP check is a visit, not home monitoring. Duplicate optional template cards are skipped during allocation. The V2 slots prompt (`action-plan-slots-v2-2026-12-21`) adds the rules and each slot's `required_examples`; checklist lines survive the AI's text. Retry limits are unchanged: one rewrite per failing slot, two swap attempts. Flag-off prompts and requests are byte-identical to before.
10. **Commit 5 reuse and persistence (21 December 2026).** `plan_key` is a SHA-256 over canonical JSON (key version, assessment id, card version, validated answers, effective limits without their display text, directive snapshot including its revision, and a rules version hashing the rules file, the evidence file and `GENERATOR_REVISION`). Unordered lists are de-duplicated and sorted. Reuse needs an explicit V2 regeneration, the same key, a complete V2 plan, a one-to-one item/metadata mapping, known factors and pillars, goals that need no tidying, doctor-only locks, every required duty, and the current limit and number checks; each failure records its reason. A reused plan keeps order, goals, merged drivers, wording and locks, with fresh ids, reset progress and review, and zero AI calls. Every V2 save is marked incomplete, then complete after the item order and metadata are written and the reload matches; failures delete the new plan, reads clean up incomplete ones, and a plan built while a newer plan or instruction appeared is discarded (409). The urgent one-card plan is never reused. The evaluation's regeneration step now measures reuse under the flag; Commit 7 changes the harness (§7.3).

11. **Commit 6 first steps (22 December 2026).** `S/steps` sends one batch holding each eligible slot's temporary id, pillar, goal and current step, plus preferences and activity limits. Foods the doctor ruled out are not sent; they are checked locally. Skipped: doctor or locked, safety, check-up, any "within" timing, and cards carrying a packed duty. A suggestion is rejected for any new issue from `_review_candidate`, an amount, frequency or weekday outside the goal, another activity, no link to the goal, naming a limited item (cigarettes, sweet drinks, salt) without cutting it down, or repeating another card. A rewording with the same meaningful words counts as unchanged. A failed whole-plan check restores every step. `single_request()` enforces the ceiling for every V2 regeneration that replaces a plan: a second request raises, SDK retries are 0 and guideline search uses keywords only, so changed-input rebuilds use local excerpts and templates instead of repairs. A first plan (nothing to replace) keeps its repair budget. A template plan that accepts an AI step is labelled `ai_assisted`. Rejected suggestions are left out of saved plans and regeneration metadata, which hold counts and reason codes only. Raw responses may be kept in the optional non-production evaluation cache (`ACTION_PLAN_AI_CACHE_DIR`, synthetic patients only) for reproducibility.

12. **Commit 6a corrections (22 December 2026).** Under V2 a light-activity limit applies to the title, goal, first step, barrier tip, measure and examples of every machine-written card, using a separate word list (`light_only_disallowed_terms`) without everyday words such as "skipping sugar". `S/limited_items` parses common substitutions (swap/replace/switch/substitute, instead of, rather than, choose over): what is taken up must not be limited, and the healthier side must not be given up. Elsewhere a limiting word must govern the limited item itself. Unclear wording is rejected, which includes some long but correct swaps. A first step may not state a repeating schedule unless the goal uses the same words, or is 7 times a week for "every day". These are word-based checks, not language understanding.

13. **Commit 6b outbound privacy (22 December 2026).** A saved goal or first step can quote a measurement from an earlier AI answer. Before the request is built, `S/steps → has_sensitive_content` leaves out any slot whose goal or step holds a quantity the typed parser does not recognise as an action amount (clinical units, guideline thresholds, bare numbers) or wording that states a condition, age or amount. That action keeps its step and counts as `sensitive_content`; if every slot is left out, no request is made. Goals still reveal their topic (a smoking goal implies smoking), and measurements spelled out in words are not detected.

14. **Commit 7 harness (22 December 2026).** E/`eval_action_plans.py` starts each case from empty storage, asks for a first plan and then an explicit New plan. The seeded lock case is a regeneration both times and is excluded from first-plan writer figures. Both plans are scored separately; supported driver coverage ignores a merged driver the text never addresses. Step rates come from the saved counters, only for pairs where the AI was asked, and a disagreement with the plans themselves fails a gate. Unmeasured values stay "not measured", and templates, replayed and live text are labelled. An unbuildable plan is a failed case. Results carry hashes of the cases, scoring, rules, evidence (including the guideline index) and generator; E/`compare_action_plan_evals.py` refuses runs whose first four differ. The original two-regeneration sequence is kept as a test. Citation support is not scored automatically.

15. **Commit 7b accounting (22 December 2026).** The repair rate keeps its definition (answers that arrived). The AI delivery rate is AI-written cards saved divided by slots asked for; for the legacy writer, or a failed writer, by the saved cards the AI may write. Three amounts are kept apart: spent in this run (including failed and stopped cases), equivalent generation cost without the evaluation cache (used per plan, failed builds in the numerator, unknown if a cached search has no recorded embedding cost), and the ledger balance at the conservative rate. First-step counters are checked against an eligibility rule written separately in E/`eval_contracts.py`; whether a kept step was repeated or rejected remains the generator's own count. A judge failure leaves the scores empty. Paired comparisons cover every scheduled case, with a failed build as a loss on "built".

16. **Commits 7c-7d, GPT-6 Luna (22 December 2026).** `gpt-4.1-mini` shuts down on 14 January 2027, so the app and the evaluation move to `gpt-6-luna` (`services/openai_models.py`). Every feature uses reasoning effort `none` and sends no temperature: OpenAI requires its removal at any other effort and does not document it at `none`, so repeated answers may vary more than before. The request settings are tested through the real SDK against a local server, which cannot show that OpenAI accepts them. Luna has no dated version: each run records the returned model and the answer dates, and results describe that date only. Cache writes are priced at their own rate. The same model writes and judges, so judge scores carry self-evaluation bias and stay secondary to the rule checks. Each case and generator has its own answer cache, so samples are separate.

The strongest defensible report statement after successful verification is bounded to the tested versions and cases. Publish the number of plans checked, observed violations, unresolved source mappings, blocked builds and clinician-authored exceptions alongside it. A clean run cannot establish safety for all patients or clinical benefit.
