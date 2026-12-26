# AI Assistant monitoring

Design for the **AI Assistant** tab in the admin panel. Approved 2026-12-27: counts only, no patient ratings yet.

## Why

The chatbot and the action plan writer send requests to OpenAI. Until now their results went only to the server log, which is lost when the API container is replaced. An administrator could not see how often the safety checks worked, whether the AI was down, or what it cost.

Safety comes first on the page, then whether the AI works, then cost. This follows Stanford Health Care's monitoring framework (is the system running, are its outputs good, is it used; with alert levels set in advance) and the Joint Commission and CHAI guidance on responsible AI in healthcare (a dashboard, and closer monitoring for tools nearer to patient care).

## What is saved

One row in `ai_events` for each chat message, and one for each action plan request to OpenAI:

- the time, the feature (`chatbot` or `action_plan`) and the outcome
- a fixed reason code for a blocked or failed answer
- the model, tokens, estimated cost and how long the AI took

**Never saved:** who asked, their address, the message, the answer, or any health detail. The reason column accepts short codes only, so text cannot end up in it by mistake.

| Outcome | Meaning |
|---|---|
| `ai_answer` | The AI answered and passed the checks. For an action plan: the AI replied. The checks on each action come later and are not counted here |
| `prepared` | The app answered by itself; no AI was needed |
| `off_topic` | Not about heart health or the app; politely declined |
| `blocked` | A safety check stopped the AI's answer; the patient got prepared text |
| `unavailable` | The AI failed; the patient got prepared text |
| `emergency` | The message looked like an emergency; the patient was told to call 999 |
| `limit_reached` | The usage limit was reached; the patient was asked to wait |
| `error` | The app itself failed and gave no answer |

Saving happens in the background, so a slow or broken database can never delay a reply, least of all the emergency one. At most 60 events a minute are saved, because the chatbot is open to anyone.

## Alert levels

These are the project's own starting values, not taken from the guidance:

- **AI failing:** at least 3 failed requests in the last 24 hours, and more than 5% of the requests in that time.
- **Budget:** 80% of the monthly budget (`AI_BUDGET_RM`, RM20 unless changed). It only warns. It does not stop requests.

## Limits

- The page counts what the app caught. It cannot show that the answers it did not block were medically correct, or find an emergency the app missed.
- Cost is estimated from tokens and OpenAI's list prices, at a fixed exchange rate. OpenAI's bill is the exact figure. Guideline searches are not included (a fraction of a sen each).
- A chat closed before the answer finishes is not counted.
- OpenAI reports tokens only when an answer finishes. An answer that was stopped part-way (blocked while being written, or timed out) shows no cost.
- Counting starts when this version goes live. Earlier use is not shown.

## OpenAI storage

Every chat and action plan request sets `store=false`. Otherwise OpenAI keeps the messages and answers for at least 30 days. OpenAI still keeps separate abuse-monitoring logs for up to 30 days, which only an approved agreement with OpenAI changes.

## Approaches considered

1. **A small table of our own (chosen).** Holds exactly the counts the page needs, and nothing leaves the project.
2. **Reuse `activity_logs`.** No new table, but that log names the user on every row, which would tie a person to an emergency message.
3. **An outside tool such as Langfuse.** Rich charts, but it stores patients' messages with another company.

Left for later: patient ratings (after the user study, because they change the chat being tested) and this section in the monitoring report.
