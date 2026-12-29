"""Run inside the API container. Pass --offline to skip the hosted Auth check in CI."""
from contextlib import closing
import json
import math
import os
import sys
import urllib.request

from app.services.database import database_enabled, get_connection

FRAMINGHAM = dict(sex=0, age=35, current_smoker=0, cigs_per_day=0, bp_meds=0, prevalent_stroke=0,
                  prevalent_hyp=0, diabetes=0, tot_chol=165, sys_bp=110, dia_bp=70, bmi=22, heart_rate=65, glucose=85)
PATIENT = {**FRAMINGHAM, "prevalent_chd": 0, "hdl": 55}
# The inputs each explanation must cover.
TEHRAN_INPUTS = {"sex", "age", "current_smoker", "bp_meds", "diabetes", "tot_chol", "hdl", "sys_bp", "glucose", "earlier_disease"}
MODELS = {"tehran_network": TEHRAN_INPUTS,
          **dict.fromkeys(("logistic_regression", "random_forest", "xgboost", "neural_network"), set(FRAMINGHAM))}


def ask(path, model):
    request = urllib.request.Request("http://ml:8001" + path, data=json.dumps({**PATIENT, "model_name": model}).encode(),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


for model in ("tehran_network", "logistic_regression"):
    prediction = ask("/predict", model)
    for method in ("shap", "lime"):
        rows = prediction["xai"][method]["contributions"]
        assert len(rows) == len(MODELS[model]) and {row["feature"] for row in rows} == MODELS[model]
        assert all(math.isfinite(row["value"]) for row in rows)
    shap = prediction["xai"]["shap"]
    assert abs(shap["base_value"] + sum(row["value"] for row in shap["contributions"]) - prediction["risk_score"]) < 0.00007
    context = ask("/predict/context", model)
    effects = sum(row["value"] for row in context["peers"]["effects"])
    assert abs(context["peers"]["typical_risk"] + effects - prediction["risk_score"]) < 0.00007
    if model == "logistic_regression":
        assert context["model_range"]["low"] <= prediction["risk_score"] <= context["model_range"]["high"]
# With a hosted database, apply the Tehran migration before this release: it adds that model's chart.
for model, inputs in MODELS.items():
    with urllib.request.urlopen(f"http://127.0.0.1:8000/api/models/{model}/global-shap", timeout=20) as response:
        assert len(json.load(response)["feature_importance"]) == len(inputs)
print("Verified two synthetic predictions with SHAP, LIME and the same-age comparison, and five global charts.")
if not database_enabled():
    print("Demo storage is in memory. An API restart clears application records.")
else:
    with closing(get_connection()) as connection, connection.cursor() as cursor:
        if os.getenv("CARDIOXAI_CLINICIAN_DIRECTORY") == "limited":
            cursor.execute("select id, created_at from cardioxai_backend.clinician_directory limit 0")
        if os.path.isfile("/etc/ssl/cardioxai-ca.crt"):
            if not connection.info.ssl_in_use or connection.get_dsn_parameters().get("sslmode") != "verify-full":
                raise RuntimeError("The direct database connection must verify the TLS certificate and hostname.")
        print("PostgreSQL storage is connected.")

if sys.argv[1:] == ["--offline"]:
    sys.exit(0)

settings = urllib.request.Request(
    os.environ["SUPABASE_URL"] + "/auth/v1/settings",
    headers={"apikey": os.environ["SUPABASE_PUBLISHABLE_KEY"]},
)
with urllib.request.urlopen(settings, timeout=15) as response:
    auth = json.load(response)
if auth.get("disable_signup") or not auth.get("external", {}).get("email"):
    print("Email signup is currently disabled in Supabase.")
elif not auth.get("mailer_autoconfirm"):
    print("Signup still requires email confirmation. Check Confirm email in Supabase Sign In / Providers.")
else:
    print("Supabase allows new email signups without confirmation.")
