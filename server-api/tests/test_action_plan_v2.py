"""V2 API regressions, using only in-memory storage and synthetic inputs."""
import pytest

from app.services import action_plan_ai_service as ai, storage
from tests.conftest import DEFAULT_INPUT, PREFS, generate


@pytest.fixture(autouse=True)
def enable(monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "true")


@pytest.mark.parametrize("systolic,diastolic", [(210, 90), (120, 120), (211, 121), (None, 120)])
def test_same_encounter(client, patient, monkeypatch, systolic, diastolic, plan_generator):
    patient(assessment_input={**DEFAULT_INPUT, "systolic_bp": systolic, "diastolic_bp": diastolic})
    monkeypatch.setattr(ai, "_require_ai", lambda: pytest.fail("no AI"))
    plan = generate(client, {**PREFS, "main_barriers": ["forgetful"]}, regenerate=False)
    item, = plan["items"]
    assert item["factor_key"] == "bp_urgent" and "same visit" in item["next_step"]
    assert item["goal"]["suggested_days"] == []
    assert not plan["reminders_by_default"] and not plan["reassessment"]
    assert client.get("/api/action-plans/assessment/a-1").json()["action_plan"]["items"] == [item]


def test_unbuildable_initial(client, patient):
    response = client.post("/api/action-plans/generate", json={"assessment_id": "a-1",
        "preferences": {**PREFS, "takes_prescribed_medicine": True, "readiness": "start_small"}})
    assert response.status_code == 409
    assert response.json() == {"detail": "We could not safely build a plan with these instructions. Please contact your care team."}
    assert not storage._action_plans


def test_prefilter_before_limit(monkeypatch):
    from app.services import food_swaps

    def choice(food, tag):
        return dict(instead_of=food, tags=[tag, "halal"], try_food="test", why_tag=tag, **{"try": "ulam"})

    monkeypatch.setattr(food_swaps, "all_swaps", lambda: [
        choice("bacon", "high_sodium"), choice("teh", "high_sugar"), choice("kuah", "high_sodium")])
    choices = food_swaps.select_food_swaps(["blood_pressure", "glucose"], ["halal"], limit=1)
    assert [c["instead_of"] for c in choices] == ["kuah"]


def test_packed_visit_has_concrete_duties(client, patient):
    from scripts.eval_action_plans import HIGH_INPUT, HIGH_SHAP
    from tests.conftest import make_assessment

    patient(make_assessment("high", HIGH_SHAP), HIGH_INPUT)
    plan = generate(client, {**PREFS, "readiness": "start_small"})
    visit, *rest = plan["items"]
    assert len(rest) == 2 and visit["factor_key"] == "high_risk"
    assert set(visit["also_covers"]) == {"smoking", "alcohol"}
    for phrase in ("safe for you", "home BP", "quitting smoking", "alcohol-free"):
        assert phrase in " ".join(visit["specific_examples"])
