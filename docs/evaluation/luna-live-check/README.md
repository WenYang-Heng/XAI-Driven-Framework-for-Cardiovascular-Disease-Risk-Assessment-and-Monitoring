# GPT-6 Luna live check and scoring correction

22 December 2026. One synthetic development case (`score_card_assessment`) per generator, `gpt-6-luna` at reasoning effort `none`. The files hold counts and codes only.

| File | AI answers | Scorer |
|---|---|---|
| `legacy-original.json`, `slots-original.json` | live | before the correction |
| `legacy-corrected.json`, `slots-corrected.json` | the same answers, replayed at no cost | after the correction |

**Why the scorer changed.** "Names the patient's own value" compared fixed phrases. It missed "Your estimated BMI is about 32" (two slots cards) and gave credit for the same digits in another sense ("Walk 145 steps", "Around 24% of people smoke"). It now reads typed measurements about the patient, for blood pressure, BMI, weight, cholesterol and estimated risk. This was found and fixed before the other 19 development cases and all held-out cases were run.

**Effect.** AI cards passing every usefulness check: slots 4/6 to 6/6, legacy 2/2 unchanged. Nothing else in either report changed except the call counts and the money spent, which show the replay. Template-only scores for all 31 cases are unchanged. Every replayed request was found in the cache, so the requests to the AI did not change.

**Frozen for the development and held-out runs:** scoring `b1901e275773`, cases `c40a6a04febe`, rules `052c5f6ec773`, evidence `378b78248a69`. `scripts.compare_action_plan_evals` refuses runs where these differ.

**Counting.** The development run reuses these saved answers, so it contains one case per generator collected before the scorer was corrected. One case says nothing about which generator is better.
