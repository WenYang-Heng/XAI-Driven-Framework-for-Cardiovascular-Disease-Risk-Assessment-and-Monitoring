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

Model inputs are the 14 Framingham features defined in `app/features.py`.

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
- `GET /api/admin/models`: models with the admin-selected default
- `PUT /api/admin/models/default`: `{"model_name": "logistic_regression"}`

## Clinician Workflow Endpoints

Send the Supabase session access token in the `Authorization: Bearer <access_token>` header. The API verifies the account with Supabase Auth and checks the administrator-assigned `app_metadata.role`. Clinical routes require `DOMAIN_EXPERT`. Any `clinician_id` in the request must match the signed-in account. A clinician can access cases they created or were assigned.

Set `SUPABASE_URL` and a project API key in the API environment. For authentication alone, `SUPABASE_PUBLISHABLE_KEY` is sufficient. Use `DATABASE_URL` for persistent clinical visits and apply all migrations before startup.

Patient-linked assessment submissions accept a UUID `submission_id`. Reuse it when retrying the same visit payload. The API returns the original result for a committed visit. History accepts `limit` (1–500) and `offset` after filtering.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/clinician/overview?clinician_id=` | Home page: counts, needs review, rising risk (band up or +5 points since last visit), follow-ups due within 14 days, risk mix, recent |
| `GET` | `/api/clinician/assessments?clinician_id=&status=&risk_level=&patient_case_id=&unlinked=&q=` | Assessment history with filters |
| `POST` | `/api/clinician/assessments` | Quick assessment without a patient (`{"features": {...all 14...}}`) |
| `POST` | `/api/clinician/assessments/{result_id}/link` | Attach a quick assessment to a patient (once) |
| `GET` | `/api/clinician/assessments/{result_id}/agreement?clinician_id=` | Every model's risk for a saved assessment |
| `POST` | `/api/clinician/assessments/{result_id}/explain` | SHAP + LIME for the saved inputs with another model (`{"model_name": "xgboost"}`); saves nothing |
| `GET` | `/api/clinician/worklist?clinician_id=` | Unreviewed assessments (highest risk first), drafts, recently signed off |
| `GET` | `/api/clinician/patients?clinician_id=&q=` | My patients with their latest risk |
| `POST` | `/api/clinician/patients` | Create a patient profile (demographics + history, with a source tag) |
| `GET` | `/api/clinician/patients/{id}?clinician_id=` | Profile, measurements and assessment timeline |
| `PATCH` | `/api/clinician/patients/{id}` | Update profile/history (provenance updated per field) |
| `POST` | `/api/clinician/patients/{id}/measurements?clinician_id=` | Record vitals/labs (BMI derived from height and weight) |
| `GET` | `/api/clinician/patients/{id}/prefill?clinician_id=` | All 14 model inputs with source, age in days, staleness and missing fields |
| `POST` | `/api/clinician/patients/{id}/assessments` | Save today's readings and confirmed history, run the default model, return prediction + model agreement |
| `GET` | `/api/clinician/assessments/{result_id}?clinician_id=` | Assessment with inputs, XAI, patient and reviews |
| `PUT` | `/api/clinician/assessments/{result_id}/review` | Save a draft verdict or sign off (`sign_off: true` requires `clinical_action`; signed-off reviews are locked). Optional `follow_up_on` date |

Staleness rules: vitals older than 90 days and labs older than 365 days are flagged.

## Tests

```bash
cd server-api
python -m pytest tests
```

The default suite uses in-memory storage and mocked predictions. To exercise real transaction rollback, concurrent retries and history pagination, set `CARDIOXAI_TEST_DATABASE_URL` to a disposable Postgres database with the migrations applied and the `auth.users` table available. The integration test creates synthetic accounts and assessments in that database.

The ML output is a decision-support risk estimate and should not be presented as a final medical diagnosis.
