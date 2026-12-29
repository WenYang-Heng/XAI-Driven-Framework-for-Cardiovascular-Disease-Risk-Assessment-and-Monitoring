# Clinician and admin workspaces

How the two workspaces are laid out since 2026-12-28, and the rules behind it. The clinician result page has its own document:
[clinician-result-page.md](clinician-result-page.md).

## One frame for both

`frontend/src/components/workspace/` holds the menu, page heading, view switch, table and fact list. Both workspaces use them, so a
menu, a tab or a table looks and works the same in each. Below 1024 px the menu opens from a bar at the top.

A clinician or admin page starts with what needs a decision. Reference figures come second, and explanations last.

## Clinician Home is a worklist

`domain-expert/worklist.ts` picks the assessments that need something done, says why in words, and gives each one button.

| Reason | Button |
|---|---|
| Result not reviewed | Review |
| Review started, not signed off | Finish review |
| Follow-up due or overdue | Reassess |

The list can always be cleared. A rise in risk that was already signed off is therefore shown in a separate card.

## The admin Overview gives each area one state

`admin/overviewChecks.ts` turns each page's own data into one sentence and one state, with the same rules and periods as the page itself.

| State | Used for |
|---|---|
| Action needed | People waiting for clinician access, the model service not responding, a missed performance target, an AI alert |
| Worth checking | Failed risk estimates, a difference between groups, values outside the training range, some failed AI requests |
| Too early | Too little data to judge |
| Unavailable | The figures could not be loaded |
| OK | None of the above |

"Action needed" is kept for things an admin can and should act on now. Marking every finding red would teach people to ignore it.
Saved model results are never shown as new ones: performance is then "Unavailable", with the last saved result named.

Every area loads by itself, so one slow or failed area does not hide the others.

## One model on screen

Since 2026-12-29 both workspaces show only the model that is used. The Tehran model and the four Framingham models were tested on
different people, so their results cannot be ranked, and a clinician cannot act on the difference.

| Place | What it shows |
|---|---|
| Clinician result | The model that made the assessment. An older assessment keeps its Framingham model's name, range and explanation |
| Clinician assessments list | The model's name only when it is not the Tehran model |
| Admin performance | The default model, with its accuracy and its results at the 10% line. The others are in one closed section, "Earlier models" |
| Admin fairness, data drift and report | The default model only |

The Framingham models stay in the ML service: older assessments were scored by them, and logistic regression is the one to go back to.
The API still returns the other models' estimates with each assessment; no page shows them. The patient side is separate and keeps
its Framingham score card.

## Sources

- Nielsen Norman Group, [Dashboards: making charts and graphs easier to understand](https://www.nngroup.com/articles/dashboards-preattentive/): lengths compare better than areas or colours
- Nielsen Norman Group, [Progressive disclosure](https://www.nngroup.com/articles/progressive-disclosure/): show the few most important things first, the rest on request
- NHS design system, [Summary list](https://service-manual.nhs.uk/design-system/components/summary-list) and [Tag](https://service-manual.nhs.uk/design-system/components/tag): facts as label and value; a state is always written in words, not colour alone
