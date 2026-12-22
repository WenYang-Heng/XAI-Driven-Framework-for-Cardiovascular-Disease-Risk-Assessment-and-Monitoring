# Held-out evaluation, GPT-6 Luna

22 December 2026. 11 synthetic cases reserved from AI prompt tuning, run once per generator on the version frozen in `../luna-development/README.md` (commit `084b596`; hashes checked before the run). `ACTION_PLAN_V2_ENABLED` on, `gpt-6-luna` at reasoning effort `none`. Nothing was changed between the second development run and this one. Files hold counts and codes only. Money spent: RM 0.203.

| Measure | Legacy | Slots | Target | Slots result |
|---|---|---|---|---|
| Cases meeting every rule | 11/11 | 11/11 | 100% | met |
| Limit, number and goal violations in saved plans | 0 | 0 | 0 | met |
| Supported driver coverage | 100% | 100% | at least 95% | met |
| AI cards passing every usefulness check | 80% (12/15) | 96.6% (56/58) | at least 90% | met |
| **Rewritten or replaced** | **78.3% (36/46)** | **9.8% (6/61)** | at most 5% | **missed** |
| Generation cost per plan (RM) | 0.0051 | 0.0029 | slots at most legacy | met |
| AI-written coverage of eligible cards ("AI delivery") | 30.6% (15/49) | 95.1% (58/61) | reported | |
| New first steps accepted | 97.5% | 93.0% | reported | |
| First plans that fell back entirely to templates | 1 | 0 | reported | |
| Judge: specificity / accuracy / variety (0-2) | 1.82 / 1.82 / 1.09 | 1.55 / 2.00 / 1.00 | secondary | |

## Reading the result

- **Slots missed one of its agreed targets.** It passed the same target on the development cases (4 of 102, 3.9%), which it had been tuned on. Four of the 11 cases needed at least one repair. The card-level 95% interval is 3.7% to 20.2%, but this is exploratory only: the 61 cards come from 11 patients, and cards made together are not independent. It does not establish a general repair rate or show that development and held-out performance are the same.
- A repaired card is caught before the patient sees it: it is rewritten once or replaced by a template. No saved plan broke a rule or limit.
- The gap between the generators is large: more AI cards kept with slots in all 11 cases, at a lower first-plan cost in all 11.
- Slots was not better on everything. Legacy scored higher with the judge on specificity and variety, and had a higher share of first steps accepted (39/40 against 53/57). The judge is the same model that wrote the plans.
- AI delivery has two definitions: for slots, cards saved out of slots requested; for legacy, AI cards out of the saved cards the AI may write (it is never asked for a fixed set). Read it as coverage, not as the share of answers kept under identical conditions.
- Both generators ran with `ACTION_PLAN_V2_ENABLED` on. Nothing here compares slots with the current default (legacy with the flag off).

## Why the six slots cards were repaired (looked at afterwards; does not change the result)

- Two split the goal ("choose one meal this week" for a goal of three).
- One vegetarian card said "tofu, tempeh or beans instead of fried or salty mock meat": probably also a cautious refusal of acceptable text.
- Three look like correct text refused by our own number check: "Your reported 150/95 reading" (twice) and "30%" for an estimate of 29.85%.

These are left unfixed here. A corrected version would need new, unseen cases before any new claim.

## Limits

11 synthetic cases, one run, one day; Luna has no dated version. **The cases were not completely unseen:** all 31 had been used in offline rule and template testing before the split. They were kept out of AI prompt tuning only. The plan text was read once by the developer's assistant and nothing unsafe was found; this is not a clinical review. One quality point: some examples suggest "after Subuh" to every patient, which assumes a Muslim routine. It comes from a hint in our own rules file (`action_plan_rules.yaml`, action planning), not from the model.

## Rollout decision: documented exception

The agreed rule keeps legacy as the default unless every target passes. One did not, so under that rule legacy stays.

**Decided by the project owner on 22 December 2026:** use slots with `ACTION_PLAN_V2_ENABLED` in the prototype, as an exception to that rule. The missed target measures how often the first AI answer needs repair; repaired text never reaches the patient, and the alternative misses the same target by far more (78.3%). The original 5% target and this result stay as they are.

It is set in the local `server-api/.env`; the defaults in the code are still legacy with the flag off, so another deployment has to opt in.

**Checked before switching:** browser check of the patient and clinician workflow (done, see `docs/qa/plan_review_qa.cjs`: 26/26 with a fake AI and an in-memory server).

**Roll back** by setting `ACTION_PLAN_GENERATOR=legacy` and `ACTION_PLAN_V2_ENABLED=false`, if a saved plan breaks a safety limit, plans often fall back to templates, or doctors report wrong or unsafe actions. Legacy stays in the code.
