from app.services.action_plan_fallback_service import fallback_item_for, generate_fallback_plan
from app.services.action_plan_pillars import PILLARS
from app.services.food_swaps import all_swaps
from app.services.action_plan_grounding import v2_enabled
from tests.conftest import DEFAULT_INPUT, DEFAULT_TOP_FACTORS, PREFS, make_assessment
import pytest

# Every test runs for both plan generators (legacy and slots); see the plan_generator fixture.
pytestmark = pytest.mark.usefixtures("plan_generator")


def pillars_of(plan) -> list[str]:
    return [item.pillar for item in plan.items]


def test_fallback_covers_all_three_pillars():
    plan = generate_fallback_plan(make_assessment(top_factors=DEFAULT_TOP_FACTORS), DEFAULT_INPUT, PREFS)
    assert set(pillars_of(plan)) == set(PILLARS)
    assert 3 <= len(plan.items) <= 6
    assert all(item.target and item.sessions_per_week >= 1 for item in plan.items)


def test_start_small_gives_one_item_per_pillar():
    plan = generate_fallback_plan(make_assessment(top_factors=DEFAULT_TOP_FACTORS), DEFAULT_INPUT, {**PREFS, "readiness": "start_small"})
    assert sorted(pillars_of(plan)) == sorted(PILLARS)
    assert all(item.sessions_per_week <= 3 for item in plan.items)


def test_blood_pressure_splits_into_diet_and_habits():
    assessment = make_assessment(top_factors=[])
    plan = generate_fallback_plan(assessment, {"systolic_bp": 150, "diastolic_bp": 95, "activity_level": "high"}, PREFS)
    bp = {item.pillar: item.title for item in plan.items if item.factor_key == "blood_pressure"}
    assert bp == {"diet": "Cut salt in your meals", "habits": "Track your blood pressure at home"}


def test_person_with_no_flags_gets_everyday_topics_in_every_pillar():
    from app.services.action_plan_lifestyle import TOPICS

    plan = generate_fallback_plan(make_assessment(risk_category="low", top_factors=[]), {"activity_level": "high"}, PREFS)
    assert sorted(set(pillars_of(plan))) == sorted(PILLARS)
    assert all(item.factor_key in TOPICS for item in plan.items)
    # Every everyday-topic template is cited, except sleep under V2: its 7-9 hour claim is still "verify".
    assert all(item.guideline_sources or (v2_enabled() and item.factor_key == "sleep") for item in plan.items)


def test_diet_examples_follow_vegetarian_preference():
    vegetarian = {swap["try"] for swap in all_swaps() if "vegetarian" in swap["tags"]}
    plan = generate_fallback_plan(
        make_assessment(top_factors=[]),
        {"systolic_bp": 150, "diastolic_bp": 95, "activity_level": "high"},
        {**PREFS, "diets": ["vegetarian"]},
    )
    diet_item = next(item for item in plan.items if item.pillar == "diet")
    for example in diet_item.specific_examples:
        assert example.split(" instead of ")[0] in vegetarian


def test_fallback_item_for_unflagged_factor_uses_pillar_prevention():
    item = fallback_item_for("cholesterol", "diet", make_assessment(top_factors=[]), {"activity_level": "high"}, PREFS)
    assert item["factor_key"] == "general" and item["pillar"] == "diet"
