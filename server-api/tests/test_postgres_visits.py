"""Opt in with CARDIOXAI_TEST_DATABASE_URL pointing to a disposable, migrated database."""
import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier
from uuid import uuid4

import psycopg2
import pytest

from app.models import PredictionResponse
from app.services import clinical, database, ml_client, storage


@pytest.mark.skipif(not os.getenv("CARDIOXAI_TEST_DATABASE_URL"), reason="requires disposable Postgres")
def test_visit_commit_retry_and_history_in_postgres(monkeypatch):
    dsn = os.environ["CARDIOXAI_TEST_DATABASE_URL"]
    monkeypatch.setenv("DATABASE_URL", dsn)
    # The suite's default fixture forces storage into memory. This opt-in test
    # needs both the clinician and storage services on the same disposable DB.
    monkeypatch.setattr(storage, "database_enabled", database.database_enabled)
    clinician = str(uuid4())
    # The disposable database supplies the Supabase auth.users foreign key.
    with closing(psycopg2.connect(dsn)) as conn, conn, conn.cursor() as cursor:
        cursor.execute("insert into auth.users (id) values (%s)", (clinician,))
    patient = asyncio.run(clinical.create_patient({
        "clinician_id": clinician, "date_of_birth": "1974-02-04", "sex": 1, "current_smoker": 0,
        "bp_meds": 0, "prevalent_stroke": 0, "prevalent_chd": 0, "prevalent_hyp": 0, "diabetes": 0,
    }))
    case = patient["patient_case_id"]
    payload = {"submission_id": str(uuid4()), "clinician_id": clinician, "history": {"diabetes": 1},
               "measurement": {"sys_bp": 125, "dia_bp": 80, "bmi": 24, "glucose": 91,
                               "tot_chol": 182, "hdl": 46, "heart_rate": 66}, "visit_label": "first visit"}
    barrier = None

    async def predict(_):
        if barrier:
            barrier.wait(timeout=10)
        return PredictionResponse(model_name="logistic_regression", risk_score=0.1, predicted_class=0,
                                  risk_level="moderate", explanation=[], xai={"shap": {"base_value": 0.1, "final_value": 0.1, "contributions": []},
                                        "lime": {"contributions": []}, "summary": []},
                                  model_version="framingham-cvd10-logistic_regression")

    async def scores(_):
        return []

    monkeypatch.setattr(ml_client, "predict", predict)
    monkeypatch.setattr(ml_client, "predict_scores", scores)
    insert = storage._insert

    async def interrupted(table, data):
        if table == "prediction_results":
            raise RuntimeError("interrupted result insert")
        return await insert(table, data)

    monkeypatch.setattr(storage, "_insert", interrupted)
    with pytest.raises(RuntimeError, match="interrupted result"):
        asyncio.run(clinical.run_assessment(case, payload))
    assert clinical.get_patient(case)["diabetes"] == 0
    assert clinical.list_measurements(case) == []
    assert clinical.list_assessments(clinician) == []
    assert not storage._query_database("select 1 from public.prediction_requests where patient_case_id=%(id)s", {"id": case})

    monkeypatch.setattr(storage, "_insert", insert)
    barrier = Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as workers:
        jobs = [workers.submit(asyncio.run, clinical.run_assessment(case, payload)) for _ in range(2)]
        first, retry = [job.result() for job in jobs]
    assert first == retry
    assert clinical.get_patient(case)["diabetes"] == 1
    assert len(clinical.list_measurements(case)) == len(clinical.list_assessments(clinician)) == 1
    assert clinical.get_assessment(first["result_id"], clinician)["outcome"] == "cvd_10y"
    asyncio.run(clinical.review_assessment(first["result_id"], {
        "clinician_id": clinician, "clinical_action": "lifestyle", "sign_off": True,
        "follow_up_on": "2020-01-01",
    }))

    # Add newer unlinked assessments to place this visit beyond the old 500-row cap.
    with closing(psycopg2.connect(dsn)) as conn, conn, conn.cursor() as cursor:
        cursor.execute("""
            with inserted as (
                insert into public.prediction_requests (user_id, age, sex, input_features, model_name)
                select %s, 50, 1, '{}'::jsonb, 'logistic_regression' from generate_series(1, 501)
                returning request_id
            )
            insert into public.prediction_results (user_id, request_id, model_name, model_version,
                risk_score, predicted_class, risk_level, outcome)
            select %s, request_id, 'logistic_regression', 'framingham-cvd10-logistic_regression',
                0.05, 0, 'low', 'cvd_10y' from inserted
            """, (clinician, clinician))
    matches = clinical.list_assessments(clinician, status="signed_off", query="first visit", limit=20)
    assert [r["result_id"] for r in matches] == [first["result_id"]]
    assert len(clinical.list_assessments(clinician, limit=10, offset=500)) == 2
    overview = clinical.overview(clinician)
    assert overview["counts"]["awaiting_sign_off"] == 501
    assert [r["result_id"] for r in overview["follow_ups"]] == [first["result_id"]]
