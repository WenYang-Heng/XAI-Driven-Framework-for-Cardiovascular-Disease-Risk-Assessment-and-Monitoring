"""Commit 4 (ACTION_PLAN_V2_ENABLED): every writer's text checked the same way, slot-local refs, paraphrases.

Design: docs/action-plan-generator-architecture.md §4.4, §5 (step 2) and the Commit 4 row of §6. A fake OpenAI
client writes the slots; no network, no database. Each failing slot gets at most the existing one rewrite.
"""

import json

import pytest

from app.models import ActionPlanItemPayload, ActionPlanPayload
from app.services import action_plan_ai_service as ai, storage
from app.services.action_plan_allocation import QUIT_SUPPORT
from app.services.action_plan_duplicates import SYNONYMS_VERSION, same_action
from scripts.eval_action_plans import MODERATE_INPUT, MODERATE_SHAP
from tests.conftest import PREFS, USER, generate, make_assessment, template_goal
from tests.test_action_plan_ai_slots import run_generate, slot_ai  # noqa: F401  (fixture)
from tests.test_api_action_plans import ai_item


@pytest.fixture(autouse=True)
def v2(monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "true")


def card(title, step="", target="", pillar="exercise"):
    return {"title": title, "next_step": step, "target": target, "pillar": pillar}


# ---------- paraphrase detection (§4.4), labelled pairs ----------

SAME = [
    (card("Take a walk after dinner"), card("Stroll after the evening meal")),
    (card("Walk after dinner", "Take three 10-minute walks after dinner this week.", "10-minute walk after dinner"),
     card("Walk after meals to support your weight", "Take three short walks after meals this week.", "10-minute walk after dinner")),
    (card("Cut salt in your meals", "Choose three meals this week to make lower in salt.", "1 lower-salt meal", "diet"),
     card("Less salt at lunch", "Ask for less salt in three meals.", "1 meal with less salt", "diet")),
    (card("Track your blood pressure at home", "Take 2 readings and write them down.", "2 home BP readings", "habits"),
     card("Measure your BP twice a week", "Measure your blood pressure on Monday.", "2 BP readings", "habits")),
]
DIFFERENT = [
    (card("Track your blood pressure at home", "Take 2 readings", "2 home BP readings", "habits"),
     card("Ask for less kuah", "Ask for less kuah at lunch", "1 lower-salt meal", "habits")),
    (card("Walk after dinner"), card("Walk before breakfast")),
    (card("Swap teh tarik for teh kurang manis", pillar="diet"), card("Swap white rice for brown rice", pillar="diet")),
    (card("Set a reminder", "Set a phone reminder", pillar="habits"), card("Set a reminder for your walk", "Use Remind me", pillar="habits")),
    (card("Walk after dinner"), card("Stretch during TV time")),
    (card("See your doctor soon about your blood pressure", "Book a blood pressure check with a doctor within one week.", pillar="habits"),
     card("Track your blood pressure at home", "Book a BP check within one week and log home readings.", "2 home BP readings", "habits")),
    (card("Take a walk after dinner"), card("Take a walk after dinner", pillar="habits")),  # different pillars
    (card("", ""), card("", "")),  # empty signatures are never equal
]


@pytest.mark.parametrize(("first", "second"), SAME)
def test_paraphrased_actions_are_the_same(first, second):
    assert same_action(first, second) and same_action(second, first)


@pytest.mark.parametrize(("first", "second"), DIFFERENT)
def test_similar_but_distinct_actions_are_not(first, second):
    assert not same_action(first, second) and not same_action(second, first)


def test_synonym_list_is_versioned():
    assert SYNONYMS_VERSION


# ---------- the V2 slots prompt ----------


def test_v2_slots_prompt_is_versioned_and_states_the_rules(slot_ai, patient):
    plan = run_generate()
    assert plan["generation"]["prompt_version"].startswith(ai.SLOTS_PROMPT_VERSION_V2 + "+")
    system = slot_ai.requests[0]["input"][0]["content"]
    for rule in ("required_examples", "own guideline_excerpts", "Every slot must be a different action", "hard limits"):
        assert rule in system


def test_v2_slot_lists_its_checklist_lines_and_they_survive_the_ai_text(slot_ai, patient):
    patient(make_assessment("moderate", MODERATE_SHAP), MODERATE_INPUT)
    plan = run_generate({"readiness": "start_small"})
    bp_slot = next(slot for slot in slot_ai.sent_slots() if "Blood" in slot["factor"])
    assert bp_slot["required_examples"] == [QUIT_SUPPORT]
    bp_card = next(item for item in plan["items"] if item["factor_key"] == "blood_pressure" and item["pillar"] == "habits")
    assert bp_card["source"] == "ai" and bp_card["specific_examples"][0] == QUIT_SUPPORT and bp_card["also_covers"] == ["smoking"]


# ---------- bad slot text: one rewrite, then the template ----------


def first_writable(slot_ai_fake):
    return slot_ai_fake.sent_slots()[0]["slot_id"]


@pytest.mark.parametrize(("problem", "code"), [
    ("foreign_ref", "foreign_reference"),
    ("too_long", "too_long"),
    ("changed_amount", "ungrounded_number"),
])
def test_v2_bad_slot_text_gets_one_rewrite(slot_ai, patient, problem, code):
    def mutate(entries):
        entry = dict(entries[0])
        if problem == "foreign_ref":
            entry["source_refs"] = ["G99"]
        elif problem == "too_long":
            entry["title"] = "A very long title that keeps on going well past the ten word card limit"
        else:
            entry["next_step"] = "Do it for 25 minutes on Monday."
        return [entry, *entries[1:]]

    slot_ai.mutate = mutate
    plan = run_generate()
    replaced = plan["quality"]["replaced"]
    assert len(replaced) == 1 and replaced[0]["with"] == "rewritten" and any(code in issue for issue in replaced[0]["issues"])
    assert plan["quality"]["issue_counts"][code] == 1
    assert plan["generation_metadata"]["ai_usage"]["calls"] == 2  # the plan call and one rewrite, nothing more


def test_v2_a_rewrite_that_still_fails_falls_back_to_the_template(slot_ai, patient):
    slot_ai.unsafe, slot_ai.unsafe_rewrites = {"slot_1"}, True
    plan = run_generate()
    assert plan["quality"]["replaced"][0]["with"] == "template"
    assert plan["generation_metadata"]["ai_usage"]["calls"] == 2


def test_v2_a_slot_that_repeats_another_card_is_rewritten(slot_ai, patient):
    """Two writable slots in one pillar: the second gets the first one's action in other words."""
    def mutate(entries):
        pillar_of = {slot["slot_id"]: slot["pillar"] for slot in slot_ai.sent_slots()}
        first, second = next((a, b) for i, a in enumerate(entries) for b in entries[i + 1:]
                             if pillar_of[a["slot_id"]] == pillar_of[b["slot_id"]])
        first.update(title="Take a walk after dinner", next_step="Walk after dinner on Monday.")
        second.update(title="Stroll after the evening meal", next_step="Stroll after the evening meal on Monday.")
        return entries

    slot_ai.mutate = mutate
    plan = run_generate()
    duplicates = [entry for entry in plan["quality"]["replaced"] if any("duplicate_action" in issue for issue in entry["issues"])]
    assert len(duplicates) == 1 and duplicates[0]["title"] == "Stroll after the evening meal"
    assert plan["generation_metadata"]["ai_usage"]["calls"] == 2


def test_v2_distinct_slots_are_not_flagged_as_duplicates(slot_ai, patient):
    plan = run_generate()
    assert "duplicate_action" not in plan["quality"]["issue_counts"]


@pytest.mark.parametrize("problem", ["unknown", "duplicate"])
def test_v2_malformed_slot_ids_keep_the_template(slot_ai, patient, problem):
    def mutate(entries):
        if problem == "unknown":
            return [{**entries[0], "slot_id": "slot_10"}, *entries[1:]]
        return [entries[0], {**entries[0], "title": "Second copy"}, *entries[1:]]

    slot_ai.mutate = mutate
    plan = run_generate()
    first = first_writable(slot_ai)
    kept = [item for item in plan["items"] if item["source"] == "template"]
    assert kept and all("Second copy" != item["title"] for item in plan["items"])
    assert plan["generation_metadata"]["ai_usage"]["calls"] == 1, first  # no rewrite for a slot with no answer


# ---------- the legacy writer gets the same checks ----------


def test_v2_legacy_item_over_the_word_limit_is_replaced(client, patient, monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "legacy")
    monkeypatch.setattr(ai, "openai_available", lambda: True)
    items = [ai_item("smoking", "habits", "A very long title that keeps going far beyond the ten word card limit"),
             ai_item("weight", "diet", "Smaller portions"), ai_item("weight", "exercise", "Walk")]
    monkeypatch.setattr(ai, "generate_ai_action_plan",
                        lambda a, i, p, c=None: (ActionPlanPayload(title="t", summary="s", disclaimer="d", items=items), {"145", "92"}))

    def no_rewrite(*args, **kwargs):
        raise RuntimeError("AI down")

    monkeypatch.setattr(ai, "generate_ai_alternative_item", no_rewrite)
    plan = generate(client)
    assert plan["quality"]["issue_counts"].get("too_long") == 1
    assert all(len(item["title"].split()) <= 10 for item in plan["items"])


def test_flag_off_legacy_item_over_the_word_limit_is_kept(client, patient, monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "false")
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "legacy")
    monkeypatch.setattr(ai, "openai_available", lambda: True)
    long_title = "A very long title that keeps going far beyond the ten word card limit"
    items = [ai_item("smoking", "habits", long_title), ai_item("weight", "diet", "Smaller portions"), ai_item("weight", "exercise", "Walk")]
    monkeypatch.setattr(ai, "generate_ai_action_plan",
                        lambda a, i, p, c=None: (ActionPlanPayload(title="t", summary="s", disclaimer="d", items=items), {"145", "92"}))
    assert any(item["title"] == long_title for item in generate(client)["items"])


# ---------- swaps: never the same action again; a failed swap changes nothing ----------


def _stored(plan_id, item_id):
    return dict(next(item for item in storage._action_items if item["action_item_id"] == item_id))


def test_contacting_mquit_is_one_action_and_delaying_a_cigarette_another():
    from app.services.action_plan_duplicates import same_action
    card = {"pillar": "habits", "title": "Get help to quit smoking", "next_step": "Contact mQuit online, or ask at a klinik kesihatan this week."}
    assert same_action(card, {"pillar": "habits", "title": "Reach a quit service", "next_step": "Visit JomQuit.com.my for smoking support."}, with_goal=False)
    assert not same_action(card, {"pillar": "habits", "title": "Delay cigarettes to quit smoking", "next_step": "Delay the first cigarette."}, with_goal=False)


def test_v2_legacy_swap_that_restates_the_card_is_refused_and_nothing_changes(client, patient, monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "legacy")
    plan = generate(client)
    target = next(item for item in plan["items"] if item["factor_key"] == "smoking")
    before = _stored(plan["action_plan_id"], target["action_item_id"])
    calls = []

    def restated(assessment, assessment_input, current, others, preferences, feedback=None, constraints=None):
        calls.append(feedback)
        return ActionPlanItemPayload(**ai_item("smoking", "habits", "Get some help to quit smoking",
                                               next_step="Contact mQuit online or ask at a klinik kesihatan.",
                                               **template_goal("smoking", "habits"))), set()

    monkeypatch.setattr(ai, "openai_available", lambda: True)
    monkeypatch.setattr(ai, "generate_ai_alternative_item", restated)
    response = client.post(f"/api/action-plans/{plan['action_plan_id']}/items/{target['action_item_id']}/swap", json={"user_id": USER})
    assert response.status_code == 503
    assert len(calls) == 2 and any("same_as_original" in line for line in calls[1])  # one retry, told why
    assert _stored(plan["action_plan_id"], target["action_item_id"]) == before


def test_v2_slots_swap_with_a_foreign_ref_is_refused_and_nothing_changes(slot_ai, patient, client):
    plan = run_generate()
    target = next(item for item in plan["items"] if item["source"] == "ai")
    before = _stored(plan["action_plan_id"], target["action_item_id"])
    calls_before = len(slot_ai.requests)
    original_text = slot_ai.text

    def foreign(slot, rewrite):
        return {**original_text(slot, rewrite), "source_refs": ["G99"]}

    slot_ai.text = foreign
    response = client.post(f"/api/action-plans/{plan['action_plan_id']}/items/{target['action_item_id']}/swap", json={"user_id": USER})
    assert response.status_code == 503
    assert len(slot_ai.requests) - calls_before == 2
    retry = json.loads(slot_ai.requests[-1]["input"][1]["content"])
    assert any("foreign_reference" in line for line in retry["fix_these_problems"])
    assert _stored(plan["action_plan_id"], target["action_item_id"]) == before


def test_v2_slots_swap_with_new_wording_is_accepted(slot_ai, patient, client):
    plan = run_generate({"main_barriers": ["busy"]})
    target = next(item for item in plan["items"] if item["source"] == "ai")
    response = client.post(f"/api/action-plans/{plan['action_plan_id']}/items/{target['action_item_id']}/swap", json={"user_id": USER})
    assert response.status_code == 200, response.text
