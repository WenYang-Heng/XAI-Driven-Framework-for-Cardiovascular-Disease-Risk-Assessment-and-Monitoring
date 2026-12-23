"""Number check in the live plan path (ACTION_PLAN_V2_ENABLED on): headings, swaps, slots goals, the final check.

The checker itself (claims, allowlists) is tested in test_eval_action_plans.py.
"""

import pytest

from app.models import ActionPlanItemPayload, ActionPlanPayload
from app.services import action_plan_ai_service, action_plan_fallback_service, action_plan_planner, action_plan_service, storage
from app.services.action_plan_allocation import PlanUnbuildable
from app.services.action_plan_constraints import build_constraints
from app.services.action_plan_factors import ordered_factors
from tests.conftest import DEFAULT_INPUT, PREFS, USER, generate, make_assessment, template_goal
from tests.test_api_action_plans import ai_item


@pytest.fixture
def v2(monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "true")


@pytest.fixture
def v2_off(monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "false")  # also when the suite runs with ACTION_PLAN_V2_TESTS=true


@pytest.fixture
def stub_plan(monkeypatch):
    """Legacy AI 'available' with a canned, well-formed plan; returns a setter for its heading."""
    monkeypatch.setattr(action_plan_ai_service, "openai_available", lambda: True)
    monkeypatch.setenv("ACTION_PLAN_GENERATOR", "legacy")
    state = {"summary": "s"}
    items = [
        ai_item("smoking", "habits", "Quit smoking"),
        ai_item("weight", "diet", "Smaller portions"),
        ai_item("weight", "exercise", "Walk"),
    ]

    def fake_plan(assessment, assessment_input, preferences, constraints=None):
        return ActionPlanPayload(title="Plan", summary=state["summary"], disclaimer="d", items=items), {"145", "92"}

    monkeypatch.setattr(action_plan_ai_service, "generate_ai_action_plan", fake_plan)
    return state


def _limits(inputs=DEFAULT_INPUT, prefs=PREFS):
    assessment = make_assessment()
    return assessment, build_constraints(assessment, inputs, [factor.key for factor in ordered_factors(assessment, inputs)], prefs)


# ---------- generation ----------


def test_v2_grounded_ai_plan_is_kept(client, patient, v2, stub_plan):
    plan = generate(client)
    assert plan["generated_by"] == "ai_assisted"
    assert plan["generation_metadata"]["action_plan_v2"] is True
    assert plan["quality"]["replaced"] == [] and plan["quality"]["final_check_replaced"] == 0


def test_v2_unsupported_number_in_the_summary_falls_back_to_templates(client, patient, v2, stub_plan):
    stub_plan["summary"] = "Your risk is 45%, so start here."  # the estimate is 62%
    plan = generate(client)
    assert plan["generated_by"] == "rule_based"
    assert "heading" in plan["generation_metadata"]["fallback_reason"]


def test_v2_patient_value_in_the_summary_is_allowed(client, patient, v2, stub_plan):
    stub_plan["summary"] = "Your blood pressure is 145/92 and your risk is 62%."
    assert generate(client)["generated_by"] == "ai_assisted"


def test_flag_off_does_not_check_the_heading(client, patient, v2_off, stub_plan):
    stub_plan["summary"] = "Your risk is 45%, so start here."
    plan = generate(client)
    assert plan["generated_by"] == "ai_assisted" and "action_plan_v2" not in plan["generation_metadata"]


# ---------- final check ----------


def _final_plan(items):
    return {"title": "Plan", "summary": "s", "disclaimer": "d", "items": items}


def test_v2_final_check_replaces_only_the_failing_item(v2):
    assessment, limits = _limits()
    good = {**ai_item("weight", "exercise", "Walk"), "source": "ai"}
    bad = {**ai_item("smoking", "habits", "Quit smoking"), "next_step": "Cut down to 3 cigarettes a day.", "source": "ai"}
    plan = action_plan_service._normalise_plan(
        ActionPlanPayload(**_final_plan([ActionPlanItemPayload(**good), ActionPlanItemPayload(**bad)])),
        assessment, DEFAULT_INPUT, PREFS, limits, [],
    ).model_dump()

    grounded, replaced = action_plan_service._ground_final_plan(plan, assessment, DEFAULT_INPUT, PREFS, limits, [])
    assert replaced == 1
    by_factor = {item["factor_key"]: item for item in grounded["items"]}
    assert by_factor["smoking"]["source"] == "template" and "3 cigarettes" not in by_factor["smoking"]["next_step"]
    assert any(item["title"] == "Walk" and item["source"] == "ai" for item in grounded["items"])


def test_v2_final_check_stops_when_the_template_also_fails(v2, monkeypatch):
    assessment, limits = _limits()
    bad = {**ai_item("smoking", "habits", "Quit smoking"), "next_step": "Cut down to 3 cigarettes a day."}
    real = action_plan_fallback_service.fallback_item_for
    monkeypatch.setattr(action_plan_fallback_service, "fallback_item_for",
                        lambda *args, **kwargs: {**real(*args, **kwargs), "next_step": "Cut down to 3 cigarettes a day."})
    good = ai_item("weight", "exercise", "Walk")
    with pytest.raises(PlanUnbuildable, match="verify the numbers"):
        action_plan_service._ground_final_plan(_final_plan([good, bad]), assessment, DEFAULT_INPUT, PREFS, limits, [])


def test_v2_final_check_skips_locked_doctor_items(v2):
    assessment, limits = _limits()
    locked = {**ai_item("smoking", "habits", "Doctor's plan"), "next_step": "Cut down to 3 cigarettes a day.",
              "locked": True, "source": "doctor"}
    grounded, replaced = action_plan_service._ground_final_plan(_final_plan([locked]), assessment, DEFAULT_INPUT, PREFS, limits, [])
    assert replaced == 0 and grounded["items"][0]["next_step"] == "Cut down to 3 cigarettes a day."


# ---------- swap ----------


def _swap(client, plan, item):
    return client.post(f"/api/action-plans/{plan['action_plan_id']}/items/{item['action_item_id']}/swap", json={"user_id": USER})


def test_v2_swap_keeps_the_saved_goal(client, patient, v2, monkeypatch):
    plan = generate(client)
    target = next(item for item in plan["items"] if item["factor_key"] == "smoking")

    def fake_alternative(assessment, assessment_input, current, others, preferences, feedback=None, constraints=None):
        return ActionPlanItemPayload(**ai_item("smoking", "habits", "A new idea", **target["goal"])), set()

    monkeypatch.setattr(action_plan_ai_service, "openai_available", lambda: True)
    monkeypatch.setattr(action_plan_ai_service, "generate_ai_alternative_item", fake_alternative)
    response = _swap(client, plan, target)
    assert response.status_code == 200, response.text
    swapped = next(item for item in response.json()["action_plan"]["items"] if item["action_item_id"] == target["action_item_id"])
    assert swapped["title"] == "A new idea" and swapped["goal"] == target["goal"]


def test_v2_swap_with_an_unsupported_number_is_refused(client, patient, v2, monkeypatch):
    plan = generate(client)
    target = next(item for item in plan["items"] if item["factor_key"] == "smoking")

    def fake_alternative(assessment, assessment_input, current, others, preferences, feedback=None, constraints=None):
        return ActionPlanItemPayload(**ai_item("smoking", "habits", "A new idea", next_step="Smoke 3 fewer a day.",
                                               **target["goal"])), set()

    monkeypatch.setattr(action_plan_ai_service, "openai_available", lambda: True)
    monkeypatch.setattr(action_plan_ai_service, "generate_ai_alternative_item", fake_alternative)
    response = _swap(client, plan, target)
    assert response.status_code == 503
    loaded = client.get(f"/api/action-plans/assessment/a-1?user_id={USER}").json()["action_plan"]
    unchanged = next(item for item in loaded["items"] if item["action_item_id"] == target["action_item_id"])
    assert unchanged["title"] == target["title"] and unchanged["goal"] == target["goal"]


def test_v2_swap_without_a_saved_goal_needs_a_new_plan(client, patient, v2, monkeypatch):
    plan = generate(client)
    target = next(item for item in plan["items"] if item["factor_key"] == "smoking")
    stored = next(row for row in storage._action_plans if row["action_plan_id"] == plan["action_plan_id"])
    meta = stored["generation_metadata"]["item_meta"][target["action_item_id"]]
    meta.pop("goal", None)
    meta.pop("weeks", None)
    monkeypatch.setattr(action_plan_ai_service, "openai_available", lambda: True)
    response = _swap(client, plan, target)
    assert response.status_code == 409 and "new plan" in response.json()["detail"]


# ---------- slots goal and templates ----------


def test_v2_slots_keep_the_planned_target(v2):
    planned = action_plan_planner.plan_items(make_assessment(), DEFAULT_INPUT, PREFS, _limits()[1], [])[0]
    text = {**ai_item(planned.factor_key, planned.pillar, "AI title"), "target": "Something else entirely"}
    assert action_plan_planner.merge_text(planned, text)["target"] == planned.target_size


def test_flag_off_slots_take_the_ai_target(v2_off):
    planned = action_plan_planner.plan_items(make_assessment(), DEFAULT_INPUT, PREFS, _limits()[1], [])[0]
    text = {**ai_item(planned.factor_key, planned.pillar, "AI title"), "target": "Something else entirely"}
    merged = action_plan_planner.merge_text(planned, text)
    assert merged["target"] == ("Something else entirely" if planned.ai_writable else planned.target_size)


@pytest.mark.parametrize(("enabled", "expected"), [("true", "Take 2 readings"), ("false", "Take one reading this week")])
def test_bp_template_first_step_matches_its_goal(monkeypatch, enabled, expected):
    # Goal "2 home BP readings": with the number check on the first step asks for the same 2 readings.
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", enabled)
    # Diagnosed hypertension with a normal reading: no follow-up timing, so the home-reading step is used.
    inputs = {**DEFAULT_INPUT, "systolic_bp": 118, "diastolic_bp": 76, "diagnosed_hypertension": "yes"}
    assessment, limits = _limits(inputs)
    item = action_plan_fallback_service.fallback_item_for("blood_pressure", "habits", assessment, inputs, PREFS, limits)
    assert item["target"] == template_goal("blood_pressure", "habits", inputs)["target"]
    assert item["next_step"].startswith(expected)


# ---------- "one reading alone does not confirm": advice, not an amount (7f.4) ----------


@pytest.mark.parametrize("text, allowed", [
    ("Your reading was 145/92 mmHg. One reading alone does not confirm high blood pressure.", True),
    ("Your reported reading was 145/92; a single home reading can’t confirm a condition.", True),
    ("Checking at home helps without treating one reading as a diagnosis.", True),
    ("One reading alone does not confirm it, so take two home readings.", True),
    ("One reading confirms high blood pressure.", False),
    ("Take one reading on Monday.", False),
    ("One reading is enough this week.", False),
    ("Take 2 home readings.", True), ("Take two home blood pressure readings.", True), ("Take five home blood pressure readings.", False),
    ("One reading alone does not confirm it, so take five home readings.", False),
    ("Your reading was 160/100. One reading alone does not confirm it.", False),
])
def test_only_the_single_reading_caution_is_skipped(text, allowed):
    from app.services.action_plan_grounding import allowlist, number_errors

    template = {"factor_key": "blood_pressure", "target": "2 home BP readings", "sessions_per_week": 2}
    assert (number_errors(text, allowlist(DEFAULT_INPUT, 0.2, template, template)) == []) is allowed
