# CardioXAI Frontend

React + Vite frontend for the cardiovascular disease risk assessment and monitoring interface.

## Run

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

## ML API

The domain expert dashboard reads model metrics from `server-ml` at:

```text
http://localhost:8001
```

To use a different ML API URL, create a `.env` file:

```text
VITE_ML_API_URL=http://localhost:8001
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
| `/assessments/:assessmentId` | Result with the estimated 10-year CVD risk, SHAP vs LIME comparison across models, what-if, review |
| `/model` | Model performance, model comparison, data preparation |

Admins use `/admin` and general users `/me`. Signed-out users see `/login` and return to the page they asked for after signing in.
