"""Slots generator (C3/C4): the planner decides every item, a fake OpenAI client writes the text.

No database and no network: the OpenAI client and the guideline search are replaced in every test.
"""

import asyncio
import json
from types import SimpleNamespace

import pytest

from app.services import action_plan_ai_service as ai, action_plan_planner as planner, action_plan_service, storage
from app.services.action_plan_grounding import v2_enabled
from tests.conftest import PREFS, USER, make_assessment
from tests.test_action_plan_planner import HIGH_INPUT, HIGH_SHAP, VERY_HIGH_BP_INPUT, doctor_item, setup

STRUCTURAL_FIELDS = {"factor_key", "pillar", "priority", "sessions_per_week", "suggested_days", "helps_with"}


class SlotAI:
    """Fake OpenAI client: writes valid text for every slot it is sent. `mutate` edits the entries of the first
    answer (to test bad answers); `unsafe` slots get medicine wording in the first answer (to test rewrites)."""

    def __init__(self):
        self.ignore_barriers = False
        self.requests: list[dict] = []
        self.mutate = None
        self.unsafe: set[str] = set()
        self.unsafe_rewrites = False
        self.responses = SimpleNamespace(create=self.create)

    def create(self, **request):
        self.requests.append(request)
        user = json.loads(request["input"][1]["content"])
        rewrite = "replace_text" in user
        entries = [self.text(slot, rewrite) for slot in user["slots"]]
        if self.mutate and len(self.requests) == 1:
            entries = self.mutate(entries)
        usage = SimpleNamespace(input_tokens=1000, output_tokens=300, input_tokens_details=SimpleNamespace(cached_tokens=200))
        return SimpleNamespace(output_text=json.dumps({"items": entries}), usage=usage)

    def text(self, slot: dict, rewrite: bool) -> dict:
        # A labelled value (e.g. "bmi 32", "145/92"): a bare number like 31.8 has no unit, so the number check rejects it.
        values = [value for value in slot["patient_values"] if not value.replace(".", "").isdigit()]
        unsafe = (slot["slot_id"] in self.unsafe and not rewrite) or (rewrite and self.unsafe_rewrites)
        return {
            "slot_id": slot["slot_id"],
            "title": f"{'Rewrite' if rewrite else 'AI'} {slot['slot_id']}",
            "factor": slot["factor"],
            "difficulty": "easy",
            "reason": "Take your statin every day." if unsafe else f"Your value {values[0] if values else ''} matters here.",
            "timeframe": "This week",
            "specific_examples": ["Teh kurang manis instead of teh tarik", "Ask for less kuah"],
            "next_step": "Start on Monday after lunch.",
            "barrier_plan": (
                "Watching costs? Home cooking costs little."
                if "cost" in str(slot["barrier"]) and not self.ignore_barriers
                else "Short on time? Do the smallest version after lunch."
            ),
            "measure": "Log it each day",
            "target": slot["goal"]["target"],
            "source_refs": [],
        }

    def sent_slots(self, index: int = 0) -> list[dict]:
        return json.loads(self.requests[index]["input"][1]["content"])["slots"]


def no_search(queries, per_query, source_ids):
    return {label: [] for label in queries}


@pytest.fixture
def slot_ai(monkeypatch):
    fake = SlotAI()
    monkeypatch.setattr(ai, "_client", lambda **options: fake)
    monkeypatch.setattr(ai, "_search_guidelines", no_search)
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "slots")
    return fake


def run_generate(prefs: dict | None = None) -> dict:
    return asyncio.run(action_plan_service.generate_action_plan("a-1", USER, regenerate=True, preferences={**PREFS, **(prefs or {})}))


def context_for(assessment, assessment_input, preferences, constraints) -> dict:
    return {"assessment": assessment, "assessment_input": assessment_input, "preferences": preferences, "constraints": constraints}


# ---------- schema ----------


def test_schema_has_no_structural_fields_and_a_fixed_slot_id_list():
    item_schema = ai._slot_text_schema()
    assert not STRUCTURAL_FIELDS & set(item_schema["properties"])
    assert set(item_schema["required"]) == set(item_schema["properties"])  # strict mode needs every property
    assert item_schema["properties"]["slot_id"] == {"type": "string", "enum": [f"slot_{n}" for n in range(1, 11)]}


def test_prompt_and_schema_are_the_same_for_every_patient(slot_ai):
    for args in (setup(), setup(make_assessment("high", HIGH_SHAP), HIGH_INPUT, prefs={"diets": ["vegetarian"]})):
        items = planner.plan_items(*args, None, no_search)
        ai.generate_ai_item_texts(items, context_for(*args))
    first, second = slot_ai.requests
    assert first["input"][0] == second["input"][0] and first["text"] == second["text"]
    assert first["input"][1] != second["input"][1]  # only the patient's message differs


# ---------- what is sent ----------


def test_only_writable_items_are_sent():
    fake = SlotAI()
    scenarios = [
        setup(make_assessment("high", HIGH_SHAP), HIGH_INPUT, prefs={"takes_prescribed_medicine": True}),
        setup(assessment_input=VERY_HIGH_BP_INPUT),
    ]
    for args in scenarios:
        carried = [doctor_item("Saturday BP check", "habits", "blood_pressure")]
        items = planner.plan_items(*args, carried, no_search)
        fake.requests.clear()
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(ai, "_client", lambda: fake)
            ai.generate_ai_item_texts(items, context_for(*args))
        sent = {slot["slot_id"] for slot in fake.sent_slots()}
        assert sent == {item.slot_id for item in items if item.ai_writable}
        not_sent = {item.factor_key for item in items if item.slot_id not in sent}
        assert any(item.locked for item in items if item.slot_id not in sent)
        assert not_sent & {"medicine_adherence", "activity_safety", "bp_urgent"}


def test_slot_context_carries_the_plan_decisions(slot_ai):
    args = setup(make_assessment("high", HIGH_SHAP), HIGH_INPUT, prefs={"main_barriers": ["cost"]})
    items = planner.plan_items(*args, None, no_search)
    ai.generate_ai_item_texts(items, context_for(*args))
    slots = {slot["slot_id"]: slot for slot in slot_ai.sent_slots()}
    merged = next(item for item in items if item.also_covers)
    slot = slots[merged.slot_id]
    assert slot["also_covers"] and slot["patient_values"] == merged.personal_terms
    assert slot["goal"] == {"target": merged.target_size, "sessions_per_week": merged.sessions_per_week, "suggested_days": merged.suggested_days}
    assert slot["tone_example"] == merged.template["title"]
    cost = next(item for item in items if item.barrier == "cost")
    assert "(BCT " in slots[cost.slot_id]["technique_hint"]
    user = json.loads(slot_ai.requests[0]["input"][1]["content"])
    assert "barriers" not in user["constraints"] and "habits" not in user["constraints"]


def test_no_writable_items_means_no_call_and_no_tokens(monkeypatch):
    def no_client():
        raise AssertionError("must not call the AI")

    monkeypatch.setattr(ai, "_client", no_client)
    carried = [doctor_item("Doctor walk", "exercise"), doctor_item("Doctor meal", "diet"), doctor_item("Doctor habit", "habits")]
    args = setup(make_assessment("low", []), {"systolic_bp": 118, "diastolic_bp": 76, "activity_level": "high"}, prefs={"readiness": "start_small"})
    items = planner.plan_items(*args, carried, no_search)
    assert not any(item.ai_writable for item in items)
    with ai.track_usage() as usage:
        assert ai.generate_ai_item_texts(items, context_for(*args)) == {}
    assert usage.calls == 0 and usage.input_tokens == 0


# ---------- bad answers keep the template ----------


@pytest.mark.parametrize("problem", ["missing", "unknown", "duplicate"])
def test_bad_slot_ids_keep_the_template(slot_ai, patient, problem):
    def mutate(entries):
        first = entries[0]["slot_id"]
        if problem == "missing":
            return entries[1:]
        if problem == "unknown":
            return [{**entries[0], "slot_id": "slot_10"}, *entries[1:]]
        return [entries[0], {**entries[0], "title": "Second copy"}, *entries[1:]]

    slot_ai.mutate = mutate
    plan = run_generate()
    sent = slot_ai.sent_slots()
    first_slot = sent[0]["slot_id"]
    summary = {entry["slot_id"]: entry for entry in plan["generation_metadata"]["slots"]}
    assert first_slot in summary
    titles = {item["title"] for item in plan["items"]}
    assert f"AI {first_slot}" not in titles and "Second copy" not in titles
    assert any(item["source"] == "template" for item in plan["items"])
    assert any(item["source"] == "ai" for item in plan["items"])


def test_parse_drops_entries_with_the_wrong_shape():
    item = planner.PlannedItem(
        slot_id="slot_1", factor_key="smoking", pillar="habits", also_covers=[], priority="high", target_size="t",
        sessions_per_week=3, suggested_days=[], barrier=None, technique_hint=None, excerpts=[], numbers_allowed=set(),
        personal_terms=[], template={}, locked=False, ai_writable=True,
    )
    good = SlotAI().text({"slot_id": "slot_1", "factor": "Smoking", "patient_values": [], "goal": {"target": "t"}, "barrier": None}, False)
    assert ai.parse_slot_texts(json.dumps({"items": [good]}), [item])
    assert ai.parse_slot_texts(json.dumps({"items": [{**good, "reason": ""}]}), [item]) == {}
    assert ai.parse_slot_texts(json.dumps({"items": [{**good, "difficulty": "extreme"}]}), [item]) == {}
    assert ai.parse_slot_texts("not json", [item]) == {}


# ---------- the plan keeps its structure ----------


def test_generated_plan_keeps_the_planned_structure(slot_ai, patient):
    patient(make_assessment("high", HIGH_SHAP), HIGH_INPUT)
    prefs = {"main_barriers": ["busy", "cost"]}
    plan = run_generate(prefs)
    args = setup(make_assessment("high", HIGH_SHAP), HIGH_INPUT, prefs=prefs)
    planned = {item.slot_id: item for item in planner.plan_items(*args, None, no_search)}
    assert plan["generated_by"] == "ai_assisted" and plan["generation"]["generator"] == "slots"
    assert plan["generation"]["prompt_version"].startswith(ai.SLOTS_PROMPT_VERSION_V2 if v2_enabled() else ai.SLOTS_PROMPT_VERSION + "+")
    sent = [slot["slot_id"] for slot in slot_ai.sent_slots()]
    ai_items = [item for item in plan["items"] if item["source"] == "ai"]
    assert len(ai_items) == len(sent)
    for item in ai_items:
        slot = planned[item["title"].split(" ", 1)[1]]
        assert (item["factor_key"], item["pillar"]) == (slot.factor_key, slot.pillar)
        assert item["goal"]["sessions_per_week"] == slot.sessions_per_week
        assert item["goal"]["suggested_days"] == slot.suggested_days
        assert item["also_covers"] == slot.also_covers
        assert set(slot.barriers) <= set(item["helps_with"])
    assert any(item["also_covers"] for item in ai_items)
    assert not plan["quality"]["replaced"]  # quoting the patient's own values (e.g. the estimate's %) is allowed
    # Metadata: structure and counts only.
    metadata = plan["generation_metadata"]
    assert metadata["generator"] == "slots" and metadata["ai_usage"]["calls"] == 1
    assert "AI slot" not in json.dumps(metadata["slots"]) and "AI slot" not in json.dumps(metadata["quality"])


def test_a_barrier_the_ai_ignored_is_still_covered(slot_ai, patient):
    slot_ai.ignore_barriers = True
    plan = run_generate({"main_barriers": ["busy", "cost"]})
    assert plan["quality"]["usefulness"]["barrier_coverage"]["rate"] == 1.0
    assert any("cost" in item["helps_with"] for item in plan["items"])


def test_unsafe_text_is_rewritten_and_keeps_the_structure(slot_ai, patient):
    slot_ai.unsafe = {"slot_1"}
    plan = run_generate()
    rewritten = next(item for item in plan["items"] if item["title"] == "Rewrite slot_1")
    assert plan["quality"]["replaced"][0]["with"] == "rewritten"
    assert rewritten["source"] == "ai" and "statin" not in rewritten["reason"]
    assert plan["generation_metadata"]["slots"][0]["factor_key"] == rewritten["factor_key"]
    assert plan["generation_metadata"]["ai_usage"]["calls"] == 2


def test_unsafe_rewrite_falls_back_to_the_slots_template(slot_ai, patient):
    slot_ai.unsafe, slot_ai.unsafe_rewrites = {"slot_1"}, True
    plan = run_generate()
    assert plan["quality"]["replaced"][0]["with"] == "template"
    assert not any("statin" in item["reason"] for item in plan["items"])
    first = plan["generation_metadata"]["slots"][0]
    assert any(item["source"] == "template" and item["factor_key"] == first["factor_key"] for item in plan["items"])


def test_without_the_ai_the_slots_plan_is_the_template_plan(patient, monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "slots")
    slots_plan = run_generate()
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "legacy")
    legacy_plan = run_generate()
    assert slots_plan["generated_by"] == legacy_plan["generated_by"] == "rule_based"
    assert [item["title"] for item in slots_plan["items"]] == [item["title"] for item in legacy_plan["items"]]


# ---------- swap ----------


def test_swap_keeps_goal_barriers_and_merged_drivers(slot_ai, patient, client):
    patient(make_assessment("high", HIGH_SHAP), HIGH_INPUT)
    plan = run_generate({"main_barriers": ["busy", "cost"]})
    target = next(item for item in plan["items"] if item["source"] == "ai" and item["also_covers"])
    response = client.post(f"/api/action-plans/{plan['action_plan_id']}/items/{target['action_item_id']}/swap", json={"user_id": USER})
    assert response.status_code == 200, response.text
    swapped = next(item for item in response.json()["action_plan"]["items"] if item["action_item_id"] == target["action_item_id"])
    assert swapped["title"] == "Rewrite slot_1" and swapped["title"] != target["title"]
    for field in ("factor_key", "pillar", "also_covers", "helps_with"):
        assert swapped[field] == target[field], field
    assert swapped["goal"]["sessions_per_week"] == target["goal"]["sessions_per_week"]
    assert swapped["goal"]["suggested_days"] == target["goal"]["suggested_days"]
    rewrite = json.loads(slot_ai.requests[-1]["input"][1]["content"])
    assert rewrite["replace_text"]["title"] == target["title"] and rewrite["slots"][0]["also_covers"]
    stored = next(item for item in storage._action_items if item["action_item_id"] == target["action_item_id"])
    assert planner.SLOT_KEY not in stored


def test_slots_swap_without_the_ai_is_a_clear_503(patient, client, monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "slots")
    plan = run_generate()
    item_id = next(item["action_item_id"] for item in plan["items"] if not item.get("template_id"))
    response = client.post(f"/api/action-plans/{plan['action_plan_id']}/items/{item_id}/swap", json={"user_id": USER})
    assert response.status_code == 503
