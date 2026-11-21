import pytest

from app.services.action_plan_constraints import build_constraints
from app.services.action_plan_quality import allowed_numbers, describe, review_item, strip_refs
from tests.conftest import make_assessment

NUMBERS = allowed_numbers("at least 150 minutes of moderate activity; fewer than two drinks; 140/90 mmHg", {"systolic_bp": 145})


def constraints(**overrides):
    prefs = {"time_per_day": "5-10", "main_barriers": ["busy"], "readiness": "start_small", "diets": []}
    prefs.update(overrides.pop("prefs", {}))
    assessment = overrides.pop("assessment", make_assessment())
    inputs = overrides.pop("inputs", {"systolic_bp": 130, "diastolic_bp": 80})
    return build_constraints(assessment, inputs, [], prefs)


def item(pillar="exercise", **fields):
    base = {"title": "Walk", "reason": "ok", "next_step": "Walk", "target": "10-minute walk", "measure": "walks",
            "barrier_plan": "b", "timeframe": "This week", "specific_examples": [],
            "pillar": pillar, "sessions_per_week": 3}
    return {**base, **fields}


def codes(issues):
    return {issue.code for issue in issues}


# ---------- Core safety checks (no constraints) ----------

def test_clean_item_passes():
    assert review_item(item(reason="Your reading of 145 mmHg is above 140/90 mmHg."), NUMBERS) == []


def test_refs_are_stripped_tidily():
    cleaned, changed = strip_refs(item(reason="Salt raises BP (G1). See G2.", specific_examples=["Less kuah [G3]"]))
    assert changed and cleaned["reason"] == "Salt raises BP. See." and cleaned["specific_examples"] == ["Less kuah"]


@pytest.mark.parametrize("text", ["Talk to your doctor about statins", "Take 10 mg aspirin daily", "Try fish oil supplements"])
def test_medication_and_doses_are_rejected(text):
    assert "medication" in codes(review_item(item(next_step=text), NUMBERS))


@pytest.mark.parametrize("text", ["Because you have hypertension, walk.", "You are diabetic, so cut sugar.", "If you were diagnosed with heart disease"])
def test_diagnosis_wording_is_rejected(text):
    assert "diagnosis" in codes(review_item(item(reason=text), NUMBERS))


def test_safe_negations_pass():
    text = "This is a screening estimate, not a diagnosis."
    assert review_item(item(reason=text), NUMBERS) == []


def test_ai_text_about_taking_medicines_is_rejected_but_the_fixed_template_is_allowed():
    text = "Take your medicines as your doctor prescribed; don't stop them without asking your doctor."
    assert "medication" in codes(review_item(item(next_step=text), NUMBERS))
    assert review_item(item(next_step=text, template_id="medicine_adherence"), NUMBERS) == []
    # The allow-list only covers that one template id, and only the medication check.
    assert "medication" in codes(review_item(item(next_step=text, template_id="other"), NUMBERS))
    assert "diagnosis" in codes(review_item(item(next_step=text, reason="You have hypertension.", template_id="medicine_adherence"), NUMBERS))


def test_unsupported_figures_are_rejected():
    issues = review_item(item(next_step="Keep salt under 5 g and lose 4 kg", reason="Aim for 120/80 mmHg"), NUMBERS)
    assert len([issue for issue in issues if issue.code == "unsupported_figure"]) == 3


# ---------- Constraint checks ----------

@pytest.mark.parametrize("text", ["Keep your heart rate at 120", "Aim for 110 bpm", "Exercise at 60% of max"])
def test_heart_rate_targets_are_rejected_in_any_pillar(text):
    assert "heart_rate" in codes(review_item(item("habits", reason=text), NUMBERS, constraints()))


def test_session_cap_applies_to_exercise_only():
    c = constraints()  # start_small -> max 3 sessions
    assert "session_cap" in codes(review_item(item(sessions_per_week=5), NUMBERS, c))
    assert "session_cap" not in codes(review_item(item("habits", sessions_per_week=5), NUMBERS, c))


@pytest.mark.parametrize(("text", "over"), [
    ("20-minute brisk walk", True),
    ("Walk for 15 to 25 minutes", True),
    ("10-minute walk", False),
    ("Build up to 150 minutes a week", False),  # weekly totals are fine
])
def test_minute_cap_in_session_fields(text, over):
    issues = review_item(item(next_step=text), NUMBERS, constraints())  # 5-10 -> max 10 minutes
    assert ("minute_cap" in codes(issues)) is over


def test_restricted_exercise_allows_only_light_activity():
    restricted = constraints(assessment=make_assessment(risk_category="high"))
    assert "restricted_exercise" in codes(review_item(item(target="10-minute brisk walk"), NUMBERS, restricted))
    assert "restricted_exercise" in codes(review_item(item(specific_examples=["Jogging in the park"]), NUMBERS, restricted))
    assert review_item(item(target="10-minute easy walk"), NUMBERS, restricted) == []
    # Not restricted: brisk is fine.
    assert "restricted_exercise" not in codes(review_item(item(target="10-minute brisk walk"), NUMBERS, constraints()))


@pytest.mark.parametrize(("diets", "text", "forbidden"), [
    (["vegetarian"], "Grilled chicken instead of fried", True),
    (["vegetarian"], "Less ikan bilis in nasi lemak", True),
    (["vegetarian"], "Tofu, tempeh or dhal", False),
    (["halal"], "Cook with ARAK", True),
    (["halal"], "A hamburger with grilled chicken", False),  # "ham" only as a whole word
    ([], "Grilled chicken instead of fried", False),
])
def test_forbidden_diet_terms(diets, text, forbidden):
    issues = review_item(item("diet", specific_examples=[text]), NUMBERS, constraints(prefs={"diets": diets}))
    assert ("forbidden_food" in codes(issues)) is forbidden


def test_forbidden_terms_only_checked_in_diet_items():
    # A halal user who drinks is still told to cut alcohol (a habits item).
    issues = review_item(item("habits", title="Two alcohol-free days"), NUMBERS, constraints(prefs={"diets": ["halal"]}))
    assert "forbidden_food" not in codes(issues)


def test_describe_is_readable_feedback():
    issues = review_item(item(target="20-minute walk", sessions_per_week=7), NUMBERS, constraints())
    text = " ".join(describe(issues))
    assert "session_cap" in text and "minute_cap" in text
