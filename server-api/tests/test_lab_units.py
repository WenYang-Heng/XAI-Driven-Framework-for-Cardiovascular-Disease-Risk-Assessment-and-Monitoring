"""Cholesterol and blood sugar are shown in mmol/L everywhere; inside, they stay in the mg/dL the models were trained on."""

import re
from pathlib import Path

import pytest

from app.models import PatientAssessmentRequest
from app.services import action_plan_factors, chatbot_lookups, chatbot_records, score_card, simulator
from app.services.action_plan_service import _decorate
from app.services.chatbot_what_if import parse, to_scenario
from app.services.chatbot_what_if_view import CHIP_LEVER, _unchanged_reason, score_line_chips
from app.services.lab_units import cholesterol_mmol, cholesterol_text, glucose_text, in_mmol
from app.services.patient_targets import CARD_CUT_OFFS

APP = Path(__file__).resolve().parents[1] / "app"


def baseline(**change) -> PatientAssessmentRequest:
    return PatientAssessmentRequest(**{
        "user_id": "11111111-1111-4111-8111-111111111111", "age": 55, "sex": "male", "height_cm": 170, "weight": 82,
        "bp_input_type": "exact", "systolic_bp": 165, "diastolic_bp": 104, "cholesterol_input_type": "exact", "total_cholesterol": 240,
        "glucose_category": "well_above_normal", "diabetes_history": "no", "smoking_status": "yes", "cigarettes_per_day": "10_or_more",
        "activity_level": "medium", "alcohol_intake": "no", "diagnosed_hypertension": "no", **change,
    })


def test_saved_values_are_shown_in_mmol():
    assert cholesterol_text(240) == "6.2 mmol/L" and cholesterol_text(193.4) == "5.0 mmol/L"
    assert glucose_text(126) == "7.0 mmol/L" and glucose_text(100) == "5.6 mmol/L"
    assert cholesterol_mmol(200) == 5.2


@pytest.mark.parametrize("saved, shown", [
    ("Total cholesterol 200 mg/dL or higher", "Total cholesterol 5.2 mmol/L or higher"),
    ("Total cholesterol of 247.5 mg/dL is high (>= 240 mg/dL).", "Total cholesterol of 6.4 mmol/L is high (>= 6.2 mmol/L)."),
    ("Glucose 126 mg/dL or higher", "Glucose 7.0 mmol/L or higher"),
    ("Your blood sugar is above 126 mg/dL and your cholesterol is 240 mg/dL.", "Your blood sugar is above 7.0 mmol/L and your cholesterol is 6.2 mmol/L."),
    ("Cholesterol of 200-239 mg/dL", "Cholesterol of 5.2-6.2 mmol/L"),
    ("Your cholesterol is 6.2 mmol/L.", "Your cholesterol is 6.2 mmol/L."),
    ("240 mg/dL", "240 mg/dL"),  # nothing says which test this is, so it is not guessed
])
def test_text_saved_before_the_change_is_rewritten(saved, shown):
    assert in_mmol(saved) == shown
    assert in_mmol({"a": [saved, 3, None]}) == {"a": [shown, 3, None]}


def test_an_old_check_in_shows_mmol_in_history_and_chat():
    old = {
        "prediction_method": score_card.PREDICTION_METHOD,
        "explanation": {
            "summary": ["Total cholesterol 200 mg/dL or higher is raising your estimate."],
            "score_card": {"card_version": score_card.CARD_VERSION, "factors": [
                {"key": "cholesterol", "applies": True, "weight": 2, "label": "Total cholesterol 200 mg/dL or higher",
                 "change_hint": "If your total cholesterol came down below 200 mg/dL"},
            ]},
        },
    }
    shown = score_card.tag_card_version(old)
    assert "mg/dL" not in str(shown) and "below 5.2 mmol/L" in str(shown)
    assert chatbot_records.factors_of(old)[0]["label"] == "Total cholesterol 5.2 mmol/L or higher"
    assert "200 mg/dL" in str(old)  # the saved record itself is not changed


def test_an_old_action_plan_shows_mmol():
    plan = {"action_plan_id": "p", "items": [{"action_item_id": "i", "reason": "Your cholesterol is 240 mg/dL."}], "generation_metadata": {}}
    assert _decorate(plan, with_review=False)["items"][0]["reason"] == "Your cholesterol is 6.2 mmol/L."


def test_what_the_patient_reads_is_in_mmol():
    texts = [
        simulator._describe("cholesterol", baseline()),
        chatbot_lookups.reading_text("cholesterol", {"total_cholesterol": 240}),
        *(chatbot_lookups.reading_text(name, {f"{name}_category": level})
          for name in ("cholesterol", "glucose") for level in ("normal", "above_normal", "well_above_normal")),
        next(item.detail for item in action_plan_factors.flagged_factors({}, {"total_cholesterol": 240}) if item.key == "cholesterol"),
    ]
    assert all("mmol/L" in text and "mg/dL" not in text for text in texts), texts
    assert texts[0] == texts[1] == "6.2 mmol/L"


def test_every_chip_still_moves_the_score():
    """"Below 5.2 mmol/L" is 200 mg/dL less a step, so it must land under the score's cut-off, not on it."""
    chips = score_line_chips(baseline())
    (chip,) = [chip for chip in chips if "holesterol" in chip.label]
    assert chip.label == "Cholesterol below 5.2 mmol/L" and CHIP_LEVER[chip.message] == "cholesterol"
    levers = parse(chip.message, from_chip=True).levers
    assert levers["cholesterol"]["mgdl"] < CARD_CUT_OFFS["cholesterol"]
    assert cholesterol_text(levers["cholesterol"]["mgdl"]) == "5.1 mmol/L"
    assert to_scenario(levers, baseline()).scenario.total_cholesterol < 200


def test_no_effect_messages_use_mmol():
    for lever, field, cut_off in (("cholesterol", "totChol", "5.2 mmol/L"), ("glucose", "glucose", "7.0 mmol/L")):
        for value in (90, 260):  # already below the cut-off, and still above it
            inputs = {field: value}
            text = _unchanged_reason(lever, baseline(), baseline(), inputs)
            assert f"below {cut_off}" in text and "mg/dL" not in text


@pytest.mark.parametrize("message, mgdl", [
    ("What if my cholesterol is 5.0?", 193.0), ("What if my cholesterol drops below 5?", 189.0),
    ("What if my cholesterol is under 5.2 mmol/L?", 197.0), ("What if my cholesterol is 190 mg/dL?", 190.0),
])
def test_a_bare_number_is_read_as_mmol_and_mg_dl_still_works(message, mgdl):
    assert parse(message).levers == {"cholesterol": {"mgdl": mgdl}}


def test_a_small_change_without_a_unit_is_mmol():
    assert parse("What if my cholesterol drops by 1?").levers == {"cholesterol": {"delta_mgdl": -39.0}}


def test_a_small_crossing_is_reported_in_mmol():
    line = {"field": "totChol", "threshold": 200, "label": "Total cholesterol 5.2 mmol/L or higher"}
    (crossing,) = simulator._small_crossings(
        "cholesterol", {"totChol": 201}, {"breakdown": [{**line, "applies": False}]}, [{**line, "applies": True}], {"totChol": 197}
    )
    assert (crossing.from_value, crossing.to_value, crossing.threshold) == (5.2, 5.1, 5.2)


def test_no_mg_dl_is_left_in_the_wording():
    """Only the converter, code comments and the words a patient may type mention mg/dL."""
    allowed = {"lab_units.py"}
    found = []
    for path in APP.rglob("*.py"):
        if path.name in allowed:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("#")[0]
            if re.search(r"\d mg/dL|\} mg/dL", code) and '"""' not in code:
                found.append(f"{path.name}:{number}")
    assert found == []


@pytest.mark.parametrize("typed, category", [
    ("125.6 mg/dL", "above_normal"), ("126 mg/dL", "well_above_normal"), ("7.0", "well_above_normal"), ("6.9 mmol/L", "above_normal"),
    ("5.6", "above_normal"), ("5.5", "normal"),
])
def test_blood_sugar_keeps_its_group_at_the_limits(typed, category):
    assert parse(f"What if my blood sugar is {typed}?").levers == {"glucose": {"category": category}}


def test_plans_are_written_and_checked_in_mmol(monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "true")
    from app.services.action_plan_ai_service import _input_context, _system_prompt_slots
    from app.services.action_plan_grounding import allowlist, claims, patient_metrics

    context = _input_context({"total_cholesterol": 240.0, "age": 55})
    assert context["total_cholesterol"] == "6.2 mmol/L" and context["age"] == 55
    assert "mmol/L" in _system_prompt_slots() and "mg/dL" not in _system_prompt_slots()
    known = patient_metrics({"total_cholesterol": 240.0}, None)
    said = lambda text: next(quantity for quantity, _ in claims(text))  # noqa: E731
    assert said("Your cholesterol is 6.2 mmol/L.") in known
    assert said("Your cholesterol is 240 mg/dL.") not in known  # the old unit is turned down
    assert said("Your cholesterol is 5.9 mmol/L.") not in known
    assert said("Your cholesterol of 5 mmol/L is raised.") in patient_metrics({"total_cholesterol": 193.4}, None)  # 5.0 written as 5


def test_the_chat_is_told_to_answer_in_mmol():
    from app.services.chatbot_ai_service import _system_prompt

    assert "mmol/L" in _system_prompt()
