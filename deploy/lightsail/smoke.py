"""Run inside the API container. Pass --offline to skip the hosted Auth check in CI."""
from contextlib import closing
import json
import math
import os
import sys
import urllib.request

from app.services.database import database_enabled, get_connection

features = dict(sex=0, age=35, current_smoker=0, cigs_per_day=0, bp_meds=0, prevalent_stroke=0,
                prevalent_hyp=0, diabetes=0, tot_chol=165, sys_bp=110, dia_bp=70, bmi=22, heart_rate=65, glucose=85)
request = urllib.request.Request("http://ml:8001/predict", data=json.dumps({
    **features, "model_name": "logistic_regression",
}).encode(), headers={"Content-Type": "application/json"})
with urllib.request.urlopen(request, timeout=60) as response:
    prediction = json.load(response)
for method in ("shap", "lime"):
    rows = prediction["xai"][method]["contributions"]
    assert len(rows) == len(features) and {row["feature"] for row in rows} == set(features)
    assert all(math.isfinite(row["value"]) for row in rows)
shap = prediction["xai"]["shap"]
assert abs(shap["base_value"] + sum(row["value"] for row in shap["contributions"]) - prediction["risk_score"]) < 0.00007
context_request = urllib.request.Request("http://ml:8001/predict/context", data=request.data,
                                         headers={"Content-Type": "application/json"})
with urllib.request.urlopen(context_request, timeout=60) as response:
    context = json.load(response)
effects = sum(row["value"] for row in context["peers"]["effects"])
assert abs(context["peers"]["typical_risk"] + effects - prediction["risk_score"]) < 0.00007
assert context["model_range"]["low"] <= prediction["risk_score"] <= context["model_range"]["high"]
for model in ("logistic_regression", "random_forest", "xgboost", "neural_network"):
    with urllib.request.urlopen(f"http://127.0.0.1:8000/api/models/{model}/global-shap", timeout=20) as response:
        assert len(json.load(response)["feature_importance"]) == len(features)
print("Verified a synthetic prediction, SHAP, LIME, the same-age comparison and four global charts.")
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
