"""Commit 5 (ACTION_PLAN_V2_ENABLED): New plan keeps the saved goals when nothing that decides the plan changed.

Design: docs/action-plan-generator-architecture.md §4.5-§4.6 and the eligibility contract in PLAN.md. No network,
no database; the AI is stubbed or absent and every reuse is checked for zero AI calls.
"""

import pytest

from app.models import ActionPlanPayload
from app.services import action_plan_ai_service as ai, action_plan_directives, action_plan_reuse as reuse, storage
from app.services.action_plan_constraints import build_constraints
from app.services.action_plan_directives import CareDirective
from app.services.action_plan_factors import ordered_factors
from tests.conftest import DEFAULT_INPUT, PREFS, USER, generate, make_assessment
from tests.test_action_plan_ai_slots import run_generate, slot_ai  # noqa: F401  (fixture)
from tests.test_api_action_plans import ai_item
from tests.test_clinician_review import BASE, DOCTOR, as_doctor, as_patient, assigned, doctors  # noqa: F401  (fixtures)


@pytest.fixture(autouse=True)
def v2(monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "true")


def no_ai_calls(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("the AI was called")

    for name in ("generate_ai_action_plan", "generate_ai_item_texts", "generate_ai_alternative_item", "generate_ai_slot_rewrite", "_create"):
        monkeypatch.setattr(ai, name, fail)


def signatures(plan):
    return [reuse.goal_signature(item) for item in plan["items"]]


def regenerate(client, preferences=None):
    response = client.post("/api/action-plans/generate",
                           json={"assessment_id": "a-1", "user_id": USER, "regenerate": True, "preferences": preferences or PREFS})
    return response


def stored_plan(plan_id):
    return next(row for row in storage._action_plans if row["action_plan_id"] == plan_id)


# ---------- the key ----------


def _key(preferences=None, directive_snapshot=None, card="v1", assessment=None):
    assessment = assessment or make_assessment()
    prefs = {**PREFS, **(preferences or {})}
    limits = build_constraints(assessment, DEFAULT_INPUT, [f.key for f in ordered_factors(assessment, DEFAULT_INPUT)], prefs)
    return reuse.plan_key(assessment, prefs, limits, directive_snapshot, card)


def test_key_ignores_the_order_of_unordered_answers():
    assert _key({"diets": ["halal", "vegetarian"], "main_barriers": ["cost", "busy"]}) == \
        _key({"diets": ["vegetarian", "halal", "halal"], "main_barriers": ["busy", "cost"]})


@pytest.mark.parametrize("change", [
    {"preferences": {"readiness": "very_ready"}},
    {"preferences": {"time_per_day": "30+"}},
    {"preferences": {"diets": ["halal"]}},
    {"preferences": {"main_barriers": ["busy", "cost"]}},
    {"preferences": {"takes_prescribed_medicine": False}},  # unknown (None) and "no" are different answers
    {"directive_snapshot": {"updated_at": "2026-12-21T10:00:00Z", "exercise_clearance": "light"}},
    {"card": "v0"},
    {"assessment": {**make_assessment(), "assessment_id": "a-2"}},
])
def test_any_input_that_decides_the_plan_changes_the_key(change):
    assert _key(**change) != _key()


def test_a_new_directive_revision_changes_the_key():
    first = {"updated_at": "2026-12-21T10:00:00Z", "exercise_clearance": "light"}
    assert _key(directive_snapshot=first) != _key(directive_snapshot={**first, "updated_at": "2026-12-21T11:00:00Z"})


def test_a_new_generator_revision_changes_the_key(monkeypatch):
    before = _key()
    monkeypatch.setattr(reuse, "GENERATOR_REVISION", "next")
    assert _key() != before


# ---------- reuse: template, legacy and slots origin ----------


def test_template_plan_goals_are_reused_in_order_with_fresh_ids_and_no_ai(client, patient, monkeypatch):
    first = generate(client)
    done = first["items"][0]["action_item_id"]
    next(item for item in storage._action_items if item["action_item_id"] == done)["status"] = "completed"
    no_ai_calls(monkeypatch)
    response = regenerate(client)
    assert response.status_code == 200, response.text
    again = response.json()["action_plan"]
    assert again["generation_metadata"]["reuse"] == {"reused": True, "reason": "reused", "from_plan": first["action_plan_id"]}
    assert again["action_plan_id"] != first["action_plan_id"] and signatures(again) == signatures(first)
    assert not {item["action_item_id"] for item in again["items"]} & {item["action_item_id"] for item in first["items"]}
    assert [item["next_step"] for item in again["items"]] == [item["next_step"] for item in first["items"]]  # Commit 5 keeps steps
    assert all(item["status"] == "not_started" for item in again["items"])
    assert again["generation_metadata"]["ai_usage"]["calls"] == 0
    loaded = client.get(f"/api/action-plans/assessment/a-1?user_id={USER}").json()["action_plan"]
    assert loaded["action_plan_id"] == again["action_plan_id"] and signatures(loaded) == signatures(first)


def test_legacy_ai_plan_keeps_its_wording_and_goals(client, patient, monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "legacy")
    monkeypatch.setattr(ai, "openai_available", lambda: True)
    items = [ai_item("smoking", "habits", "Quit smoking"), ai_item("weight", "diet", "Smaller portions"), ai_item("weight", "exercise", "Walk")]
    monkeypatch.setattr(ai, "generate_ai_action_plan",
                        lambda a, i, p, c=None: (ActionPlanPayload(title="t", summary="s", disclaimer="d", items=items), {"145", "92"}))
    first = generate(client)
    assert any(item["source"] == "ai" for item in first["items"])
    no_ai_calls(monkeypatch)
    again = regenerate(client).json()["action_plan"]
    assert again["generation_metadata"]["reuse"]["reused"] is True and signatures(again) == signatures(first)
    assert [(item["title"], item["source"]) for item in again["items"]] == [(item["title"], item["source"]) for item in first["items"]]
    assert again["generated_by"] == first["generated_by"]


def test_slots_plan_is_reused_with_one_first_steps_request_at_most(slot_ai, patient, client):
    first = run_generate()
    calls = len(slot_ai.requests)
    again = regenerate(client).json()["action_plan"]
    assert len(slot_ai.requests) == calls + 1  # first steps only (Commit 6); this fake answers with whole slots
    assert slot_ai.requests[-1]["text"]["format"]["name"] == "first_steps"
    assert [item["next_step"] for item in again["items"]] == [item["next_step"] for item in first["items"]]
    assert again["generation_metadata"]["reuse"]["reused"] is True and signatures(again) == signatures(first)
    assert again["generation"]["prompt_version"] == first["generation"]["prompt_version"]


def test_reuse_keeps_a_doctor_item_verbatim_and_resets_the_review(client, patient, assigned, monkeypatch):
    first = generate(client)
    as_doctor(monkeypatch)
    client.post(f"{BASE}/{first['action_plan_id']}/items", json={"title": "Bring your BP diary to clinic", "next_step": "Do it this week.", "pillar": "habits"})
    client.post(f"{BASE}/{first['action_plan_id']}/review", json={"status": "reviewed_with_changes"})
    as_patient(monkeypatch)
    before = client.get(f"/api/action-plans/assessment/a-1?user_id={USER}").json()["action_plan"]
    no_ai_calls(monkeypatch)
    again = regenerate(client).json()["action_plan"]
    assert again["generation_metadata"]["reuse"]["reused"] is True and signatures(again) == signatures(before)
    doctor = [item for item in again["items"] if item["source"] == "doctor"]
    assert [(item["title"], item["locked"]) for item in doctor] == [("Bring your BP diary to clinic", True)]
    assert again["review"]["status"] == "not_reviewed" and again["review"]["modified_since_review"] is False


def test_plain_reads_never_call_the_ai(client, patient, monkeypatch):
    first = generate(client)
    no_ai_calls(monkeypatch)
    assert client.get(f"/api/action-plans/assessment/a-1?user_id={USER}").status_code == 200
    assert generate(client, regenerate=False)["action_plan_id"] == first["action_plan_id"]  # the saved plan itself


# ---------- every reason not to reuse ----------


def _item_meta(plan_id):
    return stored_plan(plan_id)["generation_metadata"]["item_meta"]


def _first_unlocked(plan_id):
    return next(item for item in storage._action_items if item["action_plan_id"] == plan_id and not item.get("locked"))


CORRUPTIONS = {
    "incomplete_plan": lambda plan_id: stored_plan(plan_id)["generation_metadata"].update(v2_complete=None),
    "no_plan_key": lambda plan_id: stored_plan(plan_id)["generation_metadata"].pop("plan_key"),
    "items_and_metadata_differ": lambda plan_id: _item_meta(plan_id).pop(next(iter(_item_meta(plan_id)))),
    "invalid_goal": lambda plan_id: _item_meta(plan_id)[_first_unlocked(plan_id)["action_item_id"]]["goal"].update(sessions_per_week=9),
    "invalid_pillar": lambda plan_id: _item_meta(plan_id)[next(
        i for i, extra in _item_meta(plan_id).items() if extra["factor_key"] == "smoking")].update(pillar="diet"),
    "lock_without_doctor": lambda plan_id: _first_unlocked(plan_id).update(locked=True),
    "unknown_factor": lambda plan_id: _item_meta(plan_id)[_first_unlocked(plan_id)["action_item_id"]].update(factor_key="tea"),
    "invalid_merged_drivers": lambda plan_id: _item_meta(plan_id)[_first_unlocked(plan_id)["action_item_id"]].update(also_covers=["tea"]),
}


@pytest.mark.parametrize("reason", list(CORRUPTIONS))
def test_a_corrupt_saved_structure_is_not_reused(client, patient, reason):
    first = generate(client)
    CORRUPTIONS[reason](first["action_plan_id"])
    response = regenerate(client)
    assert response.status_code == 200, response.text
    assert response.json()["action_plan"]["generation_metadata"]["reuse"] == {
        "reused": False, "reason": reason, "from_plan": first["action_plan_id"]}


def test_changed_answers_are_not_reused(client, patient):
    generate(client)
    again = regenerate(client, {**PREFS, "readiness": "very_ready"}).json()["action_plan"]
    assert again["generation_metadata"]["reuse"]["reason"] == "inputs_changed"


def test_a_new_doctor_instruction_is_not_reused(client, patient, assigned):
    generate(client)
    action_plan_directives.save_directive(DOCTOR, USER, CareDirective(exercise_clearance="light"))
    again = regenerate(client).json()["action_plan"]
    assert again["generation_metadata"]["reuse"]["reason"] == "inputs_changed"


def test_a_plan_made_with_the_flag_off_is_not_reused(client, patient, monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "false")
    generate(client)
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "true")
    assert regenerate(client).json()["action_plan"]["generation_metadata"]["reuse"]["reason"] == "not_a_v2_plan"


def test_the_first_plan_records_that_there_was_nothing_to_reuse(client, patient):
    assert regenerate(client).json()["action_plan"]["generation_metadata"]["reuse"]["reason"] == "no_previous_plan"


def test_a_removed_required_habit_is_not_reused(client, patient):
    first = generate(client)
    smoking = next(item for item in first["items"] if item["factor_key"] == "smoking")
    storage._action_items[:] = [item for item in storage._action_items if item["action_item_id"] != smoking["action_item_id"]]
    _item_meta(first["action_plan_id"]).pop(smoking["action_item_id"])
    assert regenerate(client).json()["action_plan"]["generation_metadata"]["reuse"]["reason"] == "missing_required_duty"


def test_actions_unsafe_under_the_current_limits_are_not_reused(client, patient, monkeypatch):
    from app.services import action_plan_quality

    generate(client)
    real = action_plan_quality.review_against_constraints
    calls = {"n": 0}

    def strict_once(item, constraints, rules):
        calls["n"] += 1
        return [action_plan_quality.Issue("minute_cap", "test")] if calls["n"] == 1 else real(item, constraints, rules)

    monkeypatch.setattr(action_plan_quality, "review_against_constraints", strict_once)
    assert regenerate(client).json()["action_plan"]["generation_metadata"]["reuse"]["reason"] == "unsafe_under_current_limits"


def test_flag_off_regeneration_never_reuses(client, patient, monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "false")
    generate(client)
    assert "reuse" not in regenerate(client).json()["action_plan"]["generation_metadata"]


# ---------- persistence (§4.6) ----------


def test_saved_order_is_explicit_and_used_for_reads(client, patient):
    plan = generate(client)
    order = stored_plan(plan["action_plan_id"])["generation_metadata"]["item_order"]
    assert order == [item["action_item_id"] for item in plan["items"]]
    rows = [item for item in storage._action_items if item["action_plan_id"] == plan["action_plan_id"]]
    for row in rows:
        row["created_at"] = "2026-01-01T00:00:00Z"  # tied timestamps: the saved order still decides
    storage._action_items.reverse()
    loaded = client.get(f"/api/action-plans/assessment/a-1?user_id={USER}").json()["action_plan"]
    assert [item["action_item_id"] for item in loaded["items"]] == order
    assert stored_plan(plan["action_plan_id"])["generation_metadata"]["v2_complete"] is True


def test_a_failed_metadata_write_leaves_no_plan_behind(client, patient, monkeypatch):
    first = generate(client)
    real = storage.update_action_plan_metadata

    def fail_second(plan_id, metadata):
        if metadata.get("v2_complete") is True:
            raise RuntimeError("database went away")
        real(plan_id, metadata)

    monkeypatch.setattr(storage, "update_action_plan_metadata", fail_second)
    response = regenerate(client, {**PREFS, "readiness": "very_ready"})
    assert response.status_code == 500
    assert [plan["action_plan_id"] for plan in storage._action_plans] == [first["action_plan_id"]]


def test_a_reload_that_does_not_match_is_a_409_and_nothing_is_kept(client, patient, monkeypatch):
    first = generate(client)
    real = storage.get_action_plan

    def reordered(plan_id, user_id):
        plan = real(plan_id, user_id)
        if plan and plan_id != first["action_plan_id"]:
            plan = {**plan, "generation_metadata": {**plan["generation_metadata"], "item_order": list(reversed(plan["generation_metadata"]["item_order"]))}}
        return plan

    monkeypatch.setattr(storage, "get_action_plan", reordered)
    response = regenerate(client, {**PREFS, "readiness": "very_ready"})
    assert response.status_code == 409
    assert [plan["action_plan_id"] for plan in storage._action_plans] == [first["action_plan_id"]]


def test_an_incomplete_plan_is_never_served(client, patient):
    first = generate(client)
    second = regenerate(client, {**PREFS, "readiness": "very_ready"}).json()["action_plan"]
    stored_plan(second["action_plan_id"])["generation_metadata"]["v2_complete"] = False
    loaded = client.get(f"/api/action-plans/assessment/a-1?user_id={USER}").json()["action_plan"]
    assert loaded["action_plan_id"] == first["action_plan_id"]
    assert all(plan["action_plan_id"] != second["action_plan_id"] for plan in storage._action_plans)


def test_a_plan_built_while_the_doctor_changed_instructions_is_discarded(client, patient, monkeypatch):
    first = generate(client)
    real = action_plan_directives.load_directive
    calls = {"n": 0}

    def changes_midway(user_id):
        calls["n"] += 1
        directive, row = real(user_id)
        return (directive, row) if calls["n"] == 1 else (CareDirective(), {"updated_at": "2026-12-21T12:00:00Z"})

    monkeypatch.setattr(action_plan_directives, "load_directive", changes_midway)
    response = regenerate(client, {**PREFS, "readiness": "very_ready"})
    assert response.status_code == 409
    assert [plan["action_plan_id"] for plan in storage._action_plans] == [first["action_plan_id"]]
