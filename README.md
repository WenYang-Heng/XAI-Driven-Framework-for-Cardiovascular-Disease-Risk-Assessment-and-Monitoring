# CardioXAI

CardioXAI is a final-year project on explainable cardiovascular risk assessment and monitoring. Its clinician workspace estimates a patient's risk of a first cardiovascular event within ten years, shows which inputs influenced the estimate, and records the clinician's review and follow-up.

[Deploy the demo on AWS Lightsail in Malaysia](deploy/lightsail/README.md) · [Run GitHub Actions and release a tested commit](deploy/lightsail/README.md#github-actions-and-releases)

## Follow one assessment

1. **Sign in and choose a patient.** Sign in at `/login` with a domain-expert account. From `/home`, open **Patients** and select a record, or create a patient with their date of birth and medical history.
2. **Start a visit.** Select **New assessment** on the patient record. The API fills in the latest available vitals and lab results and shows their sources. Vitals older than 90 days and labs older than 365 days are flagged. Confirm the history, enter any missing readings, and run the assessment. For a one-off assessment, use the quick option under `/assessments/new` and enter the values by hand. The form asks only for what the model in use needs. You can link the result to a patient record later.
3. **Read the result.** The application API sends the inputs to the ML service. The Tehran model is the default. The result page shows the estimated probability, risk band and the SHAP factors behind it. A technical comparison, closed by default, shows SHAP next to LIME. The API saves the input snapshot and result so the clinician can reopen the visit.
4. **Record the decision.** Save a draft review, or select the clinical action and sign off. A review can include a follow-up date. The patient record shows the assessment timeline, and the home page surfaces pending reviews, rising risk, and follow-ups. If an assessment was recorded incorrectly, mark it as entered in error with a reason. It stays in the record for audit.

## How the workspaces connect

| Workspace | Entry | What happens here |
| --- | --- | --- |
| Clinician | `/home` | Manage patient cases, run assessments and review individual explanations. |
| General user | `/me` | Complete a self-assessment using the FasterRisk score card from the ML service, explore risk factors, try scenarios, and view action plans and reminders. The clinician's patient case and the general user's login are separate. |
| Admin | `/admin` | See how much the system is used, check the clinicians' models (performance, fairness, data drift), search the activity log, make a report and review clinician access requests. When data is missing the page says so; it never shows sample values. |

## Trace a request in the code

| Layer | Where to start | Responsibility |
| --- | --- | --- |
| React frontend | [Role routing](frontend/src/App.jsx) · [Clinician API calls](frontend/src/pages/domain-expert/api.ts) | Restores the Supabase Auth session, opens the role's workspace, and submits a visit to the application API. |
| Application API | [Clinician routes](server-api/app/routers/clinician.py) · [Assessment workflow](server-api/app/services/clinical.py) | Assembles the model's inputs, calls the ML service, and saves results and clinical reviews. |
| ML service | [Dataset](server-ml/app/services/dataset.py) · [Prediction and explanations](server-ml/app/services/risk_model.py) | The default clinical model was trained on the Tehran Lipid and Glucose Study. Logistic regression, random forest, XGBoost and a neural network, trained on the Framingham teaching data, are kept for older assessments and as a fallback; admins find their results under **Earlier models**. FasterRisk powers the separate general-user score card. |
| Postgres | [Schema migrations](supabase/migrations) | Stores patient cases, measurements, prediction requests and results, review decisions, and activity logs. The clinician workflow uses a direct database connection for persistence. |

The Tehran model's target is coronary heart disease, stroke or cardiovascular death within ten years. [Details, results and data credit](server-ml/README.md#tehran-model-the-clinician-default). The Framingham models count a first heart attack, coronary death, or stroke within ten years of the exam. The project rebuilt this outcome from event dates and retained 3,730 complete records. The experiment explains how this differs from the original CHD label. [Dataset experiment](docs/Teaching_Dataset_Experiment.md)

## Accounts and existing records

For the FYP demo, [Supabase configuration](supabase/config.toml) disables signup email confirmation locally. On a hosted project, go to **Authentication → Sign In / Providers → User Signups**, turn off **Confirm email** and save. The app opens the workspace when Supabase returns a session. Password recovery still uses email. Use synthetic records and demo accounts because [this setting skips proof of email ownership](https://supabase.com/docs/guides/auth/testing-auth-flows).

Apply the [Domain Expert application migration](supabase/migrations/20261221155333_domain_expert_applications.sql) before deploying the registration form. Keep the `cardioxai_access` schema private. A project owner sets up the first trusted administrator with `app_metadata.role = ADMIN` through [Supabase Auth administration](https://supabase.com/docs/reference/javascript/auth-admin-updateuserbyid). Public registration offers two choices.

- **Patient** opens the patient dashboard immediately.
- **Domain Expert** creates an application during signup. The user keeps patient access while waiting. The patient dashboard shows the request and a **Check status** button.

As an admin, open **Clinician requests** at `/admin?tab=applications`. The menu shows how many are waiting. Verify the applicant's identity and qualifications independently because the demo accepts unverified email addresses. Select **Approve** or **Decline**, then confirm. The **Decided** list shows the final decision. Approval updates the Auth role to `DOMAIN_EXPERT`, synchronizes the profile and records the decision in the same transaction. Declining keeps patient access. The applicant can refresh the page or sign in again to open the correct workspace.

The signup field `requested_role` records intent only. The API verifies the session and the current administrator-controlled role with Supabase on each protected request. The browser uses the signed-in user's session and the publishable key. Keep server credentials out of the frontend.

Apply the [Tehran model migration](supabase/migrations/20261228020000_tehran_model.sql) before releasing this version, and [the one that makes it the default](supabase/migrations/20261228020100_tehran_model_default.sql) after the release is live. Apply [the results of the Keras weights](supabase/migrations/20270102090000_tehran_model_keras.sql) together with the release that contains them.

Apply the [clinical visit migration](supabase/migrations/20261211070037_clinical_visit_receipts.sql) before starting the updated services. It adds retry receipts and records the prediction outcome. Older Framingham results share a version identifier across two outcomes, so they display as historical predictions with an unverified outcome. The CVD trend uses confirmed CVD predictions.

## Run locally

Use Python 3.12 for the two backend environments. Follow the [ML setup](server-ml/README.md), [API setup](server-api/README.md), and [frontend setup](frontend/README.md) to install dependencies. For a persistent development environment, use a Supabase project with the [numbered migrations](supabase/migrations) applied in order. Set `DATABASE_URL` in `server-api/.env`. Set `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` in `frontend/.env.local` for sign-in. The example files list the API URL settings. [Frontend example](frontend/.env.example) · [API example](server-api/.env.example)

Start each process in its own terminal. Run the Python commands in the corresponding service's virtual environment.

| Working directory | Command | Open |
| --- | --- | --- |
| `server-ml/` | `python -m uvicorn app.main:app --reload --port 8001` | [ML health](http://localhost:8001/health) |
| `server-api/` | `python -m uvicorn app.main:app --reload --port 8000` | [API health](http://localhost:8000/api/health) |
| `frontend/` | `npm run dev` | [Sign in](http://localhost:5173/login) |

To check a change, run `python -m pytest tests` from each Python service and `npm test`, `npm run lint` and `npm run build` from `frontend/`. The API tests use in-memory storage and mocked predictions by default. A signed-in visit against your development database exercises the connection between all three processes.
