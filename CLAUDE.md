# CLAUDE.md

## Project overview

**CardioXAI** is a CVD risk-assessment and monitoring prototype with explainable ML. It has three deployable layers:

-   `frontend/`: React/Vite UI for general users/patients, domain experts, and administrators.
-   `server-api/`: frontend-facing FastAPI service. Validates requests, coordinates inference, manages patient cases/history, and persists application data.
-   `server-ml/`: ML FastAPI service. Runs the saved Tehran model, trains/caches four Framingham classifiers, and returns predictions, metrics, and XAI explanations.
-   `supabase/`: PostgreSQL schema migrations and seed data; Supabase Auth is used by the frontend.

This is a **decision-support/educational prototype, not a diagnostic system**. Use wording such as "estimated risk" and "model prediction". Never present output as a confirmed diagnosis or replacement for a clinician.

## Architecture

``` text
Browser
  ├── React + Vite (frontend :5173)
  │     └── Supabase JS client → Supabase Auth
  │
  └── HTTP → server-api (FastAPI :8000)
                  ├── server-ml (FastAPI :8001)
                  │      └── Tehran model + Framingham classifiers + XAI
                  └── storage service
                         ├── Supabase REST
                         ├── PostgreSQL (direct connection)
                         └── in-memory fallback
```

Keep the boundaries intact:

-   Frontend application requests go to `server-api`; the application API calls `server-ml` for inference/model operations.
-   `server-api` owns user/profile, patient-case, assessment, batch workflow, feedback, and history operations.
-   `server-ml` owns dataset loading, model training/evaluation, prediction, and explanation generation.
-   Do not put model training in `server-api`, persistence logic in `server-ml`, or direct database queries in React components.
-   `frontend/src/lib/supabase.ts` is the browser Supabase client. Never expose a Supabase secret/service-role key in Vite variables.

## Repository structure

``` text
/
├── CLAUDE.md
├── README.md
├── frontend/
│   ├── package.json
│   └── src/
│       ├── App.jsx                 # Session restore and role-based workspace routing
│       ├── main.jsx                # React entry point
│       ├── index.css
│       ├── components/ui/          # Shared Badge, Button, Card
│       ├── components/workspace/   # Menu, headings, tables for the clinician and admin workspaces
│       ├── lib/supabase.ts         # Browser Supabase client
│       └── pages/
│           ├── auth/               # Authentication UI
│           ├── patient/            # General-user/patient workspace
│           ├── domain-expert/      # Assessment, results, XAI, history
│           └── admin/              # AI/model monitoring UI
├── server-api/
│   ├── README.md
│   ├── requirements.txt
│   └── app/
│       ├── main.py                 # FastAPI app/router registration
│       ├── models.py               # Pydantic application schemas
│       ├── routers/                # Frontend-facing endpoints
│       └── services/
│           ├── ml_client.py        # HTTP client for server-ml
│           ├── storage.py          # Persistence/application data operations
│           └── database.py         # Direct PostgreSQL helpers
├── server-ml/
│   ├── README.md
│   ├── requirements.txt
│   ├── tests/
│   └── app/
│       ├── main.py                 # ML FastAPI app/router registration
│       ├── schemas.py              # ML request/response schemas
│       ├── routers/                # Prediction, batch, dataset, health
│       ├── services/
│       │   ├── dataset.py          # Framingham data loading and cleaning
│       │   ├── risk_model.py       # Models, metrics, inference, XAI
│       │   └── batch_prediction.py # Per-row batch inference
│       └── utils/file_parser.py    # CSV/XLS/XLSX parsing
└── supabase/
    ├── migrations/                 # Database schema migrations
    └── seed/                       # ML model seed records
```

## Frontend guide

-   `src/App.jsx` restores the Supabase session, requests the profile from `GET /api/profile/{user_id}`, maps the role, and renders a workspace.
-   Role mapping: `ADMIN` → admin; `DOMAIN_EXPERT` → domain expert; other roles (including `PATIENT`) → patient/general-user.
-   `src/pages/auth/`: authentication screens. Login/registration requires `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY`; without them the auth page shows a "Supabase is not configured" error.
-   `src/pages/patient/PatientDashboard.tsx`: patient dashboard, risk explorer (with best achievable), action plan ("How to reach your targets" is built but hidden by `SHOW_TARGET_GUIDANCE` in `action-plan/ActionPlanPage.tsx`), reminders, appointments, and the care navigator chat. What-if questions are answered in the chat (`chatbot/what-if/`, `docs/chatbot-what-if.md`), scored by server-api `simulator.py`.
-   `src/pages/domain-expert/DomainExpertDashboard.tsx`: domain-expert workflow coordinator.
    -   `components/NewAssessment.tsx`: single and batch inputs.
    -   `components/Results.tsx`: prediction and batch results.
    -   `components/result/`: the result page, with the SHAP chart in `EffectChart.tsx`.
    -   `components/ExplanationComparison.tsx`: SHAP next to LIME for the model that made the assessment.
    -   `components/History.tsx`: assessment history.
    -   `components/Layout.tsx`: the clinician menu, on the shared frame in `src/components/workspace/`.
    -   `worklist.ts`: which assessments Home lists, why, and the action for each (`docs/workspace-layout.md`).
    -   `types.ts`: frontend API/domain types.
    -   `constants.ts`: API URL, model profiles, form defaults, labels, tabs.
    -   `utils.ts`: payload conversion and XAI/result helpers.
-   `src/pages/admin/AdminAIMonitoringPanel.tsx`: the admin menu and pages; each page is in `components/`. `overviewChecks.ts` has the rules behind the Overview.
-   `src/components/ui/`: reuse shared components before creating duplicates.
-   `src/lib/supabase.ts`: Supabase browser client.

**Mock-data warning:** the patient dashboard currently contains hard-coded/sample UI values (the admin panel shows only real data). Check the implementation before treating any displayed dashboard values as live database or model measurements.

Frontend stack: React 19, TypeScript/TSX, Vite, Tailwind CSS v4, `lucide-react`, Recharts, and `@supabase/supabase-js`. The app entry files are JSX. The domain-expert API base URL is defined in `src/pages/domain-expert/constants.ts`; reuse it rather than introducing another base URL.

## Application API (`server-api`)

`app/main.py` registers routers and loads `.env` via `python-dotenv`. `app/models.py` defines Pydantic request/response contracts.

| Router           | Responsibility                               |
| ---------------- | -------------------------------------------- |
| `health.py`      | Health check                                 |
| `models.py`      | Model list and metrics proxy                 |
| `predictions.py` | Single prediction, feedback, result deletion |
| `batch.py`       | Batch upload, preview, confirmation          |
| `history.py`     | Prediction and upload history                |
| `profile.py`     | Profile read/upsert/update                   |
| `patients.py`    | Patient-case list/create/search              |
| `admin.py`       | Admin summary                                |

### Single prediction flow

1.  Frontend sends `POST /api/predictions`.
2.  `routers/predictions.py` separates application metadata (`user_id`, patient reference, assessment date, visit label) from the model features.
3.  `services/ml_client.py` sends the feature payload to `server-ml`.
4.  `services/storage.py` persists the request/result and related identifiers.
5.  The API returns the prediction and request/result/patient-case identifiers.

### Batch flow

Keep the staged workflow intact:

1.  `POST /api/batch/uploads` stores file content and upload metadata.
2.  `POST /api/batch/uploads/{upload_id}/preview` validates rows and resolves patient-reference mapping.
3.  `POST /api/batch/uploads/{upload_id}/confirm` runs inference through `server-ml`, stores row outcomes, and updates upload history/status.

### Persistence modes

`app/services/storage.py` selects persistence as follows:

-   Direct PostgreSQL when `DATABASE_URL` or individual DB connection variables are configured.
-   Supabase REST when `SUPABASE_URL` and a server-side secret/service-role key are configured.
-   In-memory fallback when neither persistent option is configured (data is lost on restart).

## ML API (`server-ml`)

-   `app/main.py`: FastAPI application and route registration. Legacy `/api/v1` aliases are also registered; preserve them unless intentionally changing API versioning.
-   `app/schemas.py`: Pydantic ML request/response schemas.
-   `services/dataset.py`: loads `resources/framingham_cvd.csv`, cleans it and creates the dataset summary.
-   `services/tehran_model.py`: the default clinician model. Reads the saved `resources/tehran_network.json` and never trains in the service; `scripts/save_tehran_model.py` makes the file.
-   `services/risk_model.py`: model construction, cached training, evaluation metrics, prediction, risk-level assignment, and SHAP/LIME explanation construction.
-   `services/batch_prediction.py`: processes rows independently and returns row-level success/failure.
-   `utils/file_parser.py`: parses uploaded CSV, XLS, and XLSX files.
-   `routers/`: thin HTTP handlers; keep model/data logic in services.

Supported `model_name` keys: `tehran_network` (default on the clinician side), `logistic_regression`, `random_forest`, `xgboost`, `neural_network`, plus `fasterrisk`. Use these keys in API calls, not UI display labels. The admin-selected default is in `ml_models.is_default`. The patient side uses the separate score card under `/framingham`.

### Shared 16-feature input contract

Keep names and categorical encodings consistent across frontend forms, batch templates, `server-api`, `server-ml`, and stored input features. The API and saved records use mg/dL; people read and type only mmol/L. `server-api/app/features.py` is the source of truth for limits and for which inputs each model needs (`required_inputs`).

An assessment asks for, sends and saves only the inputs its model needs: 12 for Tehran, 15 for the Framingham models (all but `hdl`). `dia_bp` and `prevalent_chd` are always needed, because the safety rules read them. A missing input is refused, never guessed. The clinician form gets its list from the API (`prefill` or `GET /api/clinician/assessment-inputs`); do not hard-code it.

| Field              | Meaning / accepted values                  | Used by            |
| ------------------ | ------------------------------------------ | ------------------ |
| `sex`              | 0 female, 1 male                           | both               |
| `age`              | Age, 18–100 (Tehran: no percentage under 30) | both               |
| `current_smoker`   | 0/1                                        | both               |
| `cigs_per_day`     | Cigarettes per day                         | Framingham         |
| `bp_meds`          | On blood pressure medicine, 0/1            | both               |
| `prevalent_stroke` | Previous stroke, 0/1                       | both               |
| `prevalent_chd`    | Earlier heart disease, 0/1                 | Tehran, safety rule |
| `prevalent_hyp`    | Diagnosed hypertension, 0/1                | Framingham         |
| `diabetes`         | 0/1                                        | both               |
| `tot_chol`         | Total cholesterol, mg/dL                   | both               |
| `hdl`              | HDL cholesterol, mg/dL, below `tot_chol`   | Tehran             |
| `sys_bp`           | Systolic blood pressure                    | both               |
| `dia_bp`           | Diastolic blood pressure                   | Framingham, warning rule |
| `bmi`              | Body mass index                            | Framingham         |
| `heart_rate`       | Resting heart rate                         | Framingham         |
| `glucose`          | Blood glucose, mg/dL                       | both               |

`prevalent_chd` and `hdl` are missing from assessments saved before 2026-12-28; the four Framingham-only inputs are missing from Tehran assessments saved since the form was shortened (2026-12-29). The Tehran model reads `prevalent_chd` and `prevalent_stroke` as one input, `earlier_disease`.

Prediction response includes `risk_score` (0–1), `predicted_class` (0/1), `risk_level` (`low`/`moderate`/`high`), model version, explanation text, and XAI data. Risk thresholds live in `server-ml/app/services/risk_model.py`; read the implementation before changing/documenting them.

### Patient check-ins

Patients use the clinicians' Tehran model since 2026-12-30: same inputs, percentage and safety rules. `services/patient_risk.py` translates the patient form, `services/tehran_what_if.py` scores what-ifs (only smoking, the top blood pressure number, total cholesterol and fasting glucose can be tried), and `services/patient_model.py` says which model is in use. `PATIENT_RISK_MODEL=fasterrisk_score_card` is a rollback to the 8-rule card, whose code and tests stay for that and for reading older results. Never compare results of the two, never fill in a reading from an old range, and don't give weight, activity or alcohol a number.

## Supabase schema

-   `migrations/001_backend_schema.sql`: profiles, ML models, prediction requests/results, uploads, batch rows, metric snapshots, activity logs.
-   `migrations/002_core_platform_upgrade.sql`: patient cases, model/request relationships, XAI records, domain-expert feedback, fairness/drift snapshots, indexes, and update triggers.
-   `seed/seed_ml_models.sql`: seeds the four supported ML model records.

Migrations are the source of truth for database structure. Read the relevant migration before changing storage queries. Add a new migration for schema changes; do not silently edit an already-applied migration.

## Environment variables and secrets

Use the committed example files as the source of truth:

-   `frontend/.env.example`: `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY` (the client also accepts `VITE_SUPABASE_ANON_KEY`).
-   `server-api/.env.example`: `SERVER_ML_BASE_URL`, `SUPABASE_URL`, `SUPABASE_SECRET_KEY` or `SUPABASE_SERVICE_ROLE_KEY`, and `DATABASE_URL` or `DB_USER`/`DB_PASSWORD`/`DB_HOST`/`DB_PORT`/`DB_NAME`.

Never commit `.env` files, credentials, patient-identifiable data, or production exports. Never place Supabase secret/service-role keys in frontend environment variables, logs, tests, or documentation.

## Local development commands

**Python version:** use Python 3.12 for both services. The pinned dependencies (`numpy<2`, `pandas==2.2.3`, `scikit-learn==1.6.0`, `pydantic==2.10.4`) do not have wheels for newer Python releases such as 3.15. On Windows, install it side by side with `py install 3.12` and create venvs with `py -V:3.12 -m venv .venv`.

Run Python commands from the relevant service directory so `from app...` imports resolve.

``` bash
# Frontend
cd frontend
npm install
npm run dev       # http://localhost:5173
npm run lint
npm run build

# Application API (separate terminal)
cd server-api
py -V:3.12 -m venv .venv        # or: python3.12 -m venv .venv
# Activate .venv for your shell, then:
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# ML API (separate terminal)
cd server-ml
py -V:3.12 -m venv .venv        # or: python3.12 -m venv .venv
# Activate .venv for your shell, then:
pip install -r requirements.txt
pip install httpx               # required by FastAPI TestClient; not yet in requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8001
pytest
```

Without activating, call the venv interpreter directly, e.g. `.venv\Scripts\python -m uvicorn app.main:app --reload --port 8001` (Windows) or `.venv/bin/python -m ...` (macOS/Linux).

Useful URLs:

-   Frontend: `http://localhost:5173`
-   Application API docs: `http://localhost:8000/docs`
-   Application API health: `http://localhost:8000/api/health`
-   ML API docs: `http://localhost:8001/docs`
-   ML API health: `http://localhost:8001/health`
-   ML dataset summary: `http://localhost:8001/dataset/summary`

Frontend scripts are `dev`, `build`, `lint`, and `preview`. There is no frontend test script in the current `package.json`.

## Rules for changes

1.  Trace the existing flow before editing: frontend component → API contract → router → service → persistence/ML client.
2.  Keep the three layers separate and follow existing module boundaries.
3.  When changing request/response fields, update Pydantic schemas, frontend TypeScript types, payload helpers, and batch templates together.
4.  Treat the 16-feature contract as shared across all layers.
5.  Use a new Supabase migration for schema changes and update storage logic in the same change.
6.  Do not silently swap sample data for live data or present mock values as real measurements.
7.  Use cautious medical language; do not diagnose, prescribe treatment, or imply clinician replacement.
8.  Protect health/account data. Do not log raw patient inputs or add real identifiable health data to fixtures.
9.  Run the narrowest relevant tests, then lint/build or service tests as appropriate. State clearly when verification is blocked by missing dependencies, credentials, or services.
10. Keep changes focused; avoid broad refactors for small requests.

## Quick file lookup

| Task                             | Start here                                                                                   |
| -------------------------------- | -------------------------------------------------------------------------------------------- |
| Patient/general-user UI          | `frontend/src/pages/patient/PatientDashboard.tsx`                                            |
| Expert assessment workflow       | `frontend/src/pages/domain-expert/DomainExpertDashboard.tsx`, `components/NewAssessment.tsx` |
| Result display                   | `frontend/src/pages/domain-expert/components/Results.tsx`                                    |
| SHAP/LIME display                | `frontend/src/pages/domain-expert/effects.ts`, `components/ExplanationComparison.tsx`        |
| Assessment history               | `frontend/src/pages/domain-expert/components/History.tsx`, `server-api/app/routers/history.py` |
| Admin monitoring UI              | `frontend/src/pages/admin/AdminAIMonitoringPanel.tsx`, `overviewChecks.ts`                   |
| Workspace menu, headings, tables | `frontend/src/components/workspace/`, `docs/workspace-layout.md`                             |
| API validation                   | `server-api/app/models.py`, `server-ml/app/schemas.py`                                       |
| Prediction orchestration/storage | `server-api/app/routers/predictions.py`, `server-api/app/services/storage.py`                |
| Batch processing                 | `server-api/app/routers/batch.py`, `server-ml/app/services/batch_prediction.py`              |
| Model logic                      | `server-ml/app/services/risk_model.py`                                                       |
| Dataset loading                  | `server-ml/app/services/dataset.py`                                                          |
| Database schema                  | `supabase/migrations/`                                                                       |

When uncertain, inspect the relevant source and tests. This document is an architecture map; source code and migrations remain authoritative.

## Session management

Maintain `PLAN.md` (repo root) as the single source of truth for overall project progress.

At the beginning of every development session:

1.  Read `PLAN.md` to understand the project's current status.
2.  Review only the technical documentation and source files needed for the current task.
3.  Identify the next unfinished task before proceeding.

At the end of every development session:

1.  Update the existing `PLAN.md`; never create another plan file.
2.  Mark completed checklist items.
3.  Update the overall progress percentage based on actual implementation progress.
4.  Record important technical decisions or changes.
5.  Update known issues and blockers.
6.  Specify the next actionable tasks.
7.  Keep it concise: no lengthy implementation details, code snippets or conversation history.
8.  Move substantial technical documentation into the appropriate files under `docs/`.

Never mark a feature as completed unless it has actually been implemented and verified. Preserve existing project decisions unless there is a clear technical reason to change them.
