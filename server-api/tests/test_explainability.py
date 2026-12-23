"""Phase 3: cited reasons, barrier tactics ("Helps with") and reminders on by default."""

import itertools

import pytest

from app.models import ActionPlanPayload
from app.services import action_plan_ai_service
from app.services.action_plan_constraints import build_constraints, rules
from app.services.action_plan_factors import RiskFactor
from app.services.action_plan_fallback_service import TEMPLATES, _prevention_item, fallback_item_for
from app.services.action_plan_quality import review_item
from app.services.action_plan_grounding import v2_enabled
from tests.conftest import PREFS, USER, generate, make_assessment
from tests.test_api_action_plans import ai_item

BARRIERS = ["busy", "low_energy", "cost", "forgetful", "motivation"]


def keywords(barrier):
    return rules()["barriers"][barrier]["keywords"]


def addresses(item, barrier):
    text = f"{item['barrier_plan']} {item['next_step']}".lower()
    return barrier in item["helps_with"] and any(keyword in text for keyword in keywords(barrier))


# ---------- Cited reasons ----------


@pytest.mark.parametrize(("key", "pillar"), list(TEMPLATES))
def test_every_template_reason_is_cited(key, pillar):
    item = TEMPLATES[(key, pillar)](RiskFactor(key, key, "detail", "query"), {}, {})
    assert item["reason"] and item["guideline_sources"], f"{key}:{pillar} has no citation"
    assert all(source["page"] for source in item["guideline_sources"])


@pytest.mark.parametrize("key", ["activity_safety", "bp_urgent"])
def test_special_templates_are_cited(key):
    item = fallback_item_for(key, "habits", make_assessment(), {"systolic_bp": 185, "diastolic_bp": 112}, PREFS)
    if v2_enabled() and key == "activity_safety":
        # V2: Table 3-E is about BP follow-up timing, not activity safety, so that card shows no citation.
        assert item["guideline_sources"] == []
    else:
        assert item["guideline_sources"]


@pytest.mark.parametrize("pillar", ["exercise", "diet", "habits"])
def test_prevention_templates_are_cited(pillar):
    assert _prevention_item(pillar, {})["guideline_sources"]


def test_reason_goes_through_the_same_checks_as_the_action(client, patient, stub_ai_unsafe_reason):
    plan = generate(client)
    assert any(entry["title"] == "Smoke less" for entry in plan["quality"]["replaced"])
    assert all("statin" not in item["reason"].lower() for item in plan["items"])


@pytest.fixture
def stub_ai_unsafe_reason(monkeypatch):
    monkeypatch.setattr(action_plan_ai_service, "openai_available", lambda: True)
    items = [
        ai_item("smoking", "habits", "Smoke less", reason="Smoking raises your risk; statins can help too."),
        ai_item("weight", "diet", "Smaller portions"),
        ai_item("weight", "exercise", "Walk"),
    ]
    monkeypatch.setattr(action_plan_ai_service, "generate_ai_action_plan",
                        lambda a, i, p, c=None: (ActionPlanPayload(title="t", summary="s", disclaimer="d", items=items), {"145", "92"}))

    def no_rewrite(*args, **kwargs):
        raise RuntimeError("AI down")

    monkeypatch.setattr(action_plan_ai_service, "generate_ai_alternative_item", no_rewrite)


# ---------- Barrier tactics ----------


@pytest.mark.parametrize("barriers", [list(combo) for size in (1, 2, 5) for combo in itertools.combinations(BARRIERS, size)][:16])
def test_every_picked_barrier_is_addressed_with_its_tactic(client, patient, barriers):
    plan = generate(client, {**PREFS, "main_barriers": barriers})
    for barrier in barriers:
        assert any(addresses(item, barrier) for item in plan["items"]), barrier
    assert all(set(item["helps_with"]) <= set(barriers) for item in plan["items"])


def test_tactics_are_passed_to_the_ai_and_limit_the_schema():
    constraints = build_constraints(make_assessment(), {}, [], {**PREFS, "main_barriers": ["cost", "forgetful"]})
    assert [tactic.barrier for tactic in constraints.barriers] == ["cost", "forgetful"]
    schema = action_plan_ai_service._item_schema(["smoking"], ["habits"], ["cost", "forgetful"])
    assert schema["properties"]["helps_with"]["items"]["enum"] == ["cost", "forgetful"]
    assert "helps_with" in schema["required"]


def test_quality_flags_a_claimed_barrier_without_its_tactic():
    constraints = build_constraints(make_assessment(), {}, [], {**PREFS, "main_barriers": ["cost"]})
    item = {"title": "t", "pillar": "habits", "reason": "r", "next_step": "Do it", "target": "", "barrier_plan": "Just try harder.", "helps_with": ["cost"]}
    assert {issue.code for issue in review_item(item, set(), constraints)} == {"barrier_tactic"}
    item["barrier_plan"] = "Use the free BP machine at a pharmacy."
    assert review_item(item, set(), constraints) == []


def test_ai_tag_without_tactic_is_fixed_not_rewritten(client, patient, monkeypatch):
    monkeypatch.setattr(action_plan_ai_service, "openai_available", lambda: True)
    items = [
        ai_item("smoking", "habits", "Quit smoking", next_step="Pick a quit date", barrier_plan="Stay strong.", helps_with=["busy"]),
        ai_item("weight", "diet", "Smaller portions", next_step="Use a smaller plate", barrier_plan="Cook at home with your family.", helps_with=["busy"]),
        ai_item("weight", "exercise", "Walk", barrier_plan="Walk after lunch, as part of your routine.", helps_with=["busy"]),
    ]
    monkeypatch.setattr(action_plan_ai_service, "generate_ai_action_plan",
                        lambda a, i, p, c=None: (ActionPlanPayload(title="t", summary="s", disclaimer="d", items=items), {"145", "92"}))
    plan = generate(client, {**PREFS, "main_barriers": ["busy"]})
    assert plan["quality"]["replaced"] == []
    by_title = {item["title"]: item for item in plan["items"]}
    assert by_title["Walk"]["helps_with"] == ["busy"]
    assert "busy" not in by_title["Quit smoking"]["helps_with"]


def test_helps_with_survives_a_reload(client, patient):
    plan = generate(client, {**PREFS, "main_barriers": ["motivation"]})
    loaded = client.get(f"/api/action-plans/assessment/a-1?user_id={USER}").json()["action_plan"]
    assert [item["helps_with"] for item in loaded["items"]] == [item["helps_with"] for item in plan["items"]]


# ---------- Forgetful -> reminders on by default ----------


@pytest.mark.parametrize(("barriers", "expected"), [(["forgetful"], True), (["busy", "forgetful"], True), (["busy"], False)])
def test_reminders_on_by_default_only_for_forgetful(client, patient, barriers, expected):
    assert generate(client, {**PREFS, "main_barriers": barriers})["reminders_by_default"] is expected
