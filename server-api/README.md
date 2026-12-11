# CVD Risk Assessment API

FastAPI frontend-facing backend for the cardiovascular disease risk assessment system.

The service is responsible for:

- proxying model and prediction requests to `server-ml`
- validating single and batch prediction inputs
- storing prediction, upload, batch-row, and activity history
- exposing history and admin summary endpoints for the frontend

When `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` are configured, records are inserted through the Supabase REST API. Without those variables, the service uses in-memory storage for local development.

## Requirements

- Python 3.10+
- `server-ml` running on `http://localhost:8001` by default

## Setup

```powershell
cd server-api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `SERVER_ML_BASE_URL`, `SUPABASE_URL`, and `SUPABASE_SERVICE_ROLE_KEY` in `.env` when needed.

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
- `GET /api/admin/summary`
- `POST /api/reminders/process-due?dry_run=true`
- `POST /api/chatbot/message`, `POST /api/chatbot/stream` (server-sent events)

## Reminder Email Notifications

Reminder emails use due reminders from Supabase and send through Resend.

Configure these values in `.env`:

```powershell
RESEND_API_KEY=your_resend_api_key
REMINDER_EMAIL_FROM=CardioXAI <onboarding@resend.dev>
REMINDER_PROCESSOR_TOKEN=your_internal_processor_token
```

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
supabase functions deploy process-reminders
```

Set Edge Function secrets:

```powershell
supabase secrets set RESEND_API_KEY=your_resend_api_key
supabase secrets set REMINDER_EMAIL_FROM="CardioXAI <onboarding@resend.dev>"
supabase secrets set REMINDER_PROCESSOR_TOKEN=your_internal_processor_token
supabase secrets set SUPABASE_SERVICE_ROLE_KEY=your_supabase_service_role_key
```

Store scheduler secrets in Supabase Vault from the SQL editor:

```sql
select vault.create_secret('https://your-project-ref.supabase.co', 'project_url');
select vault.create_secret('your_supabase_publishable_or_anon_key', 'function_invoke_key');
select vault.create_secret('your_internal_processor_token', 'reminder_processor_token');
```

After migration `011_schedule_reminder_processor.sql` is applied, schedule the processor:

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
