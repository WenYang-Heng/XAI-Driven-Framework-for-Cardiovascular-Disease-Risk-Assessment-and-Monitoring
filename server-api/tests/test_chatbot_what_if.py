"""Chatbot what-if parser and scenario builder (phase 1 of docs/chatbot-what-if.md). Fictional values only."""

import json
import re
from pathlib import Path

import pytest

from app.models import PatientAssessmentRequest
from app.services import patient_targets
from app.services.chatbot_what_if import (
    Clarification,
    InvalidLevers,
    clarification_chips,
    parse,
    to_scenario,
    validate_levers,
)
from tests.conftest import USER

ROOT = Path(__file__).resolve().parents[2]


def baseline(**overrides) -> PatientAssessmentRequest:
    base = {
        "user_id": USER, "age": 62, "sex": "male", "height_cm": 170, "weight": 82,
        "bp_input_type": "exact", "systolic_bp": 165, "diastolic_bp": 104,
        "cholesterol_input_type": "exact", "total_cholesterol": 240,
        "glucose_category": "normal", "diabetes_history": "no", "smoking_status": "yes",
        "cigarettes_per_day": "10_or_more", "diagnosed_hypertension": "yes",
        "activity_level": "low", "alcohol_intake": "no",
    }
    return PatientAssessmentRequest(**{**base, **overrides})


# --- phrasings -> levers ---

PHRASINGS = [
    # smoking
    ("What if I quit smoking?", {"smoking": {"action": "quit"}}),
    ("what if i stop smoking", {"smoking": {"action": "quit"}}),
    ("If I give up cigarettes, how much would my risk drop?", {"smoking": {"action": "quit"}}),
    ("What if I become a non-smoker?", {"smoking": {"action": "quit"}}),
    ("What if I quit smoking completely?", {"smoking": {"action": "quit"}}),
    ("If I quit, what happens?", {"smoking": {"action": "quit"}}),
    # weight
    ("What if I lose 5 kg?", {"weight": {"delta_kg": -5.0}}),
    ("what if i lose 5kg", {"weight": {"delta_kg": -5.0}}),
    ("What if I lose 3 kilos?", {"weight": {"delta_kg": -3.0}}),
    ("What if I lose 10 pounds?", {"weight": {"delta_kg": -4.5}}),
    ("What if I lose 5% of my weight?", {"weight": {"delta_pct": -5.0}}),
    ("What if I weigh 75 kg?", {"weight": {"kg": 75.0}}),
    ("What if I reach BMI 24.9?", {"weight": {"bmi": 24.9}}),
    ("What if my BMI goes under 23?", {"weight": {"bmi": 22.9}}),
    ("What if my BMI drops below 25?", {"weight": {"bmi": 24.9}}),
    ("What if I get to a healthy weight?", {"weight": {"category": "healthy"}}),
    ("What if I gain 4 kg?", {"weight": {"delta_kg": 4.0}}),
    # blood pressure
    ("What if my blood pressure is 130/85?", {"blood_pressure": {"systolic": 130.0, "diastolic": 85.0}}),
    ("what if my bp was 128/82", {"blood_pressure": {"systolic": 128.0, "diastolic": 82.0}}),
    ("What if my bp is 130 over 85?", {"blood_pressure": {"systolic": 130.0, "diastolic": 85.0}}),
    ("What if my bottom blood pressure number drops below 100?", {"blood_pressure": {"diastolic": 99.0}}),
    ("What if my diastolic is 88?", {"blood_pressure": {"diastolic": 88.0}}),
    ("What if my top blood pressure number is 130?", {"blood_pressure": {"systolic": 130.0}}),
    ("What if I reach my blood pressure target?", {"blood_pressure": {"target": True}}),
    # cholesterol
    ("What if my cholesterol drops below 200?", {"cholesterol": {"mgdl": 199.0}}),
    ("What if my cholesterol is 190 mg/dL?", {"cholesterol": {"mgdl": 190.0}}),
    ("What if my cholesterol is 5.2?", {"cholesterol": {"mgdl": 201.0}}),
    ("What if my cholesterol is 4.8 mmol/L?", {"cholesterol": {"mgdl": 186.0}}),
    ("What if my cholesterol is normal?", {"cholesterol": {"category": "normal"}}),
    # blood sugar
    ("What if my blood sugar is normal?", {"glucose": {"category": "normal"}}),
    ("What if my blood sugar is 6.5 mmol/L?", {"glucose": {"category": "above_normal"}}),
    ("What if my glucose is 140?", {"glucose": {"category": "well_above_normal"}}),
    # combined and natural phrasing
    ("What if I quit smoking and lose 5 kg?", {"smoking": {"action": "quit"}, "weight": {"delta_kg": -5.0}}),
    ("quit smoking and lose 5 kg", {"smoking": {"action": "quit"}, "weight": {"delta_kg": -5.0}}),
    (
        "What if I stop smoking, weigh 75 kg and get my BP to 130/80?",
        {"smoking": {"action": "quit"}, "weight": {"kg": 75.0}, "blood_pressure": {"systolic": 130.0, "diastolic": 80.0}},
    ),
    (
        "If I lose 6 kg and my cholesterol is 5.0, what happens to my risk?",
        {"weight": {"delta_kg": -6.0}, "cholesterol": {"mgdl": 193.0}},
    ),
]


@pytest.mark.parametrize("message,levers", PHRASINGS)
def test_phrasings_become_levers(message, levers):
    parsed = parse(message)
    assert parsed is not None
    assert parsed.levers == levers
    assert parsed.clarify == []


def test_there_are_at_least_30_lever_phrasings():
    assert len(PHRASINGS) >= 30


# --- not a what-if: the chatbot answers as before ---


@pytest.mark.parametrize(
    "message",
    [
        "My doctor told me to lose 5 kg, why?",
        "Is 140/90 high?",
        "What is cholesterol?",
        "How do I lose 5 kg?",
        "Why does smoking raise my risk?",
        "What does my risk score mean?",
        "Should I quit smoking?",
        "What foods are good for blood pressure?",
        "Any tips to quit smoking?",
        "Should I exercise if my blood pressure is high?",
        "Can I eat eggs if my cholesterol is high?",
        "What if it rains tomorrow?",
        "How do reminders work?",
    ],
)
def test_informational_questions_are_not_what_ifs(message):
    assert parse(message) is None


# --- best achievable, unscored habits, salt substitutes ---


@pytest.mark.parametrize("message", ["What's the best I could reach?", "What is the best possible score for me?", "What if I do everything?"])
def test_best_achievable(message):
    parsed = parse(message)
    assert parsed is not None and parsed.best_achievable and parsed.needs_score


def test_unscored_only_turn_needs_no_score():
    parsed = parse("What if I walk 30 mins and cut salt?")
    assert parsed is not None
    assert parsed.levers == {} and not parsed.best_achievable
    assert set(parsed.unscored) == {"activity", "salt"}
    assert not parsed.needs_score  # no simulator call, no 0 pp card


def test_blood_sugar_is_not_read_as_a_diet_habit():
    parsed = parse("What if my blood sugar is normal and I eat more vegetables?")
    assert parsed.levers == {"glucose": {"category": "normal"}}
    assert parsed.unscored == ["diet"]


def test_cutting_down_a_drink_is_not_cutting_down_smoking():
    parsed = parse("What if I drink less teh tarik and quit smoking?")
    assert parsed.levers == {"smoking": {"action": "quit"}}
    assert parsed.clarify == [] and parsed.unscored == ["diet"]


def test_cutting_down_something_else_is_not_cutting_down_smoking():
    parsed = parse("What if I quit smoking and cut down on salt?")
    assert parsed.levers == {"smoking": {"action": "quit"}} and parsed.clarify == [] and parsed.unscored == ["salt"]


def test_how_much_would_questions_stay_what_ifs():
    assert parse("How much would my risk drop if I lose 5 kg?").levers == {"weight": {"delta_kg": -5.0}}


def test_quitting_something_else_is_not_quitting_smoking():
    parsed = parse("What if I quit sugary drinks?")
    assert parsed is not None and "smoking" not in parsed.levers and parsed.unscored == ["diet"]


def test_salt_substitute_is_flagged():
    parsed = parse("What if I use a salt substitute?")
    assert parsed is not None and parsed.salt_substitute and "salt" in parsed.unscored
    assert parsed.levers == {}


# --- clarifications and impossible requests ---


@pytest.mark.parametrize(
    "message,lever,reason",
    [
        ("What if I cut down to 5 sticks a day?", "smoking", "cut_down"),
        ("What if I smoke only 5 cigarettes?", "smoking", "cut_down"),
        ("What if I smoke less?", "smoking", "cut_down"),
        ("What if I smoke half as much?", "smoking", "cut_down"),
        ("What if I lose a bit of weight?", "weight", "vague"),
        ("What if I lose some weight?", "weight", "vague"),
        ("What if I lose 2 kg a week for 10 weeks?", "weight", "vague"),
        ("What if my blood pressure drops?", "blood_pressure", "vague"),
        ("What if my blood pressure was 130?", "blood_pressure", "ambiguous_number"),
        ("What if I lower my blood pressure?", "blood_pressure", "vague"),
        ("What if I lower my cholesterol?", "cholesterol", "vague"),
        ("What if I lose 500 kg?", "weight", "out_of_range"),
        ("What if my bp is 300/200?", "blood_pressure", "out_of_range"),
        ("What if my cholesterol is 900?", "cholesterol", "out_of_range"),
    ],
)
def test_unclear_requests_ask_instead_of_guessing(message, lever, reason):
    parsed = parse(message)
    assert parsed is not None
    assert Clarification(lever, reason, parsed.clarify[0].value) in parsed.clarify
    assert lever not in parsed.levers


def test_cutting_down_is_never_treated_as_quitting():
    parsed = parse("What if I cut down to 5 sticks?")
    assert "smoking" not in parsed.levers
    chips = clarification_chips(parsed.clarify, parsed.impossible, baseline())
    assert chips[0].label == "Simulate quitting completely"
    assert any("mQuit" in chip.label for chip in chips)


@pytest.mark.parametrize(
    "message,reason",
    [
        ("What if I start smoking again?", "start_smoking"),
        ("What if I was 40 again?", "age"),
        ("What if I were younger?", "age"),
        ("What if I didn't have diabetes?", "diagnosis"),
        ("What if I were a woman?", "sex"),
    ],
)
def test_impossible_requests_are_refused(message, reason):
    parsed = parse(message)
    assert parsed is not None and reason in parsed.impossible
    assert parsed.levers == {}
    chips = clarification_chips(parsed.clarify, parsed.impossible, baseline())
    assert chips[-1].message == "What's the best I could reach?"


# --- follow-ups ---


def test_follow_up_with_also_merges_the_previous_levers():
    parsed = parse("And what if I also lose 5 kg?", previous_levers={"smoking": {"action": "quit"}})
    assert parsed.merged
    assert parsed.levers == {"smoking": {"action": "quit"}, "weight": {"delta_kg": -5.0}}


def test_instead_replaces_the_same_lever():
    parsed = parse("What if I lose 8 kg instead?", previous_levers={"weight": {"delta_kg": -5.0}, "smoking": {"action": "quit"}})
    assert parsed.levers == {"weight": {"delta_kg": -8.0}, "smoking": {"action": "quit"}}


def test_a_new_question_without_refinement_starts_fresh():
    parsed = parse("What if I lose 5 kg?", previous_levers={"smoking": {"action": "quit"}})
    assert not parsed.merged
    assert parsed.levers == {"weight": {"delta_kg": -5.0}}


def test_chip_follow_up_merges():
    parsed = parse("What if my cholesterol drops below 200?", previous_levers={"smoking": {"action": "quit"}}, from_chip=True)
    assert parsed.levers == {"smoking": {"action": "quit"}, "cholesterol": {"mgdl": 199.0}}


@pytest.mark.parametrize(
    "levers",
    [
        {"smoking": {"action": "start"}},
        {"smoking": {"action": "quit", "cigarettes": 20}},
        {"age": {"years": 40}},
        {"weight": {"kg": 5000}},
        {"weight": {"kg": "70"}},
        {"blood_pressure": {"systolic": 120, "diastolic": 130}},
        {"cholesterol": {"category": "low"}},
        {"glucose": {"mgdl": 9}},
        {"glucose": {"mgdl": 90, "category": "normal"}},
        {"weight": {}},
    ],
)
def test_tampered_levers_are_rejected(levers):
    with pytest.raises(InvalidLevers):
        validate_levers(levers)
    with pytest.raises(InvalidLevers):
        parse("And what if I also quit smoking?", previous_levers=levers)


# --- scenario building ---


def test_relative_weight_uses_the_saved_weight():
    build = to_scenario({"weight": {"delta_kg": -5.0}}, baseline())
    assert build.scenario.weight == 77.0 and build.applied == ["weight"]


def test_bmi_goal_becomes_a_weight_for_the_height():
    build = to_scenario({"weight": {"bmi": 24.9}}, baseline())
    assert build.scenario.weight == patient_targets.weight_for_bmi(24.9, 170)
    assert patient_targets.bmi_for(build.scenario.weight, 170) < 25


def test_weight_change_without_a_height_uses_the_weight_group_or_asks():
    no_height = baseline(height_cm=None, weight=None, weight_category="overweight")
    assert to_scenario({"weight": {"category": "healthy"}}, no_height).scenario.weight_category == "healthy"
    build = to_scenario({"weight": {"delta_kg": -5.0}}, no_height)
    assert build.scenario is None and build.clarify == [Clarification("weight", "height_unknown")]


def test_weight_change_without_a_saved_weight_asks_instead_of_inventing_one():
    build = to_scenario({"weight": {"delta_kg": -5.0}}, baseline(weight=None))
    assert build.scenario is None and build.clarify == [Clarification("weight", "weight_unknown")]


def test_quitting_for_a_non_smoker_changes_nothing():
    build = to_scenario({"smoking": {"action": "quit"}}, baseline(smoking_status="no", cigarettes_per_day=None))
    assert build.scenario is None and build.notes == ["already_non_smoker"]


def test_diagnosed_diabetes_blood_sugar_is_managed_with_a_doctor():
    build = to_scenario({"glucose": {"category": "normal"}}, baseline(diabetes_history="yes", glucose_category="well_above_normal"))
    assert build.scenario is None and build.notes == ["glucose_with_doctor"]


def test_stage_2_blood_pressure_change_is_marked_with_your_doctor():
    build = to_scenario({"blood_pressure": {"diastolic": 89.0}}, baseline())
    assert build.scenario.diastolic_bp == 89.0 and build.scenario.systolic_bp == 165.0
    assert "bp_with_doctor" in build.notes


def test_bp_target_follows_diabetes_status():
    assert (to_scenario({"blood_pressure": {"target": True}}, baseline()).scenario.diastolic_bp) == 89.0
    diabetic = to_scenario({"blood_pressure": {"target": True}}, baseline(diabetes_history="yes"))
    assert (diabetic.scenario.systolic_bp, diabetic.scenario.diastolic_bp) == (139.0, 79.0)


def bp_after(spec: dict, **saved) -> tuple:
    build = to_scenario({"blood_pressure": spec}, baseline(**saved))
    assert not build.clarify and build.applied == ["blood_pressure"]
    return build.scenario.systolic_bp, build.scenario.diastolic_bp


@pytest.mark.parametrize("diabetes", ["no", "yes"])
@pytest.mark.parametrize("systolic,expected", [(150, 139.0), (120, 120.0), (85, 85.0)])
def test_the_bp_target_never_makes_up_a_bottom_number(systolic, expected, diabetes):
    """Same rule as the frontend's bpAtTarget (fineTune.ts): 85 used to become 85/89, which is not a possible reading."""
    assert bp_after({"target": True}, systolic_bp=systolic, diastolic_bp=None, diabetes_history=diabetes) == (expected, None)


@pytest.mark.parametrize("saved,expected", [
    ({"systolic_bp": 150, "diastolic_bp": 92}, (139.0, 89.0)),
    ({"systolic_bp": 150, "diastolic_bp": 92, "diabetes_history": "yes"}, (139.0, 79.0)),
    ({"systolic_bp": 120, "diastolic_bp": 75}, (120.0, 75.0)),
    # No reading to bring down: the target itself is the reading to try.
    ({"bp_input_type": "category", "bp_category": "above_normal", "systolic_bp": None, "diastolic_bp": None}, (139.0, 89.0)),
    ({"bp_input_type": "unknown", "systolic_bp": None, "diastolic_bp": None}, (139.0, 89.0)),
    ({"bp_input_type": "unknown", "systolic_bp": None, "diastolic_bp": None, "diabetes_history": "yes"}, (139.0, 79.0)),
])
def test_the_bp_target_with_a_full_reading_or_none(saved, expected):
    assert bp_after({"target": True}, **saved) == expected


def test_a_bottom_number_the_patient_types_is_used():
    assert bp_after({"systolic": 130.0, "diastolic": 85.0}, systolic_bp=150, diastolic_bp=None) == (130.0, 85.0)
    assert bp_after({"diastolic": 85.0}, systolic_bp=150, diastolic_bp=None) == (150.0, 85.0)
    assert bp_after({"systolic": 130.0}, systolic_bp=150, diastolic_bp=None) == (130.0, None)


def test_the_bp_target_keeps_the_stage_2_note():
    assert "bp_with_doctor" in to_scenario({"blood_pressure": {"target": True}}, baseline(systolic_bp=165, diastolic_bp=104)).notes
    assert to_scenario({"blood_pressure": {"target": True}}, baseline(systolic_bp=165, diastolic_bp=None)).notes == []


def test_bottom_number_without_a_saved_reading_asks_for_both_numbers():
    unknown = baseline(bp_input_type="unknown", systolic_bp=None, diastolic_bp=None)
    build = to_scenario({"blood_pressure": {"diastolic": 85.0}}, unknown)
    assert build.scenario is None and build.clarify == [Clarification("blood_pressure", "needs_both_numbers")]


def test_fixed_inputs_never_change():
    build = to_scenario({"smoking": {"action": "quit"}, "weight": {"delta_kg": -5.0}, "cholesterol": {"mgdl": 190.0}}, baseline())
    for field in ("age", "sex", "height_cm", "diagnosed_hypertension", "diabetes_history"):
        assert getattr(build.scenario, field) == getattr(baseline(), field)
    assert build.scenario.smoking_status == "no" and build.scenario.cigarettes_per_day is None


# --- chips ---


def test_weight_chips_put_the_clinical_goal_first_and_label_the_score_milestone():
    # 82 kg at 170 cm is BMI 28.4: both the goal (23) and the score milestone (25) apply.
    labels = [chip.label for chip in clarification_chips([Clarification("weight", "vague")], [], baseline())]
    assert labels == ["Goal: BMI below 23 (66.1 kg)", "Score milestone: BMI below 25 (71.9 kg)", "Lose 5 kg (to 77 kg)"]


def test_between_23_and_25_only_the_clinical_goal_is_offered():
    # 70 kg at 170 cm is BMI 24.2: already below the score milestone, still above the Malaysian goal.
    labels = [chip.label for chip in clarification_chips([Clarification("weight", "vague")], [], baseline(weight=70))]
    assert labels == ["Goal: BMI below 23 (66.1 kg)", "Lose 5 kg (to 65 kg)"]
    assert not any("25" in label for label in labels)


def test_every_chip_message_parses_cleanly():
    items = [
        Clarification("smoking", "cut_down"), Clarification("weight", "vague"), Clarification("blood_pressure", "ambiguous_number", 130),
        Clarification("blood_pressure", "vague"), Clarification("cholesterol", "vague"), Clarification("glucose", "vague"),
    ]
    for base in (baseline(), baseline(height_cm=None, weight=None, weight_category="overweight", total_cholesterol=180)):
        for chip in clarification_chips(items, ["age"], base) + [c for i in items for c in clarification_chips([i], [], base)]:
            if "mQuit" in chip.label:
                assert parse(chip.message, from_chip=False) is None  # an information question, answered as usual
                continue
            parsed = parse(chip.message, from_chip=True)
            assert parsed is not None and parsed.clarify == [], chip
            assert parsed.levers or parsed.best_achievable, chip


# --- targets parity with the card and the frontend ---


def test_cut_offs_match_the_score_card_file():
    card = json.loads((ROOT / "server-ml" / "app" / "score_cards" / "framingham.json").read_text(encoding="utf-8"))
    thresholds = {item["field"]: float(item["threshold"]) for item in card["items"]}
    assert patient_targets.CARD_CUT_OFFS == {
        "diastolic": thresholds["diaBP"], "bmi": thresholds["BMI"], "cholesterol": thresholds["totChol"],
        "glucose": thresholds["glucose"], "cigarettes": thresholds["cigsPerDay"],
    }


def test_targets_match_the_frontend_copy():
    source = (ROOT / "frontend" / "src" / "pages" / "patient" / "action-plan" / "targets.ts").read_text(encoding="utf-8")
    assert f"BMI_GOAL = {patient_targets.BMI_GOAL:g}" in source
    for name, value in (("diastolic", 100), ("bmi", 25), ("cholesterol", 200)):
        assert re.search(rf"{name}: {value}\b", source)
    for diabetes, (systolic, diastolic) in (("yes", (140, 80)), ("no", (140, 90))):
        target = patient_targets.bp_target_for(diabetes)
        assert (target.systolic, target.diastolic) == (systolic, diastolic)
        assert f"systolic: {systolic}," in source and f"diastolic: {diastolic}," in source
        # Both copies cite the same guideline page.
        page = "p.62" if diabetes == "yes" else "p.45"
        assert page in target.source and f"(Malaysian Hypertension CPG 2018, {page})" in source


@pytest.mark.parametrize("factor, words", [("cholesterol", "cholesterol"), ("glucose", "blood sugar")])
def test_above_normal_is_not_read_as_normal(factor, words):
    assert parse(f"What if my {words} is above normal?").levers == {factor: {"category": "above_normal"}}
    assert parse(f"What if my {words} is normal?").levers == {factor: {"category": "normal"}}
