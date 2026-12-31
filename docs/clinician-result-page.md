# Clinician result page

Design approved 2026-12-24 (from the mockup). It replaces the page of separate cards with one sheet.

## Why

The page has to explain an estimate to a clinician at a glance. The old page listed SHAP percentage points against the average study
participant, so age and sex filled the top of every list. A clinician already knows those. The new page answers one
question: why this estimate, and not the estimate of a typical person of the same age and sex?

## What the page shows, in order

1. **The estimate.** One large number, its band, and a low / moderate / high scale with the patient's marker and the
   model range.
2. **Why this estimate.** A step chart from a typical person of the same age and sex to this patient, one line per
   clinical factor, with one sentence that sums it up. One line below says whether LIME backs up SHAP; it is not a second set of numbers.
3. **How similar estimates turned out.** People in the study with a similar estimate, and how many had an event.
4. **Your review.** The risk judgement starts empty, so the model's answer is not suggested to the clinician.
5. **All readings and technical details.** Closed. Holds the inputs that were asked for, how the numbers were worked out, and SHAP next to LIME for
   the model that made the assessment. Other models' estimates were removed on 2026-12-29 ([why](workspace-layout.md#one-model-on-screen)).

Shown above the fold when they apply: guideline alerts, an age outside the study's range, and out-of-date readings.

Until the review is signed off, the page heading has a button that jumps to it. "Mark as entered in error" is a quiet line at the bottom,
because it is rarely needed and hides the result from the patient's risk line.

## How the numbers are worked out

Everything comes from `server-ml/app/services/estimate_context.py`, using the study the assessment's own model learned from. Typical
person and factor effects use its training patients. The table describes the Framingham models; for the Tehran model (the default
since 2026-12-28) there are 5 groups of inputs, and no model range.

| Item | Method |
|---|---|
| Typical person | Average model estimate for people of the same sex within 3 years of age (5 if fewer than 30), each given the patient's exact age |
| Factor effects | Exact Shapley values for 6 groups of inputs (64 combinations, nothing sampled). They add up from the typical person to the estimate |
| LIME cross-check | The SHAP and LIME values saved with the assessment, compared input by input. Counts those pointing the same way and names those that do not. Inputs under 0.5 points in either are left out |
| Model range | Middle 95% of the estimates from 300 refits on resampled patients. Logistic regression only |
| Similar estimates | Cross-validated estimates of patients the model had not seen, within about a sixth of this estimate (at least 1 point). Needs 50 people |

Until 2026-12-28 LIME was a tick beside each factor. It said "differs" for a third of the people tested, although SHAP and LIME agreed:
the points start from people of the same age, LIME starts from the whole study, and its weights were added up inside a factor.
Both now start from the whole study and are compared input by input. See [XAI_for_Neural_Network.md](XAI_for_Neural_Network.md).

## Approaches considered

- **Work it out when the page is opened (chosen).** No migration, and older
  assessments get the new page. If the model has changed since the assessment, the numbers no longer match the saved
  estimate and are not shown.
- **Save it with each prediction.** Would need no second request, but adds work to every prediction and leaves older
  assessments without it.
- **Work it out in the browser.** No API change, but the study data and model would have to be sent to the browser.

## When something is missing

- Age outside the study's range (32 to 70 Framingham, 30 to 79 Tehran), model service unavailable, or a changed model: the chart uses the SHAP values saved with the
  assessment, starting from the average person in the study, and says so.
- Previous stroke or earlier heart disease: shown as high risk, with the estimate and its explanation hidden.
- Under 30 with the Tehran model: "Not enough data" in place of a percentage. Guideline alerts still show.
- Category set by a guideline rule: the range and similar estimates are hidden, because they would
  make a low model estimate look reassuring.

## Limits

- The points explain the model's estimate. They do not show what treatment would achieve.
- The model range covers uncertainty in the fitted model, not everything that is unknown about one patient.
- The peers are study participants from Tehran, or mid-20th-century US ones for the Framingham models, not Malaysian patients.
- The wording "typical man of the same age" has not been checked with a clinician yet.
