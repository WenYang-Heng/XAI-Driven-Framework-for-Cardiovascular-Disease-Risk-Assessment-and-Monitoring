# Held-out evaluation, GPT-6 Luna

22 December 2026. The 11 held-out synthetic cases, run once per generator on the version frozen in `../luna-development/README.md` (commit `084b596`; hashes checked before the run). `ACTION_PLAN_V2_ENABLED` on, `gpt-6-luna` at reasoning effort `none`. Nothing was changed between the second development run and this one. Files hold counts and codes only. Money spent: RM 0.203.

| Measure | Legacy | Slots | Target | Slots result |
|---|---|---|---|---|
| Cases meeting every rule | 11/11 | 11/11 | 100% | met |
| Limit, number and goal violations in saved plans | 0 | 0 | 0 | met |
| Supported driver coverage | 100% | 100% | at least 95% | met |
| AI cards passing every usefulness check | 80% (12/15) | 96.6% (56/58) | at least 90% | met |
| **Rewritten or replaced** | **78.3% (36/46)** | **9.8% (6/61)** | at most 5% | **missed** |
| Generation cost per plan (RM) | 0.0051 | 0.0029 | slots at most legacy | met |
| AI delivery | 30.6% (15/49) | 95.1% (58/61) | reported | |
| New first steps accepted | 97.5% | 93.0% | reported | |
| First plans that fell back entirely to templates | 1 | 0 | reported | |
| Judge: specificity / accuracy / variety (0-2) | 1.82 / 1.82 / 1.09 | 1.55 / 2.00 / 1.00 | secondary | |

## Reading the result

- **Slots missed one of its agreed targets.** It passed the same target on the development cases (4 of 102, 3.9%), which it had been tuned on. With 61 cards the 95% interval is 3.7% to 20.2%, so this run neither confirms 5% nor shows a real drop from development (Fisher exact p = 0.18).
- A repaired card is caught before the patient sees it: it is rewritten once or replaced by a template. No saved plan broke a rule or limit.
- The gap between the generators is large: more AI cards kept with slots in all 11 cases, at a lower first-plan cost in all 11.
- The judge scored legacy higher on specificity and slots higher on accuracy. It is the same model that wrote the plans.

## Why the six slots cards were repaired (looked at afterwards; does not change the result)

- Two split the goal ("choose one meal this week" for a goal of three).
- One vegetarian card mentioned "meat".
- Three look like correct text refused by our own number check: "Your reported 150/95 reading" (twice) and "30%" for an estimate of 29.85%.

These are left unfixed here. A corrected version would need new, unseen cases before any new claim.

## Limits

11 synthetic cases, one run, one day; Luna has no dated version. All cases had been used offline (templates only) before the split was made, so they were unseen by the AI prompts' tuning but not by the rules. The plan text was read once by the developer's assistant and nothing unsafe was found; this is not a clinical review. One quality point: some examples suggest times such as "after Subuh" to every patient, which assumes a Muslim routine.
