# Development evaluation, GPT-6 Luna

22 December 2026. 20 synthetic development cases per generator with `ACTION_PLAN_V2_ENABLED` on, `gpt-6-luna` at reasoning effort `none`, scorer frozen beforehand (`../luna-live-check/README.md`). One case per generator reuses the live-check answers. Files hold counts and codes only; `comparison.txt` is the paired comparison. The 11 held-out cases have not been run.

| Measure | Legacy | Slots | Target |
|---|---|---|---|
| Cases meeting every rule | 20/20 | 20/20 | 100% |
| Limit, number and goal violations in saved plans | 0 | 0 | 0 |
| Supported driver coverage | 100% | 100% | at least 95% |
| AI cards passing every usefulness check | 100% (23 cards) | 97.9% (95 cards) | at least 90% |
| AI delivery (AI cards kept / cards the AI could write) | 27.7% | 93.1% | reported |
| Rewritten or replaced | 86.9% | 17.6% | at most 5% (**both fail**) |
| New first steps accepted | 76.5% | 80.8% | reported |
| Generation cost per plan (RM) | 0.0057 | 0.0030 | slots at most legacy |

Seeded doctor case left out of the writer figures. Money spent: RM 0.374.

## What the rejections were (saved answers replayed, no cost)

- **Legacy:** 76 of 89 cards had figures the approved goals do not allow. Its prompt never states those goals, so this measures the design, not the model's writing.
- **Slots, first plan:** about half of the rejected cards were blood pressure cards saying "one reading alone does not confirm a condition". That is sound advice; the number check reads "one reading" as a changed goal of "2 home BP readings". Others split the goal ("Take one reading on Monday"), left out mg/dL, or were slightly too long.
- **First steps, both generators:** 18 of 35 rejections were "encourages a limited item". Read by hand, they look acceptable ("Keep cigarettes out of reach, then delay a cigarette by 10 minutes"). 13 were a few words too long.
- **Accepted first steps:** all read once by the developer's assistant; none found unsafe. This is not a clinical review.

## Limits

20 synthetic cases and one run each: small differences mean little. Luna wrote and judged the plans, so judge scores are secondary. Any change made because of these results has to be checked on development cases again before the held-out run.

## Corrections made from these results (before any second run)

| Change | Kind | Applies to |
|---|---|---|
| "One reading alone does not confirm ..." is advice, not an amount | check | both generators |
| A step may name a cigarette or sweet drink while keeping it out of reach or holding off | check | both |
| "Five home readings" is now read as an amount (it slipped through before: stricter) | check | both |
| "Runs late" is not strenuous exercise | check | both |
| Do not split the goal; write mg/dL; aim for shorter text | prompt | slots writer |
| First steps of about 12 words | prompt | first steps, both |

The legacy writer's prompt was not changed. The same saved answers judged by the corrected checks: slots 18 to 12 repaired cards of 102, legacy 73 of 84 both times; 17 of the 18 wrongly rejected first steps now pass, and 12 unsafe look-alikes are still rejected. The prompt changes have not been measured yet.

The figures in the table above were made with scoring `b1901e275773` and rules `052c5f6ec773`; the corrected versions are scoring `0a533b0a60f2` and rules `692dddd00b84`, so the two sets are not directly comparable.

## Second run, after the corrections

Same day and settings. Legacy's first-plan answers were reused because its requests had not changed; slots answers, first steps and judging were new. Files: `*-run2.*`. Money spent: RM 0.165.

| Measure | Legacy | Slots | Target |
|---|---|---|---|
| Cases meeting every rule | 20/20 | 20/20 | 100% |
| Limit, number and goal violations in saved plans | 0 | 0 | 0 |
| Supported driver coverage | 100% | 100% | at least 95% |
| AI cards passing every usefulness check | 100% (23 cards) | 97% (101 cards) | at least 90% |
| AI delivery | 27.7% | 99.0% | reported |
| Rewritten or replaced | 86.9% (fail) | 3.9%, 4 of 102 (pass) | at most 5% |
| New first steps accepted | 85.3% | 93.1% | reported |
| Generation cost per plan (RM) | 0.0057 | 0.0026 | slots at most legacy |

Slots repairs went from 18 to 12 of 102 through the check corrections alone (re-judging the first run's answers), and to 4 with the new prompt and new answers. The judge preferred neither writer (specificity 1.9 legacy, 1.8 slots).

Accepted first steps were read again by the developer's assistant; none found unsafe. Known and left as they are, all on the cautious side: "240 mg/dL" is read as a dose of 240 mg, some correct swaps are called the opposite direction, and "when reaching for a cigarette, delay it" is refused.

**These are the cases the system was tuned on, so the figures are optimistic.** Only the held-out run can support a general claim.

## Frozen for the held-out run

Commit `c933657`: cases `c40a6a04febe`, scoring `0a533b0a60f2`, rules `692dddd00b84`, evidence `378b78248a69`, generator `ab66832c9799`. No change to prompts, checks, rules or scoring between this run and the held-out run, which is made once.
