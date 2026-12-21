"""Action plan API, end to end in memory mode (no database, no real OpenAI calls)."""

import pytest

from app.models import ActionPlanItemPayload, ActionPlanPayload
from app.services import action_plan_ai_service, storage
from app.services.action_plan_pillars import PILLARS
from tests.conftest import PREFS, USER, generate, template_goal

# Every test runs for both plan generators (legacy and slots); see the plan_generator fixture.
pytestmark = pytest.mark.usefixtures("plan_generator")


def ai_item(factor_key: str, pillar: str, title: str, **extra) -> dict:
    """A well-formed AI item. Its goal is the rule template's for the default patient and its text has no numbers,
    so it passes the number check (ACTION_PLAN_V2_ENABLED) unless a test passes figures of its own."""
    base = dict(
        title=title, priority="high", factor=factor_key, difficulty="easy", reason="ok", timeframe="This week",
        specific_examples=["Walk after dinner"], next_step="Start this week", barrier_plan="b", measure="m",
        factor_key=factor_key, pillar=pillar, **template_goal(factor_key, pillar),
    )
    return {**base, **extra}


@pytest.fixture
def stub_ai(monkeypatch):
    """Make the AI 'available' and return a canned plan; returns a setter for the items."""
    monkeypatch.setattr(action_plan_ai_service, "openai_available", lambda: True)
    state = {"items": [], "numbers": {"145", "92", "140", "90"}}

    def fake_plan(assessment, assessment_input, preferences, constraints=None):
        return ActionPlanPayload(title="Plan", summary="s", disclaimer="d", items=state["items"]), state["numbers"]

    monkeypatch.setattr(action_plan_ai_service, "generate_ai_action_plan", fake_plan)
    return state


# ---------- Generation ----------


def test_fallback_plan_is_ordered_by_shap_and_covers_pillars(client, patient):
    plan = generate(client)
    assert plan["generated_by"] == "rule_based"
    assert {item["pillar"] for item in plan["items"]} == set(PILLARS)
    keys = [item["factor_key"] for item in plan["items"]]
    assert keys[0] == "smoking"  # SHAP rank 1
    assert plan["items"][0]["driver"] == {"rank": 1, "label": "Smoking status", "importance_percentage": 40.0}
    assert plan["quality"]["method"] == "vetted_templates" and "progress_enabled" not in plan
    assert all(item["goal"]["target"] for item in plan["items"])
    assert "weeks" not in plan["items"][0] and "plan_weeks" not in plan  # no weekly schedule
    assert all("guideline_sources" in item for item in plan["items"])


def test_start_small_gives_three_items_one_per_pillar(client, patient):
    plan = generate(client, {**PREFS, "readiness": "start_small", "main_barriers": ["cost", "forgetful"]})
    assert sorted(item["pillar"] for item in plan["items"]) == sorted(PILLARS)
    from app.services.action_plan_grounding import v2_enabled
    if v2_enabled():
        assert "cost" in plan["items"][0]["helps_with"]
        assert "free" in plan["items"][0]["barrier_plan"]
    else:
        assert "free BP machines" in plan["items"][0]["barrier_plan"]
    assert "Remind me" in plan["items"][1]["barrier_plan"]


def test_reload_keeps_pillars_drivers_and_sources(client, patient):
    plan = generate(client)
    again = client.get(f"/api/action-plans/assessment/a-1?user_id={USER}").json()["action_plan"]
    assert [(i["factor_key"], i["pillar"]) for i in again["items"]] == [(i["factor_key"], i["pillar"]) for i in plan["items"]]
    assert again["items"][0]["driver"]["rank"] == 1


def test_legacy_preferences_are_converted(client, patient):
    legacy = {"time_per_day": "30+", "main_barrier": "busy", "readiness": "very_ready", "diet": "no_preference"}
    plan = generate(client, legacy)
    assert plan["preferences"]["main_barriers"] == ["busy"] and plan["preferences"]["diets"] == []


def test_empty_barriers_are_rejected(client, patient):
    response = client.post(
        "/api/action-plans/generate",
        json={"assessment_id": "a-1", "user_id": USER, "regenerate": True, "preferences": {**PREFS, "main_barriers": []}},
    )
    assert response.status_code == 422


@pytest.mark.legacy_only
def test_ai_plan_missing_a_pillar_is_topped_up(client, patient, stub_ai):
    stub_ai["items"] = [
        ai_item("smoking", "habits", "Quit smoking"),
        ai_item("weight", "diet", "Smaller rice portions"),
        ai_item("blood_pressure", "diet", "Less kuah"),
    ]
    plan = generate(client)
    assert plan["generated_by"] == "ai_assisted"
    exercise = [item for item in plan["items"] if item["pillar"] == "exercise"]
    assert len(exercise) == 1 and exercise[0]["factor_key"] == "weight"  # template for the weight factor


@pytest.mark.legacy_only
def test_ai_item_with_invalid_pillar_is_corrected(client, patient, stub_ai):
    stub_ai["items"] = [
        ai_item("smoking", "diet", "Quit smoking"),  # smoking is a habits factor
        ai_item("weight", "exercise", "Walk"),
        ai_item("weight", "diet", "Smaller rice portions"),
    ]
    plan = generate(client)
    assert next(item for item in plan["items"] if item["title"] == "Quit smoking")["pillar"] == "habits"


# ---------- Quality review ----------


@pytest.mark.legacy_only
def test_quality_review_strips_rewrites_and_replaces(client, patient, stub_ai, monkeypatch):
    stub_ai["items"] = [
        ai_item("smoking", "habits", "Quit smoking", reason="Smoking adds most (G1)."),
        ai_item("weight", "exercise", "Lose weight", next_step="Ask about statins"),
        ai_item("blood_pressure", "diet", "Lower BP", reason="Because you have hypertension, cut salt."),
        ai_item("weight", "diet", "Eat less", target="Lose 7 kg this month"),
    ]
    calls = []

    def rewrite(assessment, assessment_input, current, others, preferences, feedback=None, constraints=None):
        calls.append((current["factor_key"], current.get("pillar"), feedback))
        if current["title"] == "Lose weight":
            return ActionPlanItemPayload(**ai_item("weight", "exercise", "Walk after meals")), set()
        raise RuntimeError("AI down")

    monkeypatch.setattr(action_plan_ai_service, "generate_ai_alternative_item", rewrite)
    plan = generate(client)
    titles = [item["title"] for item in plan["items"]]
    assert plan["quality"]["auto_fixed"] == 1 and "(G1)" not in plan["items"][0]["reason"]
    assert {entry["with"] for entry in plan["quality"]["replaced"]} == {"rewritten", "template"}
    assert "Walk after meals" in titles and "Cut salt in your meals" in titles
    assert all("statin" not in item["next_step"].lower() for item in plan["items"])
    assert all("you have hypertension" not in item["reason"].lower() for item in plan["items"])
    assert any(feedback and "medication" in feedback[0] for _, _, feedback in calls)


# ---------- Swap / remove ----------


def test_swap_without_ai_is_a_clear_503(client, patient):
    plan = generate(client)
    item_id = plan["items"][0]["action_item_id"]
    response = client.post(f"/api/action-plans/{plan['action_plan_id']}/items/{item_id}/swap", json={"user_id": USER})
    assert response.status_code == 503


@pytest.mark.legacy_only
def test_swap_keeps_id_factor_and_pillar(client, patient, monkeypatch):
    # Flag off: the AI's goal is tidied and kept. With the number check on, the saved goal is kept instead
    # (test_v2_swap_keeps_the_saved_goal in test_action_plan_grounding.py).
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "false")
    plan = generate(client)
    target = next(item for item in plan["items"] if item["pillar"] == "habits")
    seen = {}

    def fake_alternative(assessment, assessment_input, current, others, preferences, feedback=None, constraints=None):
        seen.update(pillar=current["pillar"], factor_key=current["factor_key"])
        return ActionPlanItemPayload(**ai_item(current["factor_key"], current["pillar"], "A new idea", sessions_per_week=3,
                                               suggested_days=["friday", "monday", "monday"])), set()

    monkeypatch.setattr(action_plan_ai_service, "generate_ai_alternative_item", fake_alternative)
    response = client.post(f"/api/action-plans/{plan['action_plan_id']}/items/{target['action_item_id']}/swap", json={"user_id": USER})
    assert response.status_code == 200, response.text
    swapped = next(item for item in response.json()["action_plan"]["items"] if item["action_item_id"] == target["action_item_id"])
    assert swapped["title"] == "A new idea" and swapped["pillar"] == target["pillar"] == seen["pillar"]
    assert swapped["goal"]["suggested_days"] == ["monday", "wednesday", "friday"] and swapped["goal"]["sessions_per_week"] == 3


def test_cannot_remove_the_only_item_in_a_pillar(client, patient):
    plan = generate(client, {**PREFS, "readiness": "start_small"})
    item_id = plan["items"][0]["action_item_id"]
    response = client.delete(f"/api/action-plans/{plan['action_plan_id']}/items/{item_id}?user_id={USER}")
    assert response.status_code == 409


def test_remove_keeps_citations_aligned_and_checks_ownership(client, patient):
    plan = generate(client)
    pillars = [item["pillar"] for item in plan["items"]]
    removable = next(item for item in plan["items"] if pillars.count(item["pillar"]) > 1)
    url = f"/api/action-plans/{plan['action_plan_id']}/items/{removable['action_item_id']}"
    assert client.delete(f"{url}?user_id=someone-else").status_code == 403  # must match the signed-in user
    response = client.delete(f"{url}?user_id={USER}")
    assert response.status_code == 200
    remaining = response.json()["action_plan"]["items"]
    assert len(remaining) == len(plan["items"]) - 1
    before = {item["action_item_id"]: item["guideline_sources"] for item in plan["items"]}
    assert all(item["guideline_sources"] == before[item["action_item_id"]] for item in remaining)


# ---------- Legacy plans ----------


def test_legacy_plan_without_pillars_or_goals_still_renders(client, patient):
    plan = generate(client)
    # Simulate an old plan: positional citations only, no item_meta.
    stored = next(row for row in storage._action_plans if row["action_plan_id"] == plan["action_plan_id"])
    stored["generation_metadata"] = {"item_sources": [[{"source_name": "CPG", "page": 1, "section": "s"}]]}
    loaded = client.get(f"/api/action-plans/assessment/a-1?user_id={USER}").json()["action_plan"]
    assert all(item["pillar"] == "habits" and item["goal"] is None for item in loaded["items"])
    assert loaded["items"][0]["guideline_sources"][0]["page"] == 1


def test_strict_schema_lists_every_property_as_required():
    schema = action_plan_ai_service._item_schema(["smoking"], ["habits"])
    assert set(schema["required"]) == set(schema["properties"])
    assert schema["properties"]["pillar"]["enum"] == ["habits"]


def test_plan_saved_with_weekly_steps_shows_the_step_it_was_on(client, patient):
    plan = generate(client)
    stored = next(row for row in storage._action_plans if row["action_plan_id"] == plan["action_plan_id"])
    item_id = plan["items"][0]["action_item_id"]
    weeks = [{"week": n, "step": "s", "target": "10-minute walk", "sessions_per_week": 2 + n, "suggested_days": []} for n in (1, 2)]
    stored["generation_metadata"]["item_meta"][item_id] = {
        "factor_key": "activity", "pillar": "exercise", "weeks": weeks, "current_week": 2, "sessions_adjust": -1,
    }
    loaded = client.get(f"/api/action-plans/assessment/a-1?user_id={USER}").json()["action_plan"]
    goal = next(item for item in loaded["items"] if item["action_item_id"] == item_id)["goal"]
    assert {key: goal[key] for key in ("target", "sessions_per_week", "suggested_days")} == {
        "target": "10-minute walk", "sessions_per_week": 3, "suggested_days": []}
    assert "status" not in loaded or loaded["status"] != "complete"
