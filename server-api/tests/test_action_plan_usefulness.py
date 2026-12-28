"""Usefulness checks (score only): item checks, plan measures, personal terms and the prompt's word limits.

Fictional values only; no database and no OpenAI calls (see conftest).
"""

import json

import pytest

from app.services import action_plan_ai_service, action_plan_usefulness as usefulness
from app.services.action_plan_factors import flagged_factors, personal_terms
from tests.conftest import DEFAULT_INPUT, generate, make_assessment, shap_factor


def item(**fields) -> dict:
    base = {
        "title": "Swap one sweet drink",
        "factor": "Blood pressure",
        "factor_key": "blood_pressure",
        "pillar": "diet",
        "source": "ai",
        "locked": False,
        "reason": "Your reading of 145/92 is above the level where less salt helps.",
        "timeframe": "This week",
        "specific_examples": ["Ask for less kuah", "Kicap on the side"],
        "next_step": "Ask for less kuah at lunch tomorrow.",
        "barrier_plan": "On busy days, order the same dish with less kuah.",
        "measure": "Log meals with less kuah",
        "target": "Less kuah at lunch",
        "helps_with": ["busy"],
    }
    return {**base, **fields}


BP_TERMS = ["145/92", "145"]


# ---------- personal terms ----------


def test_personal_terms_use_the_patients_own_values():
    assessment = make_assessment(risk_category="high")
    assessment["risk_score"] = 0.78
    assert personal_terms("blood_pressure", assessment, {"systolic_bp": 145, "diastolic_bp": 92}) == ["145/92", "145"]
    assert "78%" in personal_terms("high_risk", assessment, {})
    weight = personal_terms("weight", assessment, {"weight": 92, "height_cm": 170})
    assert "31.8" in weight and "bmi 32" in weight and "obese" in weight
    assert "smoker" in personal_terms("smoking", assessment, {"smoking_status": "yes"})


def test_personal_terms_are_empty_when_the_value_is_unknown():
    assessment = make_assessment()
    assert personal_terms("blood_pressure", assessment, {}) == []
    assert personal_terms("smoking", assessment, {"smoking_status": "no"}) == []
    assert personal_terms("cholesterol", assessment, {}) == []
    assert personal_terms("general", assessment, DEFAULT_INPUT) == []


def test_flagged_factors_carry_their_personal_terms():
    factors = {factor.key: factor for factor in flagged_factors(make_assessment(), DEFAULT_INPUT)}
    assert factors["blood_pressure"].personal_terms == ("145/92", "145")
    assert "smoker" in factors["smoking"].personal_terms


# ---------- no_personal_value ----------


def test_personal_value_passes_when_the_reason_quotes_the_reading():
    assert usefulness.check_personal_value(item(), BP_TERMS) == ("pass", None)
    spaced = item(reason="A reading of 145 / 92 is high.")
    assert usefulness.check_personal_value(spaced, BP_TERMS)[0] == "pass"


def test_personal_value_fails_for_a_generic_reason():
    result, detail = usefulness.check_personal_value(item(reason="Less salt is good for the heart."), BP_TERMS)
    assert result == "fail" and "Less salt" not in detail


def test_personal_value_is_not_applicable_without_terms():
    assert usefulness.check_personal_value(item(reason="Anything."), []) == ("not_applicable", None)


MEASURED_INPUT = {"systolic_bp": 145, "diastolic_bp": 92, "weight": 92, "height_cm": 170, "total_cholesterol": 240}  # BMI 31.8, 6.2 mmol/L


@pytest.mark.parametrize("factor_key, reason, expected", [
    ("weight", "Your estimated BMI is about 32.", "pass"), ("weight", "Your BMI was 31.8.", "pass"), ("weight", "Your BMI is 32.", "pass"),
    ("weight", "Estimated BMI about 31.8 kg/m2 from reported height and weight.", "pass"), ("weight", "Your weight of 92 kg matters.", "pass"),
    ("weight", "Your BMI is 35.", "fail"), ("weight", "Walk for 32 minutes.", "fail"), ("weight", "Your weight is 32 kg.", "fail"),
    ("weight", "Your BMI is 92.", "fail"), ("weight", "A BMI of 32 is a general example.", "fail"),
    ("weight", "A BMI of 32 is high. Your meals matter.", "fail"), ("weight", "Your weight is above a healthy weight.", "pass"),
    ("blood_pressure", "Your reading was 145/92 mmHg.", "pass"), ("blood_pressure", "Your systolic reading is 145.", "pass"),
    ("blood_pressure", "Your reading was 140/90.", "fail"), ("blood_pressure", "Walk 145 steps.", "fail"),
    ("blood_pressure", "Your plan has 145 steps for blood pressure.", "fail"),
    ("cholesterol", "Your cholesterol is 6.2 mmol/L.", "pass"), ("cholesterol", "Your total cholesterol was 6.2.", "pass"),
    ("cholesterol", "Your cholesterol is 5.2 mmol/L.", "fail"), ("cholesterol", "Your cholesterol is 6.2 mg/dL.", "fail"),
    ("cholesterol", "Your cholesterol is 240 mg/dL.", "fail"), ("cholesterol", "Eat 6.2 grams of oats.", "fail"),
    ("high_risk", "Your estimated risk is about 24%.", "pass"), ("high_risk", "An estimated 24% of people smoke.", "fail"),
])
def test_only_the_patients_own_measurement_counts(factor_key, reason, expected):
    terms = personal_terms(factor_key, {"risk_score": 0.24}, MEASURED_INPUT)
    assert usefulness.check_personal_value(item(factor_key=factor_key, reason=reason), terms)[0] == expected


def test_the_terms_sent_to_the_slot_writer():
    assert personal_terms("weight", {}, MEASURED_INPUT) == [
        "31.8", "bmi 32", "bmi of 32", "bmi about 32", "92 kg", "92kg", "overweight", "obese", "obesity", "above a healthy weight"]
    assert personal_terms("cholesterol", {}, MEASURED_INPUT) == ["6.2", "high cholesterol", "raised cholesterol"]


def test_a_number_inside_another_number_does_not_count():
    assert usefulness.check_personal_value(item(reason="Aim for 1450 mg or less."), ["145"])[0] == "fail"


# ---------- no_local_food ----------


def test_local_food_passes_when_a_malaysian_food_is_named():
    assert usefulness.check_local_food(item(next_step="Swap teh tarik for teh-o kosong.", specific_examples=[]))[0] == "pass"


def test_local_food_includes_dishes_from_the_food_swap_list():
    assert "bubble tea" not in usefulness.config()["local_foods"]
    assert "bubble tea" in usefulness.swap_dish_names()
    assert usefulness.check_local_food(item(next_step="Order a smaller bubble tea.", specific_examples=[], title="t", target="t"))[0] == "pass"


def test_local_food_fails_for_a_diet_item_with_no_local_food():
    plain = item(title="Eat less salt", next_step="Use less salt when cooking.", target="Less salt", specific_examples=["Read labels"])
    assert usefulness.check_local_food(plain)[0] == "fail"


def test_local_food_is_not_applicable_outside_diet_or_for_clinical_restrictions():
    assert usefulness.check_local_food(item(pillar="exercise"))[0] == "not_applicable"
    assert usefulness.check_local_food(item(factor_key="fluid_restriction", next_step="Keep to your fluid limit."))[0] == "not_applicable"
    doctor_food = item(factor="Doctor's food advice", factor_key="general", next_step="List the foods to limit.", specific_examples=[])
    assert usefulness.check_local_food(doctor_food)[0] == "not_applicable"


# ---------- vague ----------


def test_vague_passes_for_specific_text():
    assert usefulness.check_vague(item()) == ("pass", None)


def test_vague_fails_and_reports_only_the_phrase():
    result, detail = usefulness.check_vague(item(next_step="Try to eat healthy and be more active this week."))
    assert result == "fail"
    assert detail == 'uses "be more active", "eat healthy"'


def test_vague_checks_examples_and_target_too():
    assert usefulness.check_vague(item(specific_examples=["Exercise more"]))[0] == "fail"
    assert usefulness.check_vague(item(target="Eat healthy"))[0] == "fail"


# ---------- too_long ----------


def test_too_long_passes_within_the_limits():
    assert usefulness.check_too_long(item()) == ("pass", None)


def test_too_long_fails_and_names_the_field():
    limit = usefulness.word_limits()["next_step"]
    result, detail = usefulness.check_too_long(item(next_step=" ".join(["word"] * (limit + 1))))
    assert result == "fail" and detail == f"over the word limit: next_step ({limit + 1}>{limit})"


def test_too_long_applies_the_limit_to_each_example():
    limit = usefulness.word_limits()["specific_examples"]
    result, detail = usefulness.check_too_long(item(specific_examples=["ok", " ".join(["w"] * (limit + 1))]))
    assert result == "fail" and "specific_examples[1]" in detail


def test_too_long_reads_the_saved_goal_target():
    limit = usefulness.word_limits()["target"]
    saved = item(target=None, goal={"target": " ".join(["w"] * (limit + 1)), "sessions_per_week": 3})
    assert usefulness.check_too_long(saved)[0] == "fail"


# ---------- goal_mismatch ----------


def test_goal_mismatch_passes_for_a_preparation_step_for_the_same_activity():
    walking = item(pillar="exercise", target="10-minute walk", next_step="Put your walking shoes by the door tonight.")
    assert usefulness.check_goal_mismatch(walking) == ("pass", None)


def test_goal_mismatch_passes_for_a_neutral_step():
    walking = item(pillar="exercise", target="10-minute walk", next_step="Set a phone reminder for 6 pm.")
    assert usefulness.check_goal_mismatch(walking)[0] == "pass"


def test_goal_mismatch_fails_when_the_step_is_about_something_else():
    result, detail = usefulness.check_goal_mismatch(item(pillar="exercise", target="10-minute brisk walk", next_step="Swap teh tarik for plain water."))
    assert result == "fail" and detail == "goal is about aerobic, first step about drinks"


def test_goal_mismatch_is_not_applicable_when_the_goal_names_no_activity():
    assert usefulness.check_goal_mismatch(item(target="Do it 3 times")) == ("not_applicable", None)


# ---------- whole item ----------


def test_doctor_items_are_not_scored():
    result = usefulness.score_item(item(source="doctor", locked=True, reason="Eat healthy."), BP_TERMS)
    assert set(result["checks"].values()) == {"not_applicable"}


# ---------- plan measures ----------


def assessment_with_drivers() -> dict:
    return make_assessment(top_factors=[
        shap_factor("ap_hi", "Blood Pressure", 0.4), shap_factor("smoke", "Smoking", 0.3), shap_factor("gluc", "Glucose", 0.2),
        shap_factor("age_years", "Age", 0.1),
    ])


def test_driver_coverage_counts_also_covers():
    items = [item(), item(factor_key="smoking", pillar="habits")]
    assert usefulness.driver_coverage(items, assessment_with_drivers()) == {"covered": 2, "total": 3, "rate": 0.667, "missing": ["glucose"]}
    items[0]["also_covers"] = ["glucose"]
    assert usefulness.driver_coverage(items, assessment_with_drivers())["rate"] == 1.0


def test_driver_coverage_without_an_explanation_has_no_rate():
    assert usefulness.driver_coverage([item()], make_assessment())["rate"] is None


def test_barrier_coverage():
    items = [item(helps_with=["busy"]), item(helps_with=[])]
    result = usefulness.barrier_coverage(items, {"main_barriers": ["busy", "cost"]})
    assert result == {"covered": 1, "total": 2, "rate": 0.5, "missing": ["cost"]}
    assert usefulness.barrier_coverage(items, {"main_barriers": []})["rate"] is None


def test_pillar_coverage_leaves_out_a_closed_exercise_pillar():
    items = [item(pillar="diet"), item(pillar="habits")]
    assert usefulness.pillar_coverage(items, {"exercise": {"allowed": True}})["missing"] == ["exercise"]
    closed = usefulness.pillar_coverage(items, {"exercise": {"allowed": False}})
    assert closed == {"covered": 2, "total": 2, "rate": 1.0, "missing": []}


def test_ai_share_over_all_and_over_writable_items():
    items = [
        item(source="ai"), item(source="ai"), item(source="template"),
        item(source="template", template_id="medicine_adherence"), item(source="doctor", locked=True),
    ]
    share = usefulness.ai_share(items)
    assert share["ai_items"] == 2 and share["items"] == 5 and share["share"] == 0.4
    assert share["ai_writable_items"] == 3 and share["share_of_writable"] == 0.667


def test_score_plan_counts_and_holds_no_item_text():
    items = [item(), item(source="template", pillar="habits", factor_key="smoking", reason="Smoking harms your heart.",
                          target="Plan a quit date", next_step="Call a quit service.", specific_examples=[])]
    inputs = {"systolic_bp": 145, "diastolic_bp": 92, "smoking_status": "yes"}
    result = usefulness.score_plan(items, assessment_with_drivers(), inputs, {"main_barriers": ["busy"]}, {"exercise": {"allowed": True}})
    assert result["summary"]["no_personal_value"] == {"pass": 2, "fail": 0, "not_applicable": 0}
    assert result["ai_summary"]["no_local_food"] == {"pass": 1, "fail": 0, "not_applicable": 0}
    assert result["driver_coverage"]["covered"] == 2 and result["pillar_coverage"]["missing"] == ["exercise"]
    text = json.dumps(result)
    for words in ("Ask for less kuah", "145/92", "Smoking harms", "quit service"):
        assert words not in text


# ---------- prompt and service wiring ----------


def test_slots_prompt_length_rules_come_from_the_same_limits(monkeypatch):
    limits = usefulness.word_limits()
    prompt = action_plan_ai_service._system_prompt_slots()
    assert f"- title: at most {limits['title']} words." in prompt
    assert f"- next_step: at most {limits['next_step']} words." in prompt
    assert f"each at most {limits['specific_examples']} words" in prompt
    monkeypatch.setattr(action_plan_ai_service, "word_limits", lambda: {**limits, "title": 9, "barrier_plan": 40})
    changed = action_plan_ai_service._system_prompt_slots()
    assert "- title: at most 9 words." in changed and "barrier_plan: at most 40 words" in changed


def test_legacy_prompt_keeps_its_original_limits(monkeypatch):
    prompt = action_plan_ai_service._system_prompt()
    assert "- title: at most 6 words. summary: one sentence, at most 20 words." in prompt
    assert "No more than 8 words" in prompt
    monkeypatch.setattr(action_plan_ai_service, "word_limits", lambda: {"title": 99})
    assert action_plan_ai_service._system_prompt() == prompt


def test_generated_plan_stores_usefulness_and_token_counts(client, patient):
    plan = generate(client)
    result = plan["quality"]["usefulness"]
    assert set(result["summary"]) == set(usefulness.CHECKS)
    assert len(result["items"]) == len(plan["items"])
    assert result["ai_share"]["ai_items"] == 0  # no AI in tests: vetted templates
    assert result["pillar_coverage"]["rate"] == 1.0
    usage = plan["generation_metadata"]["ai_usage"]
    assert usage["calls"] == 0 and usage["input_tokens"] == 0


def test_vague_ignores_a_phrase_inside_an_allowed_context():
    question = item(specific_examples=["Ask when it is safe to be more active"], next_step="Ask how often to be active.")
    assert usefulness.check_vague(question) == ("pass", None)
    assert usefulness.check_vague(item(next_step="Be more active every day."))[0] == "fail"
