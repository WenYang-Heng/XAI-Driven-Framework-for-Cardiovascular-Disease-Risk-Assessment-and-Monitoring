import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import framingham_score
from app.services.framingham_dataset import Rule, binarize


client = TestClient(app)

# A small hand-made card so the tests do not depend on the trained values.
TEST_CARD = {
    "name": "test-card",
    "description": "Card used in tests",
    "dataset": "Framingham Heart Study",
    "outcome": "10-year CHD",
    "intercept": -6.0,
    "multiplier": 2.0,
    "items": [
        {"field": "male", "threshold": 1, "label": "Male", "points": 2},
        {"field": "age", "threshold": 55, "label": "Age 55 or older", "points": 3},
        {"field": "sysBP", "threshold": 140, "label": "Systolic BP 140 mmHg or higher", "points": 1},
    ],
    "metrics": {"train_auc": 0.7, "test_auc": 0.7},
}


@pytest.fixture(autouse=True)
def use_test_card(monkeypatch):
    monkeypatch.setattr(framingham_score, "load_score_card", lambda: TEST_CARD)


def test_binarize_creates_one_yes_no_column_per_rule():
    X = pd.DataFrame({"age": [40, 60], "sysBP": [150, 120]})
    rules = [Rule("age", 55, "Age 55 or older"), Rule("sysBP", 140, "Systolic BP 140+")]

    binary = binarize(X, rules)

    assert list(binary.columns) == ["age>=55", "sysBP>=140"]
    assert binary.to_dict("list") == {"age>=55": [0, 1], "sysBP>=140": [1, 0]}


def test_predict_adds_points_for_rules_the_patient_meets():
    response = client.post("/framingham/predict", json={"male": 1, "age": 60, "sysBP": 130})

    assert response.status_code == 200
    body = response.json()
    assert body["total_points"] == 5  # male (2) + age 55+ (3); BP below 140
    assert [line["applies"] for line in body["breakdown"]] == [True, True, False]
    # risk = 1 / (1 + exp(-(-6 + 5) / 2))
    assert body["risk"] == pytest.approx(0.3775, abs=1e-4)
    assert body["risk_level"] == "high"
    # Without the male line: 3 points -> 1 / (1 + exp(-(-6 + 3) / 2)); lines that don't apply have no what-if.
    assert body["breakdown"][0]["risk_if_not_applied"] == pytest.approx(0.1824, abs=1e-4)
    assert body["breakdown"][2]["risk_if_not_applied"] is None


def test_predict_low_risk_patient():
    body = client.post("/framingham/predict", json={"male": 0, "age": 40, "sysBP": 110}).json()

    assert body["total_points"] == 0
    assert body["risk"] == pytest.approx(0.0474, abs=1e-4)
    assert body["risk_level"] == "low"


def test_predict_rejects_missing_inputs_the_card_needs():
    response = client.post("/framingham/predict", json={"male": 1})

    assert response.status_code == 422
    assert response.json()["detail"] == "Missing inputs required by the score card: age, sysBP"


def test_score_card_lists_risk_for_every_possible_total():
    response = client.get("/framingham/score-card")

    assert response.status_code == 200
    body = response.json()
    assert len(body["items"]) == 3
    assert [row["total_points"] for row in body["score_to_risk"]] == [0, 1, 2, 3, 4, 5, 6]
    risks = [row["risk"] for row in body["score_to_risk"]]
    assert risks == sorted(risks)


def test_saved_score_card_is_valid(monkeypatch):
    monkeypatch.undo()  # read the real card produced by the training script
    framingham_score.load_score_card.cache_clear()

    card = framingham_score.get_score_card()

    assert card.items
    assert all(-5 <= item.points <= 5 for item in card.items)


def test_bands_follow_the_risk_cut_offs():
    bands = client.get("/framingham/score-card").json()["bands"]

    # Test card: 1 point -> 7.6%, 2 -> 11.9%, 3 -> 18.2%, 4 -> 26.9%.
    assert bands == [
        {"level": "low", "min_points": 0, "max_points": 1},
        {"level": "moderate", "min_points": 2, "max_points": 3},
        {"level": "high", "min_points": 4, "max_points": None},
    ]


def test_saved_card_is_the_8_rule_cvd_patient_card(monkeypatch):
    monkeypatch.undo()
    framingham_score.load_score_card.cache_clear()
    card = framingham_score.get_score_card()

    rules = {(item.field, item.threshold): item.points for item in card.items}
    assert rules == {
        ("male", 1): 3,
        ("age", 50): 4,
        ("cigsPerDay", 10): 2,
        ("prevalentHyp", 1): 3,
        ("totChol", 200): 2,
        ("diaBP", 100): 3,
        ("BMI", 25): 2,
        ("glucose", 126): 5,
    }
    assert "cardiovascular disease" in card.outcome
    assert [(b.level, b.min_points, b.max_points) for b in card.bands] == [
        ("low", 0, 10), ("moderate", 11, 13), ("high", 14, None)
    ]


def test_saved_card_bands_agree_with_predictions(monkeypatch):
    monkeypatch.undo()
    framingham_score.load_score_card.cache_clear()
    card = framingham_score.load_score_card()
    bands = framingham_score.score_bands(card)

    for total in framingham_score.score_range(card):
        risk = framingham_score.points_to_risk(total, card)
        band = next(b for b in bands if b.min_points <= total and (b.max_points is None or total <= b.max_points))
        assert band.level == framingham_score.risk_level(risk)


def test_saved_card_score_groups_cover_every_total_and_rise(monkeypatch):
    monkeypatch.undo()
    framingham_score.load_score_card.cache_clear()
    card = framingham_score.get_score_card()
    groups = card.score_groups
    totals = list(framingham_score.score_range(framingham_score.load_score_card()))

    assert groups[0].min_points == totals[0] and groups[-1].max_points is None
    for previous, current in zip(groups, groups[1:]):
        assert current.min_points == previous.max_points + 1
    for split in ("training", "test"):
        rates = [getattr(group, split).rate for group in groups]
        assert rates == sorted(rates)
        assert all(getattr(group, split).patients >= 80 for group in groups)
    for group in groups:
        band = next(b for b in card.bands if b.min_points <= group.min_points and (b.max_points is None or group.min_points <= b.max_points))
        assert group.band == band.level


def test_predict_with_saved_card_scores_a_full_patient(monkeypatch):
    monkeypatch.undo()
    framingham_score.load_score_card.cache_clear()
    patient = {"male": 1, "age": 55, "cigsPerDay": 15, "prevalentHyp": 0, "totChol": 210, "diaBP": 85, "BMI": 27, "glucose": 90}

    body = client.post("/framingham/predict", json=patient).json()

    assert body["total_points"] == 3 + 4 + 2 + 2 + 2  # male, age 50+, smoking, cholesterol, BMI
    assert body["risk_level"] == "moderate"
    framingham_score.load_score_card.cache_clear()


def test_simulate_scores_each_named_input_set_with_the_card():
    response = client.post("/framingham/simulate", json={"scenarios": [
        {"name": "baseline", "inputs": {"male": 1, "age": 60, "sysBP": 150}},
        {"name": "scenario", "inputs": {"male": 1, "age": 60, "sysBP": 130}},
    ]})

    assert response.status_code == 200
    results = response.json()["results"]
    assert [r["name"] for r in results] == ["baseline", "scenario"]
    assert [r["total_points"] for r in results] == [6, 5]
    single = client.post("/framingham/predict", json={"male": 1, "age": 60, "sysBP": 130}).json()
    assert {k: results[1][k] for k in single} == single  # same answer as /predict


def test_simulate_names_the_set_with_missing_inputs():
    response = client.post("/framingham/simulate", json={"scenarios": [
        {"name": "baseline", "inputs": {"male": 1, "age": 60, "sysBP": 150}},
        {"name": "best", "inputs": {"male": 1}},
    ]})

    assert response.status_code == 422
    assert response.json()["detail"].startswith("best: Missing inputs")


def test_simulate_rejects_duplicate_names_and_too_many_sets():
    one = {"name": "a", "inputs": {"male": 1, "age": 60, "sysBP": 150}}
    assert client.post("/framingham/simulate", json={"scenarios": [one, one]}).status_code == 422
    many = [{**one, "name": f"s{i}"} for i in range(21)]
    assert client.post("/framingham/simulate", json={"scenarios": many}).status_code == 422
