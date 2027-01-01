"""The ready-made cards are the default: a new plan needs no AI and shows only vetted text. AI writes only when a patient swaps one
(owner's decision, January 2027, after the examiners' comment on AI cost and the rule that advice comes from a guideline)."""

import pytest

from app.services import action_plan_ai_service as ai, action_plan_grounding, ai_usage_limit
from tests.conftest import PREFS, USER
from tests.test_action_plan_ai_slots import SlotAI, no_search


@pytest.fixture
def rules_mode(monkeypatch):
    """The defaults of the code, with an AI that could answer, so a call would be seen."""
    monkeypatch.delenv("ACTION_PLAN_GENERATOR", raising=False)
    monkeypatch.delenv("ACTION_PLAN_V2_ENABLED", raising=False)
    fake = SlotAI()
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(ai, "_client", lambda **options: fake)
    monkeypatch.setattr(ai, "_search_guidelines", no_search)
    ai_usage_limit._uses.clear()
    yield fake
    ai_usage_limit._uses.clear()


def make(client, **prefs):
    response = client.post("/api/action-plans/generate", json={"assessment_id": "a-1", "user_id": USER, "regenerate": True, "preferences": {**PREFS, **prefs}})
    assert response.status_code == 200, response.text
    return response.json()["action_plan"]


@pytest.mark.parametrize("value,expected", [(None, "rules"), ("", "rules"), ("typo", "rules"), ("rules", "rules"), ("slots", "slots"), ("legacy", "legacy")])
def test_the_default_generator(value, expected, monkeypatch):
    monkeypatch.delenv("ACTION_PLAN_GENERATOR", raising=False) if value is None else monkeypatch.setenv("ACTION_PLAN_GENERATOR", value)
    assert ai.plan_generator() == expected


@pytest.mark.parametrize("value,expected", [(None, True), ("", True), ("true", True), ("false", False)])
def test_the_checks_are_on_unless_switched_off(value, expected, monkeypatch):
    monkeypatch.delenv("ACTION_PLAN_V2_ENABLED", raising=False) if value is None else monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", value)
    assert action_plan_grounding.v2_enabled() is expected


def test_a_new_plan_makes_no_ai_request(client, patient, rules_mode):
    plan = make(client)
    meta = plan["generation_metadata"]
    assert rules_mode.requests == [] and meta["ai_usage"]["calls"] == 0 and len(ai_usage_limit._uses) == 0
    assert plan["generated_by"] == "rule_based" and meta["generator"] == "rules" and meta["fallback_used"] is False and not plan.get("ai_model")
    assert plan["items"] and all(item["source"] == "template" for item in plan["items"])


def test_the_same_answers_give_the_same_plan_without_ai(client, patient, rules_mode):
    first, again = make(client), make(client)
    assert rules_mode.requests == [] and again["action_plan_id"] != first["action_plan_id"]
    assert [(i["title"], i["reason"], i["next_step"]) for i in again["items"]] == [(i["title"], i["reason"], i["next_step"]) for i in first["items"]]


def test_changed_answers_are_planned_again_without_ai(client, patient, rules_mode):
    make(client)
    plan = make(client, readiness="start_small", diets=["vegetarian"])
    assert rules_mode.requests == [] and plan["generation_metadata"]["reuse"]["reason"] == "inputs_changed"


def test_a_plan_written_by_ai_is_not_kept_when_the_ready_made_cards_are_on(client, patient, rules_mode, monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "slots")
    written = make(client)
    assert any(item["source"] == "ai" for item in written["items"])
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "rules")
    sent = len(rules_mode.requests)
    plan = make(client)
    assert len(rules_mode.requests) == sent and all(item["source"] == "template" for item in plan["items"])
    assert plan["generation_metadata"]["reuse"]["reason"] == "generator_changed"


def test_a_swap_still_uses_the_ai_and_keeps_the_goal(client, patient, rules_mode):
    plan = make(client)
    card = next(item for item in plan["items"] if not item["template_id"] and item["pillar"] == "diet")
    response = client.post(f"/api/action-plans/{plan['action_plan_id']}/items/{card['action_item_id']}/swap", json={"user_id": USER})
    assert response.status_code == 200, response.text
    swapped = next(item for item in response.json()["action_plan"]["items"] if item["action_item_id"] == card["action_item_id"])
    assert len(rules_mode.requests) == 1 and swapped["source"] == "ai" and swapped["title"] != card["title"] and swapped["goal"] == card["goal"]
    assert len(ai_usage_limit._uses) == 1
