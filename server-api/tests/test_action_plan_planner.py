"""Deterministic planner (C2), shared item selection (C1), merged drivers (C0) and barrier techniques (B3).

Fictional patients only; no database and no OpenAI calls (guideline search is stubbed unless stated).
"""

import re

import pytest

from app.services.action_plan_grounding import v2_enabled

from app.models import ActionPlanPayload
from app.services import action_plan_constraints, action_plan_planner as planner, action_plan_service, action_plan_usefulness
from app.services.action_plan_constraints import PROMPT_EXCLUDE, rules
from app.services.action_plan_directives import CareDirective
from app.services.action_plan_factors import shap_drivers
from app.services.action_plan_fallback_service import compose_template_items, generate_fallback_plan
from app.services.action_plan_quality import allowed_numbers, review_against_constraints
from tests.conftest import DEFAULT_INPUT, DEFAULT_TOP_FACTORS, PREFS, make_assessment, shap_factor

HIGH_INPUT = {
    "systolic_bp": 150, "diastolic_bp": 95, "smoking_status": "yes", "activity_level": "low", "weight": 95, "height_cm": 168,
    "cholesterol_category": "above_normal", "glucose_category": "above_normal", "alcohol_intake": "yes",
}
HIGH_SHAP = [shap_factor("ap_hi", "Blood Pressure", 0.35), shap_factor("cholesterol", "Cholesterol", 0.25),
             shap_factor("smoke", "Smoking status", 0.2), shap_factor("gluc", "Glucose", 0.1),
             shap_factor("active", "Physical activity", 0.05), shap_factor("alco", "Alcohol", 0.05)]
VERY_HIGH_BP_INPUT = {**DEFAULT_INPUT, "systolic_bp": 186, "diastolic_bp": 112}
LOW_INPUT = {"systolic_bp": 118, "diastolic_bp": 76, "smoking_status": "no", "activity_level": "high", "weight": 62, "height_cm": 168}
ALL_BARRIERS = ["busy", "low_energy", "cost", "forgetful", "motivation"]
EXCERPT = "Aim for 150 minutes of moderate activity a week and less than 5 g of salt a day."
WALK = re.compile(r"\bwalk(s|ing)?\b(?!-in)", re.IGNORECASE)


def no_search(queries, per_query, source_ids):
    return {label: [] for label in queries}


def fixed_search(queries, per_query, source_ids):
    return {label: [{"id": "c1", "content": EXCERPT, "source_name": "Malaysian Hypertension CPG 2018", "page": 40, "topic": "4.4"}]
            for label in queries}


def setup(assessment=None, assessment_input=None, prefs=None, directive=None):
    """(assessment, input, preferences, constraints) built the same way generate_action_plan builds them."""
    assessment = assessment or make_assessment(top_factors=DEFAULT_TOP_FACTORS)
    assessment_input = action_plan_service._with_doctor_follow_up(dict(assessment_input or DEFAULT_INPUT), directive)
    preferences = {**PREFS, **(prefs or {})}
    constraints = action_plan_service._constraints_for(assessment, assessment_input, preferences, directive)
    return assessment, assessment_input, preferences, constraints


def plan(*args, carried=None, search=no_search, **kwargs):
    assessment, assessment_input, preferences, constraints = setup(*args, **kwargs)
    return planner.plan_items(assessment, assessment_input, preferences, constraints, carried, search)


def doctor_item(title: str, pillar: str, factor_key: str = "general") -> dict:
    return {
        "title": title, "priority": "high", "factor": "Doctor", "difficulty": "easy", "reason": "From your doctor.",
        "timeframe": "Every week", "specific_examples": ["As agreed"], "next_step": "Do it as agreed.", "barrier_plan": "",
        "measure": "Done", "status": "not_started", "factor_key": factor_key, "pillar": pillar, "target": title,
        "sessions_per_week": 1, "suggested_days": ["saturday"], "helps_with": [], "guideline_sources": [],
        "source": "doctor", "locked": True,
    }


# ---------- 1. merged drivers ----------


def test_high_risk_plan_covers_all_six_drivers_within_the_cap():
    assessment = make_assessment("high", HIGH_SHAP)
    items = plan(assessment, HIGH_INPUT)
    covered = {key for item in items for key in item.covered_keys}
    assert set(shap_drivers(assessment)) <= covered and len(shap_drivers(assessment)) == 6
    assert len(items) <= rules()["plan"]["max_items"]
    assert all(len(item.also_covers) <= planner.MAX_ALSO_COVERS for item in items)
    merged = [item for item in items if item.also_covers]
    assert merged and all(item.ai_writable and item.factor_key not in planner.NOT_MERGE_TARGETS for item in merged)


def test_merged_driver_stays_in_one_of_its_pillars_and_brings_its_personal_terms():
    items = plan(make_assessment("high", HIGH_SHAP), HIGH_INPUT)
    for item in items:
        for driver in item.also_covers:
            assert item.pillar in planner.allowed_pillars(driver)
    diet = next(item for item in items if "glucose" in item.covered_keys)
    assert {"150/95", "above normal", "high cholesterol", "high blood sugar"} <= set(diet.personal_terms)


def test_drivers_the_patient_does_not_have_are_not_merged():
    # SHAP says cholesterol raises the estimate, but no cholesterol value is flagged.
    assessment = make_assessment(top_factors=[*DEFAULT_TOP_FACTORS, shap_factor("cholesterol", "Cholesterol", 0.05)])
    items = plan(assessment)
    assert not any("cholesterol" in item.covered_keys for item in items)


# ---------- 2. start small ----------


def test_start_small_gives_three_items():
    items = plan(prefs={"readiness": "start_small"})
    assert len(items) == 3
    assert sorted(item.pillar for item in items) == ["diet", "exercise", "habits"]
    assert [item.slot_id for item in items] == ["slot_1", "slot_2", "slot_3"]


# ---------- 3. exercise off ----------


@pytest.mark.parametrize("case", ["very_high_bp", "doctor_no_exercise"])
def test_exercise_off_has_no_exercise_items_and_no_walking(case):
    if case == "very_high_bp":
        items = plan(assessment_input=VERY_HIGH_BP_INPUT)
        assert items[0].factor_key == "bp_urgent" and not items[0].ai_writable
    else:
        items = plan(directive=CareDirective(exercise_clearance="none"))
    assert all(item.pillar != "exercise" for item in items)
    smoking = next(item for item in items if item.factor_key == "smoking")
    assert not any(WALK.search(example) for example in smoking.template["specific_examples"])
    for item in items:
        for text in [*item.template.get("specific_examples", []), item.template.get("next_step", ""), item.target_size]:
            assert not WALK.search(text), (item.factor_key, text)


def test_exercise_off_check_now_reads_the_examples():
    _, _, _, constraints = setup(assessment_input=VERY_HIGH_BP_INPUT)
    item = {"title": "Quit", "pillar": "habits", "factor_key": "smoking", "target": "Delay a cigarette", "next_step": "Delay one.",
            "specific_examples": ["Swap one trigger for a short walk"], "helps_with": []}
    codes = [issue.code for issue in review_against_constraints(item, constraints, rules())]
    assert "exercise_not_allowed" in codes


# ---------- 4. doctor include / exclude ----------


def test_doctor_include_and_exclude():
    directive = CareDirective(topics_include=["weight", "sleep"], topics_exclude=["alcohol"])
    items = plan(make_assessment("moderate", HIGH_SHAP), HIGH_INPUT, directive=directive)
    keys = {key for item in items for key in item.covered_keys}
    assert {"weight", "sleep"} <= keys
    assert "alcohol" not in keys


# ---------- 5. locked doctor items ----------


def test_locked_doctor_item_is_kept_and_not_writable():
    carried = [doctor_item("Saturday BP check", "habits", "blood_pressure")]
    items = plan(carried=carried)
    locked = [item for item in items if item.locked]
    assert len(locked) == 1
    assert locked[0].template["title"] == "Saturday BP check" and not locked[0].ai_writable
    assert locked[0].barrier is None and not locked[0].also_covers and not locked[0].excerpts


# ---------- 6. barriers and techniques ----------


def test_every_barrier_gets_an_item_and_a_technique():
    items = plan(make_assessment("high", HIGH_SHAP), HIGH_INPUT, prefs={"main_barriers": ALL_BARRIERS})
    assigned = [barrier for item in items for barrier in item.barriers]
    assert sorted(assigned) == sorted(ALL_BARRIERS)
    for item in items:
        if item.barrier:
            assert item.ai_writable and "(BCT " in item.technique_hint
    # Fewest best pillars first: cost (diet, exercise) takes the only diet item before low_energy (3 pillars) can.
    by_barrier = {barrier: item for item in items for barrier in item.barriers}
    assert by_barrier["cost"].pillar == "diet" and by_barrier["low_energy"].pillar != "diet"


def test_a_barrier_goes_to_its_best_pillar_when_an_item_is_free():
    items = plan(prefs={"main_barriers": ["busy", "cost", "forgetful"]})
    by_barrier = {barrier: item for item in items for barrier in item.barriers}
    for barrier in ("busy", "cost", "forgetful"):
        assert by_barrier[barrier].pillar == rules()["barriers"][barrier]["best_pillars"][0]


def test_more_barriers_than_writable_items_still_covers_each():
    items = plan(prefs={"readiness": "start_small", "main_barriers": ALL_BARRIERS})
    assert sorted(barrier for item in items for barrier in item.barriers) == sorted(ALL_BARRIERS)
    assert any(item.extra_barriers for item in items)
    assert all("(BCT " in entry["technique_hint"] for item in items for entry in item.extra_barriers)


def test_barrier_rules_have_techniques_and_best_pillars():
    for key in ALL_BARRIERS:
        barrier = rules()["barriers"][key]
        assert barrier["keywords"] and barrier["best_pillars"]
        assert set(barrier["best_pillars"]) <= {"exercise", "diet", "habits"}
        assert all(re.fullmatch(r"\d+\.\d+", technique["bct"]) and technique["name"] and technique["hint"]
                   for technique in barrier["techniques"])


def test_constraints_expose_techniques_but_the_legacy_prompt_does_not():
    _, _, _, constraints = setup(prefs={"main_barriers": ["forgetful"]})
    tactic = constraints.barriers[0]
    assert tactic.best_pillars[0] == "habits" and tactic.techniques[0].bct == "7.1"
    prompt_view = constraints.model_dump(exclude=PROMPT_EXCLUDE)
    assert set(prompt_view["barriers"][0]) == {"barrier", "tactic", "keywords"}
    assert action_plan_constraints.BarrierTactic(barrier="busy", tactic="t", keywords=[]).techniques == []


# ---------- 7. excerpts and numbers ----------


def test_each_writable_item_gets_its_own_excerpts_and_numbers():
    calls = []

    def search(queries, per_query, source_ids):
        calls.append(queries)
        return fixed_search(queries, per_query, source_ids)

    assessment, assessment_input, preferences, constraints = setup()
    items = planner.plan_items(assessment, assessment_input, preferences, constraints, None, search)
    assert len(calls) == 1 and set(calls[0]) == {item.slot_id for item in items if item.ai_writable}
    assert all(item.excerpts[0]["ref"] == "G1" for item in items if item.ai_writable)  # same passage, same ref

    factors = planner.factors_by_key(assessment, assessment_input, preferences, constraints)
    for item in items:
        sources = [EXCERPT, item.target_size, str(item.sessions_per_week), *item.personal_terms]
        sources += [factors[key].detail for key in item.covered_keys if key in factors]
        sources += ["within two months"] if planner.BP_KEYS & set(item.covered_keys) else []
        sources += [item.template.get(field) or "" for field in planner.TEMPLATE_TEXT_FIELDS] + list(item.template["specific_examples"])
        if item.pillar == "diet":
            swaps = planner.select_food_swaps(item.covered_keys, [], limit=8)
            sources += [f"{swap['instead_of']} {swap['try']}" for swap in swaps]
        if item.pillar == "exercise":
            exercise = constraints.exercise
            sources += [exercise.max_minutes_per_session, exercise.max_sessions_per_week, exercise.weekly_target_minutes]
        assert item.numbers_allowed <= allowed_numbers(*sources), item.factor_key
        assert all(0 <= float(number) <= 1000 for number in item.numbers_allowed)

    bp_habit = next(item for item in items if item.factor_key == "blood_pressure" and item.pillar == "habits")
    smoking = next(item for item in items if item.factor_key == "smoking")
    exercise = next(item for item in items if item.pillar == "exercise")
    assert {"145", "92"} <= bp_habit.numbers_allowed and "145" not in smoking.numbers_allowed
    assert str(constraints.exercise.max_minutes_per_session) in exercise.numbers_allowed
    assert "2018" not in smoking.numbers_allowed  # not every number in the guideline corpus


def test_default_search_is_the_cached_guideline_retrieval(monkeypatch):
    seen = []
    monkeypatch.setattr(planner.action_plan_ai_service, "_search_guidelines", lambda q, n, ids: seen.append(q) or no_search(q, n, ids))
    assessment, assessment_input, preferences, constraints = setup()
    planner.plan_items(assessment, assessment_input, preferences, constraints)
    assert len(seen) == 1


# ---------- 8. nothing for the AI to write ----------


def test_plan_with_only_locked_items_has_nothing_writable():
    carried = [doctor_item("Doctor walk", "exercise"), doctor_item("Doctor meal", "diet"), doctor_item("Doctor habit", "habits")]
    calls = []
    items = plan(make_assessment("low", []), LOW_INPUT, prefs={"readiness": "start_small", "main_barriers": ["busy"]},
                 carried=carried, search=lambda q, n, ids: calls.append(q) or {})
    assert len(items) == 3 and all(item.locked and not item.ai_writable for item in items)
    assert not calls and all(not item.excerpts and not item.numbers_allowed and item.barrier is None for item in items)


def test_safety_and_medicine_items_are_not_writable():
    items = plan(make_assessment("high", HIGH_SHAP), HIGH_INPUT, prefs={"takes_prescribed_medicine": True})
    fixed = {item.factor_key: item.ai_writable for item in items if item.factor_key in ("medicine_adherence", "activity_safety")}
    if v2_enabled():
        assert fixed == {"medicine_adherence": False}
        assert any("Ask your doctor which activities are safe for you" in i.template["specific_examples"] for i in items)
        assert any(i.factor_key == "smoking" for i in items)
    else:
        assert fixed == {"medicine_adherence": False, "activity_safety": False}
    assert all(item.ai_writable for item in items if item.factor_key not in fixed)


def test_ai_share_uses_the_same_writable_rule():
    items = [{"source": "ai", "factor_key": "smoking"}, {"source": "template", "factor_key": "bp_urgent"},
             {"source": "template", "factor_key": "activity_safety"}, {"source": "template", "factor_key": "weight"}]
    share = action_plan_usefulness.ai_share(items)
    assert share["ai_writable_items"] == 2 and share["share_of_writable"] == 0.5


# ---------- 9. one selection path; the safety net changes nothing ----------


SCENARIOS = {
    "default": {},
    "high_risk": {"assessment": make_assessment("high", HIGH_SHAP), "assessment_input": HIGH_INPUT, "prefs": {"main_barriers": ALL_BARRIERS}},
    "start_small": {"prefs": {"readiness": "start_small"}},
    "very_high_bp": {"assessment_input": VERY_HIGH_BP_INPUT},
    "medicine": {"assessment": make_assessment("high", HIGH_SHAP), "assessment_input": HIGH_INPUT, "prefs": {"takes_prescribed_medicine": True}},
    "include_exclude": {"assessment": make_assessment("moderate", HIGH_SHAP), "assessment_input": HIGH_INPUT,
                        "directive": CareDirective(topics_include=["weight", "sleep"], topics_exclude=["alcohol"])},
    "food_limits": {"directive": CareDirective(foods_to_avoid=["kicap", "sambal", "teh tarik"], clinical_diet_tags=["high_potassium"])},
}


@pytest.mark.parametrize("name", list(SCENARIOS))
@pytest.mark.parametrize("with_locked", [False, True])
def test_template_items_match_the_fallback_plan_and_normalising_changes_nothing(name, with_locked):
    assessment, assessment_input, preferences, constraints = setup(**SCENARIOS[name])
    carried = [doctor_item("Saturday BP check", "habits", "blood_pressure")] if with_locked else None
    if v2_enabled() and with_locked and name == "start_small":
        with pytest.raises(action_plan_service.ActionPlanConflict):
            generate_fallback_plan(assessment, assessment_input, preferences, constraints, carried)
        return
    fallback = generate_fallback_plan(assessment, assessment_input, preferences, constraints, carried)
    composed = compose_template_items(assessment, assessment_input, preferences, constraints, carried)
    assert [item.model_dump() for item in fallback.items] == [
        item.model_dump() for item in ActionPlanPayload(title="t", summary="s", disclaimer="d", items=composed).items
    ]
    items = planner.plan_items(assessment, assessment_input, preferences, constraints, carried, no_search)
    assert [item.template for item in items] == composed

    again = action_plan_service._normalise_plan(fallback, assessment, assessment_input, preferences, constraints, carried)
    assert again.model_dump() == fallback.model_dump()


# ---------- template value fixes ----------


def test_templates_quote_the_patients_own_value():
    assessment, assessment_input, preferences, constraints = setup(make_assessment("high", HIGH_SHAP), HIGH_INPUT)
    items = {(item["factor_key"], item["pillar"]): item for item in compose_template_items(assessment, assessment_input, preferences, constraints)}
    assert "150/95" in items[("blood_pressure", "habits")]["reason"]
    assert "low physical activity" in items[("activity", "exercise")]["reason"]  # the light-only version too
    screening = setup(prefs={"screening": {"chest_pain": True}})
    weight = next(item for item in compose_template_items(*screening) if item["factor_key"] == "weight" and item["pillar"] == "exercise")
    assert "31.8" in weight["reason"] and "easy" in weight["title"].lower()
