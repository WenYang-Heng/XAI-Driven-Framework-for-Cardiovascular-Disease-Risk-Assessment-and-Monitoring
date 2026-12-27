import json

import pytest
from fastapi.testclient import TestClient

from app.features import FRAMINGHAM_INPUTS
from app.main import app
from app.services import storage


@pytest.mark.parametrize("source", ["file", "database"])
def test_global_shap_requires_a_complete_chart_for_the_current_outcome(tmp_path, monkeypatch, source):
    monkeypatch.setattr(storage, "LOCAL_SHAP_DIR", tmp_path)
    saved = []
    if source == "database":
        monkeypatch.setattr(storage, "database_enabled", lambda: True)
        monkeypatch.setattr(storage, "_query_database", lambda *args: saved)
    client = TestClient(app)
    url = "/api/models/logistic_regression/global-shap"
    assert client.get(url).status_code == 404

    model = "logistic_regression"
    version = f"framingham-cvd10-{model}"
    file = tmp_path / f"{version}.json"

    def store(record):
        if source == "file":
            file.write_text(json.dumps(record))
        else:
            saved[:] = [record]

    row = {
        "global_explanation_id": f"local-{version}",
        "model_id": model,
        "ml_models": {"model_name": model, "model_version": version},
        "generation_status": "completed",
        "samples_explained": 300,
        "feature_importance": [
            {"feature": feature, "mean_abs_shap": 0.01, "rank": rank}
            for rank, feature in enumerate(FRAMINGHAM_INPUTS, 1)
        ],
    }
    store(row)
    chart = client.get(url)
    assert chart.status_code == 200
    assert [entry["feature"] for entry in chart.json()["feature_importance"]] == FRAMINGHAM_INPUTS

    features = row["feature_importance"]
    for invalid in [
        {"generation_status": "failed"},
        {"samples_explained": 0},
        {"ml_models": {"model_name": model, "model_version": f"framingham-chd10-{model}"}},
        {"feature_importance": features[:-1]},
        {"feature_importance": [features[1], *features[1:]]},
        {"feature_importance": [{**features[0], "rank": 2}, *features[1:]]},
        {"feature_importance": [{**features[0], "mean_abs_shap": "NaN"}, *features[1:]]},
        {"feature_importance": [{**features[0], "mean_abs_shap": -0.01}, *features[1:]]},
    ]:
        store({**row, **invalid})
        assert client.get(url).status_code == 404


def test_zero_contributions_are_stored_as_neutral_and_excluded_from_leading_factors():
    rows = storage._normalise_contributions([{"feature": "age", "value": -0.02}], {})
    assert len(rows) == len(FRAMINGHAM_INPUTS)
    assert all(item["direction"] == "neutral" for item in rows if item["feature"] != "age")
    assert [item["feature"] for item in storage._top_features(rows)] == ["age"]
