# CVD Risk Assessment API

FastAPI frontend-facing backend for the cardiovascular disease risk assessment system.

The service is responsible for:

- proxying model and prediction requests to `server-ml`
- validating single and batch prediction inputs
- storing prediction, upload, batch-row, and activity history
- exposing history and admin summary endpoints for the frontend

Storage backend, in order of preference:

1. `DATABASE_URL` set: direct Postgres (use the Supabase **Session pooler** URI; the direct `db.<ref>.supabase.co` host is IPv6-only on the free plan).
2. `SUPABASE_URL` + `SUPABASE_SECRET_KEY` (or `SUPABASE_SERVICE_ROLE_KEY`) set: inserts through the Supabase REST API. The clinician workflow requires option 1.
3. Neither: in-memory storage for local development and tests.

All tables have RLS enabled with no policies, so this service must use the secret/service-role key or a direct DB connection.

`app/features.py` defines 16 model inputs, but an assessment asks for, sends and saves only what its model needs (`required_inputs`):

- **Tehran model (default), 12:** `sex`, `age`, `current_smoker`, `bp_meds`, `prevalent_stroke`, `prevalent_chd` (earlier heart disease), `diabetes`, `tot_chol`, `hdl`, `sys_bp`, `dia_bp`, `glucose`. The model reads all but `dia_bp`, which the very high blood pressure warning needs.
- **Framingham models, 15:** the same without `hdl`, plus `cigs_per_day`, `prevalent_hyp`, `bmi` and `heart_rate`. A request without them is refused, never filled with a guess.

Batch files need the columns of the chosen model, with cholesterol, HDL and glucose in mg/dL. Extra columns are ignored. Older assessments have other inputs saved and still open.

Safety rules (`app/services/clinical_safety.py`) come before the model: earlier heart disease or a previous stroke is always high risk and has no percentage, and nobody under 30 gets a percentage from the Tehran model.

## Requirements

- Python 3.10–3.12
- `server-ml` running on `http://localhost:8001` by default

## Setup

```powershell
cd server-api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `SERVER_ML_BASE_URL` to the ML service URL. For sign-in, copy the same project URL and publishable key used by the frontend into `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY`. With the database and server-only credentials blank, the API stores records in memory and loses them on restart.

## Run

```powershell
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Open:

- API root: http://localhost:8000
- Health check: http://localhost:8000/api/health
- Interactive docs: http://localhost:8000/docs

## Key Endpoints

- `GET /api/models`
- `GET /api/models/{model_name}/metrics`
- `POST /api/predictions`
- `POST /api/predictions/batch`
- `GET /api/history/predictions/{user_id}`
- `GET /api/history/uploads/{user_id}`
- `GET /api/history/uploads/detail/{upload_id}`
- `POST /api/activity/login`, `POST /api/activity/logout`: record the signed-in user's sign-in or sign-out
- `GET /api/admin/overview?days=30`: assessments by risk level and day, active users, failed runs
- `GET /api/admin/ai-assistant?days=30`: chat and action plan results, OpenAI failures, tokens and estimated cost (counts only, see [the design](../docs/ai-assistant-monitoring.md))
- `GET /api/admin/performance`: model results against the targets (last saved results when server-ml is down)
- `GET /api/admin/fairness?model_name=`, `GET /api/admin/drift?days=90`: calculated by server-ml
- `GET /api/admin/activity-logs`: `page`, `page_size`, `search`, `sort_order`, `category`, `status`, `days`
- `POST /api/admin/reports`: `{"days": 30}`, everything above in one report
- `POST /api/reminders/process-due?dry_run=true`
- `POST /api/chatbot/message`, `POST /api/chatbot/stream` (server-sent events)
- `GET /api/admin/models`: models with the admin-selected default
- `PUT /api/admin/models/default`: `{"model_name": "tehran_network"}`

## Patient sessions

Send the Supabase access token in the `Authorization: Bearer <access_token>` header for profiles, saved check-ins, assessment history and reminders. The account ID must match the signed-in user. The stateless `/api/patient-assessments/simulate` endpoint does not save or read records.

## Clinician Workflow Endpoints

Send the Supabase session access token in the `Authorization: Bearer <access_token>` header. The API verifies the account with Supabase Auth and checks the administrator-assigned `app_metadata.role`. Clinical routes require `DOMAIN_EXPERT`. Any `clinician_id` in the request must match the signed-in account. A clinician can access cases they created or were assigned.

Set `SUPABASE_URL` and a project API key in the API environment. For authentication alone, `SUPABASE_PUBLISHABLE_KEY` is sufficient. Use `DATABASE_URL` for persistent clinical visits and apply all migrations before startup.

Patient-linked assessment submissions accept a UUID `submission_id`. Reuse it when retrying the same visit payload. The API returns the original result for a committed visit. History accepts `limit` (1–500) and `offset` after filtering.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/clinician/overview?clinician_id=` | Home page: counts, needs review, rising risk (band up or +5 points since last visit), follow-ups due within 14 days, risk mix, recent |
| `GET` | `/api/clinician/assessments?clinician_id=&status=&risk_level=&patient_case_id=&unlinked=&q=` | Assessment history with filters |
| `POST` | `/api/clinician/assessments` | Quick assessment without a patient (`{"features": {...}}`, the inputs the default model needs) |
| `POST` | `/api/clinician/assessments/{result_id}/link` | Attach a quick assessment to a patient (once) |
| `GET` | `/api/clinician/assessment-inputs?clinician_id=` | The inputs the default model needs, so the quick form knows what to ask |
| `GET` | `/api/clinician/worklist?clinician_id=` | Unreviewed assessments (highest risk first), drafts, recently signed off |
| `GET` | `/api/clinician/patients?clinician_id=&q=` | My patients with their latest risk |
| `POST` | `/api/clinician/patients` | Create a patient profile (demographics + history, with a source tag) |
| `GET` | `/api/clinician/patients/{id}?clinician_id=` | Profile, measurements and assessment timeline |
| `PATCH` | `/api/clinician/patients/{id}` | Update profile/history (provenance updated per field) |
| `POST` | `/api/clinician/patients/{id}/measurements?clinician_id=` | Record vitals/labs (BMI derived from height and weight) |
| `GET` | `/api/clinician/patients/{id}/prefill?clinician_id=` | The inputs the default model needs, with source, age in days, staleness and missing fields |
| `POST` | `/api/clinician/patients/{id}/assessments` | Save today's readings and confirmed history, run the default model, return the prediction |
| `GET` | `/api/clinician/assessments/{result_id}?clinician_id=` | Assessment with inputs, XAI, patient and reviews |
| `PUT` | `/api/clinician/assessments/{result_id}/review` | Save a draft verdict or sign off (`sign_off: true` requires `clinical_action`; signed-off reviews are locked). Optional `follow_up_on` date |

Staleness rules: vitals older than 90 days and labs older than 365 days are flagged.

## Tests

```bash
cd server-api
python -m pytest tests
```

The default suite uses in-memory storage and mocked predictions. To exercise real transaction rollback, concurrent retries and history pagination, set `CARDIOXAI_TEST_DATABASE_URL` to a disposable Postgres database with the migrations applied and the `auth.users` table available. The integration test creates synthetic accounts and assessments in that database.

## Reminder Email Notifications

The API and the Edge Function both require a private `REMINDER_PROCESSOR_TOKEN`, including for dry runs. Leaving it empty disables processing. Both skip email delivery unless `SMTP_USER` and `SMTP_PASSWORD` are configured. This also applies to appointment reminders one day and one hour before a visit.

For Gmail, use a separate project account with 2-Step Verification and create an app password (Google Account → Security → App passwords). Never use your personal account's password.

Configure these values in `.env`:

```powershell
SMTP_HOST=smtp.gmail.com
SMTP_PORT=465
SMTP_USER=your_project_account@gmail.com
SMTP_PASSWORD=your_16_character_app_password
REMINDER_PROCESSOR_TOKEN=your_internal_processor_token
```

`REMINDER_PROCESSOR_TOKEN` is required: without it `process-due` (here and in the Edge Function) answers 503.

`REMINDER_EMAIL_FROM` is optional; with SMTP it defaults to `CardioXAI <SMTP_USER>`.

Test without sending email:

```powershell
Invoke-RestMethod -Method Post "http://localhost:8000/api/reminders/process-due?dry_run=true" -Headers @{
  "X-Reminder-Processor-Token" = "your_internal_processor_token"
}
```

Send due reminder emails:

```powershell
Invoke-RestMethod -Method Post "http://localhost:8000/api/reminders/process-due" -Headers @{
  "X-Reminder-Processor-Token" = "your_internal_processor_token"
}
```

### Supabase Scheduled Reminder Emails

For reminders to send while the app is closed, deploy the Supabase Edge Function and schedule it with Supabase Cron.

Deploy the Edge Function:

```powershell
supabase functions deploy process-reminders --project-ref your-project-ref --no-verify-jwt
```

Set Edge Function secrets:

```powershell
supabase secrets set SMTP_USER=your_project_account@gmail.com
supabase secrets set SMTP_PASSWORD=your_16_character_app_password
supabase secrets set REMINDER_PROCESSOR_TOKEN=your_internal_processor_token
```

`SUPABASE_URL` and the service-role key are provided to every Edge Function automatically (custom secrets may not start with `SUPABASE_`). `--no-verify-jwt` is needed because the cron job authenticates with `X-Reminder-Processor-Token`, and newer publishable keys are not JWTs; always set `REMINDER_PROCESSOR_TOKEN` when deploying this way.

`SMTP_HOST` and `SMTP_PORT` default to `smtp.gmail.com` and `465` (implicit TLS). Use 465 in the Edge Function (verified 2026-12-21: Supabase reaches Gmail on 465); hosted platforms often block outbound port 587. A send that fails is marked with its error and not retried. Check with `?dry_run=true` first.

Edge Function tests (no Deno needed): `node --test "supabase/functions/process-reminders/*.test.ts"`.

Store scheduler secrets in Supabase Vault from the SQL editor:

```sql
select vault.create_secret('https://your-project-ref.supabase.co', 'project_url');
select vault.create_secret('your_supabase_publishable_or_anon_key', 'function_invoke_key');
select vault.create_secret('your_internal_processor_token', 'reminder_processor_token');
```

After migration `015_patient_engagement.sql` is applied, schedule the processor:

```sql
select public.schedule_reminder_email_processor('*/5 * * * *');
```

To stop the schedule:

```sql
select public.unschedule_reminder_email_processor();
```

The ML output is a decision-support risk estimate and should not be presented as a final medical diagnosis.

## Chatbot guideline retrieval (RAG)

The Virtual Care Navigator (`/api/chatbot/message`, and `/api/chatbot/stream` for server-sent events)
grounds its answers in two kinds of knowledge:

- **Guideline excerpts** from evidence-based clinical guidelines, retrieved per message.
- **App help** (`app/knowledge/app_help.json`, committed): plain-language descriptions of the app's own
  features (risk levels, confidence, check-in history, action plan, reminders). Update it when a feature changes.

### Indexed guidelines

| Guideline | Region | Status |
| --- | --- | --- |
| Malaysian Hypertension CPG 2018 | Malaysia | indexed |
| Malaysian CVD Prevention CPG 2017 | Malaysia | indexed |
| Malaysian Dyslipidaemia CPG 2023 | Malaysia | indexed |
| Malaysian T2DM CPG 2020 | Malaysia | indexed |
| WHO Physical Activity Guidelines 2020 | WHO | indexed |
| WHO Salt Substitutes Guideline 2025 | WHO | indexed |
| WHO Tobacco Cessation Guideline 2024 (behavioural support only) | WHO | indexed |
| UK NICE Hypertension Guideline NG136 | UK | indexed |
| UK NICE CVD Risk Guideline NG238 | UK | indexed |
| Malaysian Tobacco Use Disorder CPG 2016, Malaysian Dietary Guidelines 2020 | Malaysia | PDF needed |
| ESC CVD Prevention 2021, ESC Blood Pressure 2024, ACC/AHA Primary Prevention 2019, AHA Dietary Guidance 2021 | Europe / US | PDF needed |

File names, page ranges and source links are in `app/services/guideline_sources.py`. Only
patient-relevant pages are indexed; pharmacological chapters, dosing tables, appendices and references
are excluded, and any passage mentioning a drug name or class is dropped. Key tables that PDF extraction
garbles are added as hand-written passages. **Action plans use only the Malaysian guidelines**
(`MALAYSIAN_SOURCE_IDS`); the chatbot uses all of them and, when guidelines from different regions give
different numbers, names both instead of blending them.

The PDFs and the built index are **not committed** (copyrighted). Build the index locally (needs `OPENAI_API_KEY`):

```bash
cd server-api
.venv/Scripts/python -m scripts.build_guideline_index --pdf-dir app/knowledge/guidelines --pdf-dir "<other folder with CPG PDFs>"
# add --dry-run to preview chunk counts without calling OpenAI
```

Restart the API after rebuilding. Without an index the chatbot still works, just without guideline
grounding; the server log prints `rag hits=N sources=...` for each message.

### How retrieval works

1. **Query.** Short follow-ups ("what about salt?") are combined with the previous question. A question
   with no topic of its own ("What should I focus on first?") is searched once per top risk factor from
   the page the patient is on. All sub-queries are embedded in **one** OpenAI call; there is no extra
   model call for rewriting or reranking.
2. **Hybrid search.** Embedding similarity and BM25 keyword scores are merged with weighted reciprocal
   rank fusion (keywords weigh half). The two best embedding matches are always kept; a top keyword match
   can rescue an excerpt the embedding scored slightly under the threshold (exact terms such as HbA1c or DASH).
3. **Diversity.** At most two excerpts per page, and near-duplicates are skipped.
4. **Citation check.** The model cites guidelines by name. `chatbot_citations.py` removes any guideline
   name the reply mentions without having been given an excerpt from it; the remaining cited guidelines
   are returned as `sources` and shown to the patient as "Based on" chips.

Without `OPENAI_API_KEY` retrieval falls back to BM25 only, which never counts as an in-scope signal.

### Retrieval evaluation

`tests/rag_eval/questions.json` holds 41 questions (25 core, 4 follow-ups, 3 page-context, 6 on topics
only the new guidelines cover, 3 out of scope), each with the guideline pages that answer it.
A hit means an expected page is among the 4 retrieved excerpts.

```bash
.venv/Scripts/python -m scripts.eval_retrieval --label my-run --out tests/rag_eval/results/my-run.json
```

Results for the 38 in-scope questions (out-of-scope questions were correctly rejected in every run):

| Retrieval | Index | hit@4 | MRR | Page-context hit@4 |
| --- | --- | --- | --- | --- |
| Original (embedding only) | 3 Malaysian CPGs | 0.842 | 0.789 | 0.000 |
| Hybrid + context-aware | 3 Malaysian CPGs | 0.921 | 0.838 | 0.667 |
| Original (embedding only) | 9 guidelines | 0.895 | 0.842 | 0.000 |
| Hybrid + context-aware | 9 guidelines | **1.000** | **0.904** | 1.000 |

Caveats: the set is small and was written by the same team that tuned the fusion weights on it, so treat
the numbers as a sanity check rather than an unbiased benchmark; it measures retrieval only, not answer quality.
