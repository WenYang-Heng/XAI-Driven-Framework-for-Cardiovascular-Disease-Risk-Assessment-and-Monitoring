# CardioXAI Frontend

React + Vite frontend for the cardiovascular disease risk assessment and monitoring interface.

## Run

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Set `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` in `.env.local` using the same project as the API. See [demo signup settings](../README.md#accounts-and-existing-records). Run `npm test` to check registration, sign-in, password recovery and the explanation displays with offline test data.

## ML API

The domain expert dashboard requests model metrics through `server-api`. Configure its address in `.env.local` and set `SERVER_ML_BASE_URL` on the API server.

```text
VITE_API_BASE_URL=http://localhost:8000
```

The UI supports these model choices:

- XGBoost
- Random Forest
- Neural Network Classification
- Logistic Regression

For each selected model, the dashboard displays precision, sensitivity/recall, specificity, F1 score, AUC-ROC score, and the confusion matrix.

## Clinician routes

Each clinician screen has its own URL (React Router):

| URL | Page |
| --- | --- |
| `/home` | Overview: counts, needs review, rising risk, follow-ups due, risk mix |
| `/patients`, `/patients/new`, `/patients/:patientId` | Patient list, new patient, patient profile with "since last visit" and risk trend |
| `/assessments` | Assessment history (`?status=&risk=&q=&unlinked=1`) |
| `/assessments/new` | New assessment: choose a patient (`?patient=:id`) or a quick assessment (`?mode=quick`) |
| `/assessments/:assessmentId` | Estimated 10-year CVD risk, why it differs from a typical person of the same age and sex, how similar estimates turned out, review, and closed technical details with the SHAP vs LIME comparison |
| `/model` | Model performance, model comparison, data preparation |

Admins use `/admin` and general users `/me`. Signed-out users see `/login` and return to the page they asked for after signing in.
