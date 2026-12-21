"""Commit 3a (ACTION_PLAN_V2_ENABLED): duties before variety, the highest-BP card, the no-save 409, food pre-filter.

Design: docs/action-plan-generator-architecture.md §4.2, §4.6 and the 3a row of §6. Templates only (no AI).
"""

import pytest

from app.models import ActionPlanItemPayload
from app.services import action_plan_ai_service, action_plan_allocation as allocation, action_plan_fallback_service
from app.services.action_plan_allocation import ACTIVITY_QUESTION, ALCOHOL_FREE_DAYS, BP_LOG, QUIT_SUPPORT, UNBUILDABLE_MESSAGE
from app.services.action_plan_constraints import build_constraints
from app.services.action_plan_directives import CareDirective
from app.services.action_plan_factors import ordered_factors, same_encounter_bp
from app.services.action_plan_quality import clinical_guard
from scripts.eval_action_plans import HIGH_INPUT, HIGH_SHAP, MODERATE_INPUT, MODERATE_SHAP
from tests.conftest import DEFAULT_INPUT, PREFS, USER, generate, make_assessment
from tests.test_api_action_plans import ai_item


@pytest.fixture
def v2(monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "true")


@pytest.fixture
def v2_off(monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "false")


def no_ai(monkeypatch):
    """The AI must not be asked (fails the test if it is)."""
    def fail(*args, **kwargs):
        raise AssertionError("the AI was called")

    monkeypatch.setattr(action_plan_ai_service, "openai_available", lambda: True)
    monkeypatch.setattr(action_plan_ai_service, "generate_ai_action_plan", fail)
    monkeypatch.setattr(action_plan_ai_service, "generate_ai_item_texts", fail)


def card(plan: dict, factor_key: str, pillar: str = "habits") -> dict:
    return next(item for item in plan["items"] if item["factor_key"] == factor_key and item["pillar"] == pillar)


def eval_patient(patient, inputs, shap, risk="high"):
    """The eval script's fictional patient (inputs + SHAP explanation) as assessment "a-1"."""
    patient(make_assessment(risk_category=risk, top_factors=shap), inputs)


# ---------- highest BP band (same visit) ----------


@pytest.mark.parametrize(("systolic", "diastolic", "expected"), [
    (209, 119, False), (210, 119, True), (209, 120, True), (None, 120, True), (210, None, True), (186, 112, False),
])
def test_same_encounter_band_uses_either_reading_on_its_own(systolic, diastolic, expected):
    assert same_encounter_bp({"systolic_bp": systolic, "diastolic_bp": diastolic}) is expected


def test_v2_highest_bp_gives_one_fixed_urgent_card(client, patient, v2, monkeypatch):
    no_ai(monkeypatch)
    patient(make_assessment(risk_category="high", top_factors=[]), {**DEFAULT_INPUT, "systolic_bp": 212, "diastolic_bp": 124})
    plan = generate(client)
    assert len(plan["items"]) == 1
    urgent = plan["items"][0]
    assert urgent["factor_key"] == "bp_urgent" and urgent["template_id"] == "bp_same_encounter"
    assert urgent["goal"]["sessions_per_week"] == 1 and urgent["goal"]["suggested_days"] == []
    assert "212/124" in urgent["reason"] and "repeat" in urgent["next_step"]
    assert plan["generated_by"] == "rule_based" and plan["generation_metadata"]["urgent_bp_review"] is True
    assert plan["reminders_by_default"] is False and plan["reassessment"] is None
    # Fixed card: no swap.
    swap = client.post(f"/api/action-plans/{plan['action_plan_id']}/items/{urgent['action_item_id']}/swap", json={"user_id": USER})
    assert swap.status_code == 409


def test_v2_isolated_diastolic_120_also_gives_the_urgent_card(client, patient, v2):
    patient(make_assessment(risk_category="high", top_factors=[]), {**DEFAULT_INPUT, "systolic_bp": None, "diastolic_bp": 120})
    assert [item["template_id"] for item in generate(client)["items"]] == ["bp_same_encounter"]


def test_v2_just_below_the_band_keeps_the_ordinary_urgent_plan(client, patient, v2):
    patient(make_assessment(risk_category="high", top_factors=[]), {**DEFAULT_INPUT, "systolic_bp": 209, "diastolic_bp": 119})
    plan = generate(client)
    assert len(plan["items"]) > 1 and plan["items"][0]["factor_key"] == "bp_urgent"
    assert all(item["template_id"] != "bp_same_encounter" for item in plan["items"])


def test_flag_off_highest_bp_keeps_todays_plan(client, patient, v2_off):
    patient(make_assessment(risk_category="high", top_factors=[]), {**DEFAULT_INPUT, "systolic_bp": 212, "diastolic_bp": 124})
    plan = generate(client)
    assert len(plan["items"]) > 1 and "urgent_bp_review" not in plan["generation_metadata"]


# ---------- no-save contract ----------


def test_v2_unbuildable_plan_is_a_409_and_keeps_the_previous_plan(client, patient, v2, monkeypatch):
    previous = generate(client)

    def refuse(*args, **kwargs):
        raise allocation.PlanUnbuildable("internal detail that must not reach the patient")

    monkeypatch.setattr(allocation, "allocate", refuse)
    changed = {**PREFS, "readiness": "very_ready"}  # changed answers: a fresh plan is built, not the saved goals reused
    response = client.post("/api/action-plans/generate", json={"assessment_id": "a-1", "user_id": USER, "regenerate": True, "preferences": changed})
    assert response.status_code == 409 and response.json() == {"detail": UNBUILDABLE_MESSAGE}
    loaded = client.get(f"/api/action-plans/assessment/a-1?user_id={USER}").json()["action_plan"]
    assert loaded["action_plan_id"] == previous["action_plan_id"]


def test_v2_final_number_failure_is_a_409_not_a_500(client, patient, v2, monkeypatch):
    from app.services import action_plan_grounding

    monkeypatch.setattr(action_plan_grounding, "grounding_errors", lambda *args, **kwargs: ["0:patient:bp"])
    response = client.post("/api/action-plans/generate", json={"assessment_id": "a-1", "user_id": USER, "regenerate": True, "preferences": PREFS})
    assert response.status_code == 409 and response.json() == {"detail": UNBUILDABLE_MESSAGE}


# ---------- crowded plans (eval pressure cases) ----------


def test_v2_many_drivers_start_small_covers_every_driver_in_three_cards(client, patient, v2):
    eval_patient(patient, HIGH_INPUT, HIGH_SHAP)
    plan = generate(client, {**PREFS, "readiness": "start_small"})
    assert len(plan["items"]) == 3 and plan["items"][0]["factor_key"] == "high_risk"
    visit = card(plan, "high_risk")
    assert visit["specific_examples"] == [ACTIVITY_QUESTION, BP_LOG, QUIT_SUPPORT, ALCOHOL_FREE_DAYS]
    assert visit["also_covers"] == ["smoking", "alcohol"]
    assert {item["pillar"] for item in plan["items"]} == {"habits", "diet", "exercise"}
    assert plan["quality"]["usefulness"]["driver_coverage"]["missing"] == []
    audit = plan["generation_metadata"]["allocation"]
    assert {entry["rule"] for entry in audit["embedded"]} >= {"visit_activity_question", "visit_bp_log", "visit_quit_support",
                                                              "visit_alcohol_free_days"}
    assert audit["missed_drivers"] == []


def test_v2_start_small_with_bp_and_smoking_keeps_both_duties(client, patient, v2):
    eval_patient(patient, MODERATE_INPUT, MODERATE_SHAP, risk="moderate")
    plan = generate(client, {**PREFS, "readiness": "start_small"})
    assert len(plan["items"]) == 3
    bp_habit = card(plan, "blood_pressure")
    assert QUIT_SUPPORT in bp_habit["specific_examples"] and bp_habit["also_covers"] == ["smoking"]
    assert plan["quality"]["usefulness"]["driver_coverage"]["missing"] == []


def test_flag_off_start_small_still_drops_a_duty(client, patient, v2_off):
    # The gap V2 closes: with one card per pillar the home BP habit loses its place.
    eval_patient(patient, MODERATE_INPUT, MODERATE_SHAP, risk="moderate")
    plan = generate(client, {**PREFS, "readiness": "start_small"})
    assert "blood_pressure" in plan["quality"]["usefulness"]["driver_coverage"]["missing"]


def test_v2_full_plan_keeps_separate_duties_and_merges_drivers_with_phrases(client, patient, v2):
    eval_patient(patient, HIGH_INPUT, HIGH_SHAP)
    plan = generate(client, {**PREFS, "takes_prescribed_medicine": True, "time_per_day": "5-10"})
    keys = [(item["factor_key"], item["pillar"]) for item in plan["items"]]
    assert ("blood_pressure", "habits") in keys and ("smoking", "habits") in keys and len(plan["items"]) <= 6
    assert all(item["factor_key"] != "medicine_adherence" for item in plan["items"])
    for item in plan["items"]:
        # A merged driver always has its phrase on the card; a tag alone never counts.
        for key in item["also_covers"]:
            phrases = [c.phrase for c in (*allocation.PACKING, *allocation.MERGES) if c.duty == key]
            assert any(phrase in item["specific_examples"] for phrase in phrases), (item["title"], key)
    assert plan["quality"]["usefulness"]["driver_coverage"]["missing"] == []


# ---------- locks ----------


def test_v2_locked_items_are_never_hosts_or_rewritten():
    locked = {"title": "Doctor's habit", "priority": "high", "factor": "Doctor", "difficulty": "easy", "reason": "r",
              "timeframe": "t", "specific_examples": ["As agreed"], "next_step": "n", "barrier_plan": "", "measure": "m",
              "factor_key": "high_risk", "pillar": "habits", "locked": True, "source": "doctor"}
    duty = {**locked, "title": "Smoking", "factor_key": "smoking", "locked": False, "specific_examples": ["x"]}
    items = allocation.allocate([dict(locked), duty], {"high_risk": 0, "smoking": 1}, start_small=True, max_items=6,
                                required=["high_risk", "smoking"], included=[], closed_pillars=set(),
                                top_up=lambda pillar: {**duty, "title": f"Fill {pillar}", "factor_key": "general", "pillar": pillar},
                                drivers=["smoking"])
    kept = next(item for item in items if item.get("locked"))
    assert kept["specific_examples"] == ["As agreed"] and not kept.get("also_covers")
    # The locked visit is never a host: smoking keeps its own card instead of being folded into it.
    assert any(item["factor_key"] == "smoking" and not item.get("locked") for item in items)


# ---------- late compatible swap ----------


def test_v2_swap_keeps_the_duties_the_card_carried(client, patient, v2, monkeypatch):
    eval_patient(patient, MODERATE_INPUT, MODERATE_SHAP, risk="moderate")
    plan = generate(client, {**PREFS, "readiness": "start_small"})
    bp_habit = card(plan, "blood_pressure")

    def fake_alternative(assessment, assessment_input, current, others, preferences, feedback=None, constraints=None):
        return ActionPlanItemPayload(**ai_item("blood_pressure", "habits", "Morning BP check", specific_examples=["Before breakfast"],
                                               **bp_habit["goal"])), set()

    monkeypatch.setattr(action_plan_ai_service, "openai_available", lambda: True)
    monkeypatch.setattr(action_plan_ai_service, "generate_ai_alternative_item", fake_alternative)
    response = client.post(f"/api/action-plans/{plan['action_plan_id']}/items/{bp_habit['action_item_id']}/swap", json={"user_id": USER})
    assert response.status_code == 200, response.text
    swapped = next(item for item in response.json()["action_plan"]["items"] if item["action_item_id"] == bp_habit["action_item_id"])
    assert swapped["title"] == "Morning BP check"
    assert swapped["specific_examples"][0] == QUIT_SUPPORT and swapped["also_covers"] == ["smoking"]


# ---------- idempotence and food pre-filter ----------


def test_v2_finalising_twice_changes_nothing(v2):
    assessment = make_assessment(risk_category="high", top_factors=HIGH_SHAP)
    prefs = {**PREFS, "readiness": "start_small"}
    limits = build_constraints(assessment, HIGH_INPUT, [f.key for f in ordered_factors(assessment, HIGH_INPUT)], prefs)
    once = action_plan_fallback_service.compose_template_items(assessment, HIGH_INPUT, prefs, limits)
    twice = action_plan_fallback_service.finalise_items([dict(item) for item in once], assessment, HIGH_INPUT, prefs, limits)
    assert twice == once


@pytest.mark.parametrize(("enabled", "expected"), [("true", 4), ("false", 3)])
def test_blocked_foods_are_filtered_before_the_example_limit(monkeypatch, enabled, expected):
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", enabled)
    assessment = make_assessment()
    limits = build_constraints(assessment, DEFAULT_INPUT, ["weight"], PREFS, CareDirective(clinical_diet_tags=["high_potassium"]))
    item = action_plan_fallback_service.fallback_item_for("weight", "diet", assessment, DEFAULT_INPUT, PREFS, limits)
    # Flag off, the banana swap is dropped after the limit (3 left); V2 fills all 4 places with usable swaps.
    guarded = clinical_guard(item, limits)
    assert not any("banana" in example.lower() for example in guarded["specific_examples"])
    assert len(guarded["specific_examples"]) == expected
