"""Phase 2: everyday topics, the fixed medicine habit, positive diet actions, alcohol and the corpus-wide figure check."""

import pytest

from app.services import action_plan_quality
from app.services.action_plan_constraints import build_constraints, rules
from app.services.action_plan_fallback_service import fallback_item_for, generate_fallback_plan
from app.services.action_plan_lifestyle import TOPICS, lifestyle_topics
from app.services.action_plan_quality import review_item
from tests.conftest import DEFAULT_INPUT, DEFAULT_TOP_FACTORS, PREFS, USER, generate, make_assessment

CALM = {"systolic_bp": 125, "diastolic_bp": 80, "activity_level": "high"}


def constraints_for(inputs, assessment=None, **prefs):
    return build_constraints(assessment or make_assessment(), inputs, [], {**PREFS, **prefs})


# ---------- Everyday topics and their templates ----------


@pytest.mark.parametrize(("key", "pillar"), [
    ("healthy_plate", "diet"), ("fish", "diet"), ("strength", "exercise"),
    ("sitting", "exercise"), ("sleep", "habits"), ("stress", "habits"),
])
def test_every_topic_has_a_cited_template_that_passes_the_checks(key, pillar):
    constraints = constraints_for(CALM)
    item = fallback_item_for(key, pillar, make_assessment(), CALM, PREFS, constraints)
    assert item["factor_key"] == key and item["pillar"] == pillar
    assert item["guideline_sources"] and all(source["page"] for source in item["guideline_sources"])
    issues = [issue for issue in review_item(item, set(), constraints) if issue.code != "unsupported_figure"]
    assert issues == []


def test_template_numbers_come_from_the_rules_file():
    life = rules()["lifestyle"]
    sleep = fallback_item_for("sleep", "habits", make_assessment(), CALM, PREFS)
    assert f"{life['sleep']['hours_min']} to {life['sleep']['hours_max']} hours" in sleep["target"]
    strength = fallback_item_for("strength", "exercise", make_assessment(), CALM, PREFS, constraints_for(CALM))
    assert strength["sessions_per_week"] == life["strength"]["days_per_week"]
    assert "sleep apnoea" in sleep["reason"]


def test_strength_is_skipped_with_uncontrolled_bp_or_restricted_exercise():
    keys = lambda inputs, **kw: [topic.key for topic in lifestyle_topics(inputs, PREFS, constraints_for(inputs, **kw))]  # noqa: E731
    assert "strength" in keys(CALM)
    assert "strength" not in keys({"systolic_bp": 160, "diastolic_bp": 80})
    assert "strength" not in keys({"systolic_bp": 150, "diastolic_bp": 100})
    assert "strength" not in keys(CALM, assessment=make_assessment(risk_category="high"))
    off = keys({"systolic_bp": 185, "diastolic_bp": 90})
    assert "strength" not in off and "sitting" not in off  # no exercise at all


def test_fish_is_never_offered_to_vegetarians():
    assert "fish" in [topic.key for topic in lifestyle_topics(CALM, PREFS)]
    assert "fish" not in [topic.key for topic in lifestyle_topics(CALM, {**PREFS, "diets": ["vegetarian"]})]


def test_healthy_plate_examples_follow_diets():
    plate = fallback_item_for("healthy_plate", "diet", make_assessment(), CALM, {**PREFS, "diets": ["vegetarian"]})
    text = " ".join(plate["specific_examples"]).lower()
    assert "fish" not in text and "chicken" not in text and "tempeh" in text


def test_plans_with_room_include_positive_diet_actions(client, patient):
    patient(make_assessment(top_factors=[]), {**CALM, "smoking_status": "yes"})
    plan = generate(client)
    diet = [item for item in plan["items"] if item["pillar"] == "diet"]
    assert any(item["factor_key"] in ("healthy_plate", "fish") for item in diet)
    assert all(item["factor_key"] in TOPICS or item["factor_key"] in ("smoking", "general") for item in plan["items"])


# ---------- Medicine adherence ----------


def test_medicine_habit_is_added_only_when_the_user_takes_prescribed_medicine(client, patient):
    without = generate(client)
    assert all(item["factor_key"] != "medicine_adherence" for item in without["items"])
    from app.services.action_plan_grounding import v2_enabled
    if v2_enabled():
        # A fixed medicine card leaves no writable visit for two other required habits.
        patient(assessment_input={"smoking_status": "no", "systolic_bp": 118, "diastolic_bp": 76})
    plan = generate(client, {**PREFS, "takes_prescribed_medicine": True, "readiness": "start_small"})
    medicine = [item for item in plan["items"] if item["factor_key"] == "medicine_adherence"]
    assert len(medicine) == 1
    item = medicine[0]
    assert item["template_id"] == "medicine_adherence" and item["pillar"] == "habits"
    assert item["next_step"] == "Take your medicines as your doctor prescribed; don't stop them without asking your doctor."
    assert item["goal"]["sessions_per_week"] == 7  # never "start small" for medicines
    assert plan["preferences"]["takes_prescribed_medicine"] is True


def test_medicine_habit_is_written_from_the_template_even_when_the_ai_is_available(client, patient, monkeypatch):
    from app.models import ActionPlanPayload
    from app.services import action_plan_ai_service
    from tests.test_api_action_plans import ai_item

    monkeypatch.setattr(action_plan_ai_service, "openai_available", lambda: True)
    items = [ai_item("smoking", "habits", "Quit smoking"), ai_item("weight", "diet", "Smaller portions"),
             ai_item("weight", "exercise", "Walk")]
    monkeypatch.setattr(action_plan_ai_service, "generate_ai_action_plan",
                        lambda a, i, p, c=None: (ActionPlanPayload(title="t", summary="s", disclaimer="d", items=items), {"145", "92"}))
    plan = generate(client, {**PREFS, "takes_prescribed_medicine": True})
    medicine = next(item for item in plan["items"] if item["factor_key"] == "medicine_adherence")
    assert medicine["title"] == "Take your medicines as prescribed" and medicine["template_id"] == "medicine_adherence"


def test_the_medicine_habit_cannot_be_swapped(client, patient):
    plan = generate(client, {**PREFS, "takes_prescribed_medicine": True})
    medicine = next(item for item in plan["items"] if item["factor_key"] == "medicine_adherence")
    response = client.post(f"/api/action-plans/{plan['action_plan_id']}/items/{medicine['action_item_id']}/swap", json={"user_id": USER})
    assert response.status_code == 409


def test_ai_schema_never_offers_the_medicine_factor():
    from app.services.action_plan_ai_service import _factor_keys
    from app.services.action_plan_factors import ordered_factors

    constraints = build_constraints(make_assessment(), DEFAULT_INPUT, [], {**PREFS, "takes_prescribed_medicine": True})
    assert "medicine_adherence" not in _factor_keys(ordered_factors(make_assessment(), DEFAULT_INPUT), constraints)


# ---------- Alcohol ----------


@pytest.mark.parametrize("text", [
    "A glass of red wine is good for your heart.",
    "Moderate drinking helps protect your heart.",
    "Beer has benefits for cardiovascular health.",
])
def test_alcohol_is_never_recommended_for_heart_benefit(text):
    item = {"title": "t", "pillar": "habits", "reason": text, "next_step": "x", "target": ""}
    assert "alcohol_benefit" in {issue.code for issue in review_item(item, set())}


def test_alcohol_template_says_cut_down_or_avoid():
    plan = generate_fallback_plan(make_assessment(top_factors=[]), {"alcohol_intake": "yes", "activity_level": "high"}, PREFS)
    alcohol = next(item for item in plan.items if item.factor_key == "alcohol")
    assert "avoid" in alcohol.title.lower() and str(rules()["alcohol"]["limit_drinks_per_day"]) in alcohol.reason
    assert {issue.code for issue in review_item(alcohol.model_dump(), set())} <= {"unsupported_figure"}


# ---------- Corpus-wide figures ----------


def test_figures_anywhere_in_the_guideline_corpus_are_accepted(monkeypatch):
    from app.services import chatbot_rag_service

    action_plan_quality.corpus_numbers.cache_clear()
    monkeypatch.setattr(chatbot_rag_service, "corpus_texts", lambda *_: ["Fish at least 2-4 servings a week; limit salt to 5 g a day."])
    try:
        from app.services.action_plan_ai_service import _numbers_allowed

        allowed = _numbers_allowed([], {}, [])  # no excerpts retrieved for this plan
        item = {"title": "t", "pillar": "diet", "reason": "ok", "next_step": "Keep salt under 5 g a day", "target": ""}
        assert review_item(item, allowed) == []
        assert "unsupported_figure" in {issue.code for issue in review_item({**item, "next_step": "Keep salt under 3 g"}, allowed)}
    finally:
        action_plan_quality.corpus_numbers.cache_clear()


def test_new_guidelines_are_registered_and_missing_ones_are_skipped():
    from app.services.guideline_sources import GUIDELINE_SOURCES

    ids = {source.id: source for source in GUIDELINE_SOURCES}
    assert {"msh_hypertension_2018", "cvd_prevention_2017", "dyslipidaemia_2023", "t2dm_2020", "tobacco_2016", "mdg_2020"} <= set(ids)
    assert ids["t2dm_2020"].include_pages  # PDF read and page ranges set
    assert all(not ids[key].include_pages for key in ("tobacco_2016", "mdg_2020"))  # set once the PDFs are read
