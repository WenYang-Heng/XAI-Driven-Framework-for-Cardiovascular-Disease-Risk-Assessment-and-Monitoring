"""What a what-if message means (stage 8, commit 3): what is denied, about someone else, relative, unsupported or
unclear must never become a number on the patient's card. Fictional values only.

Baseline: 82 kg, 170 cm, BP 165/104, cholesterol 240 mg/dL, smokes 10 or more a day.
"""

import pytest

from app.services import chatbot_rag_service
from app.services.chatbot_what_if import clarification_chips, parse, resolve_relative, to_scenario
from app.services.lab_units import cholesterol_text
from tests.test_chatbot_what_if import baseline
from tests.test_chatbot_what_if_endpoint import ai, ask, fake_ml, history, signed_in  # noqa: F401 (fixtures)

QUIT = {"smoking": {"action": "quit"}}
LOSE_5 = {"weight": {"delta_kg": -5.0}}


def scenario(message, previous=None, chip=False, **saved):
    """Changed inputs of the scenario that would be scored, or None when nothing is."""
    parsed = parse(message, previous_levers=previous, from_chip=chip)
    if parsed is None or not parsed.needs_score:
        return None
    start = baseline(**saved)
    levers, clarify = resolve_relative(parsed.levers, start)
    build = to_scenario(levers, start)
    if build.scenario is None:
        return None
    before, after = start.model_dump(), build.scenario.model_dump()
    return {key: value for key, value in after.items() if value != before[key] and key != "weight_category"}


NO_SMOKING = {"smoking_status": "no", "cigarettes_per_day": None}
SCORED = [
    # relative changes start from the saved value
    ("What if my cholesterol is reduced by 10%?", {"total_cholesterol": 216.0}),
    ("What if my cholesterol drops by 20 mg/dL?", {"total_cholesterol": 220.0}),
    ("What if my cholesterol drops by 20?", {"total_cholesterol": 220.0}),
    ("What if my cholesterol goes up by 1 mmol/L?", {"total_cholesterol": 279.0}),
    ("What if my cholesterol drops by 1?", {"total_cholesterol": 201.0}),  # mmol/L, the app's unit
    ("What if my cholesterol is 10% lower?", {"total_cholesterol": 216.0}),
    ("What if my systolic drops by 10?", {"systolic_bp": 155.0}),
    ("What if my bottom number goes down by 10?", {"diastolic_bp": 94.0}),
    ("What if I reduce my weight by 10%?", {"weight": 73.8}),
    ("What if my weight drops by 5 kg?", {"weight": 77.0}),
    ("What if my weight goes up by 5 kg?", {"weight": 87.0}),
    ("What if I weigh 5 kg less?", {"weight": 77.0}),
    ("What if I was 5 kg lighter?", {"weight": 77.0}),
    ("What if I gain 10 pounds?", {"weight": 86.5}),
    # absolute targets, also after "from"
    ("What if I reduce my weight to 65 kg?", {"weight": 65.0}),
    ("What if my cholesterol goes from 240 to 190?", {"total_cholesterol": 190.0}),
    ("What if my weight goes from 82 kg to 75 kg?", {"weight": 75.0}),
    ("What if my BP goes from 165/104 to 130/80?", {"systolic_bp": 130.0, "diastolic_bp": 80.0}),
    # several changes, one of them denied or unusable
    ("What if I lose 5 kg and stop smoking?", {"weight": 77.0, **NO_SMOKING}),
    ("What if I don't quit smoking but lose 5 kg?", {"weight": 77.0}),
    ("What if I lose 5 kg instead of quitting smoking?", {"weight": 77.0}),
    ("What if I quit smoking without losing weight?", NO_SMOKING),
    ("What if I quit smoking and my HDL goes up to 60?", NO_SMOKING),
    ("What if I don't smoke anymore?", NO_SMOKING),
    # the patient is the subject even when someone else is mentioned
    ("My dad had a heart attack at 60. What if I quit smoking?", NO_SMOKING),
    ("What if my wife and I quit smoking?", NO_SMOKING),
]


@pytest.mark.parametrize("message,changes", SCORED)
def test_the_exact_scenario_is_scored(message, changes):
    assert scenario(message) == pytest.approx(changes)


NOT_SCORED = [
    # denied
    "What if I don't quit smoking?", "What if I never stop smoking?", "What if I keep smoking?", "What if I can't lose 5 kg?",
    "What if I don't lose weight?", "What if my cholesterol doesn't drop below 200?", "What if my cholesterol is not normal?",
    "What if my weight stays the same?",
    # someone else
    "What if my dad quit smoking?", "What if my dad loses weight?", "What if my husband stops smoking?", "What if my mother's cholesterol is 180?",
    "What if my wife's BP is 130/80?", "What if he quits smoking?",
    # measures the score does not use
    "What if my LDL cholesterol is 130?", "What if my LDL is 100?", "What if my HDL increases?", "What if my HDL cholesterol is 60?",
    "What if my bad cholesterol drops to 100?", "What if my triglycerides are 150?", "What if my HbA1c is 6.5?", "What if I lose 10% body fat?",
    "What if I quit vaping?",
    # medicine
    "What if I stop my medication and quit smoking?", "What if I stop taking my blood pressure medicine?", "What if I take statins and lose 5 kg?",
    # unclear
    "What if my weight changes?", "What if my cholesterol changes by 20?", "What if my blood pressure drops by 10?", "What if I lose 5 to 10 kg?",
    "What if my weight is 70?", "What if my blood sugar drops by 10%?", "What if I lose 5 kg and gain 3 kg?",
    "What if I only smoke 2 sticks?", "What if I turn 60?", "What if I get diabetes?", "What if I had 3 kg of rice a week?",
]


@pytest.mark.parametrize("message", NOT_SCORED)
def test_no_number_is_guessed(message):
    parsed = parse(message)
    assert parsed is not None, "should be answered as a what-if, with a reason"
    assert not parsed.needs_score and scenario(message) is None
    assert parsed.explanations or parsed.clarify or parsed.unscored


@pytest.mark.parametrize("message,text", [
    ("What if I don't quit smoking?", "smoking"),
    ("What if my dad quit smoking?", "your own"),
    ("What if my HDL increases?", "HDL"),
    ("What if my LDL cholesterol is 130?", "LDL"),
    ("What if I stop my medication and quit smoking?", "doctor"),
    ("What if I quit vaping?", "vaping"),
])
def test_the_reason_is_stated(message, text):
    assert any(text in line for line in parse(message).explanations)


# 50 phrasings written after the rules and run once before any fix: 48 right, 0 wrong numbers, 2 not understood (asked or
# passed on, never guessed). Both forms were then added, so passing now is regression evidence only.
FIRST_RUN_SET = [
    ("If I manage to stop smoking and drop 6 kg, what's my risk?", {**NO_SMOKING, 'weight': 76.0}),
    ('What if I shed 8% of my weight?', {'weight': 75.4}),
    ('Suppose my cholesterol falls by 15%', {'total_cholesterol': 204.0}),
    ('What if my total cholesterol went down by 40 mg/dL?', {'total_cholesterol': 200.0}),
    ('What if my cholesterol increased by 20 mg/dL?', {'total_cholesterol': 260.0}),
    ('What if my diastolic goes down by 15?', {'diastolic_bp': 89.0}),
    ('What if my top number is 20 points lower?', {'systolic_bp': 145.0}),
    ('What if my weight went down to 70 kg?', {'weight': 70.0}),
    ('What if I drop from 82 kg to 78 kg?', {'weight': 78.0}),
    ('What if I gain 5%?', {'weight': 86.1}),
    ('My mum has diabetes. What if I lose 5 kg?', {'weight': 77.0}),
    ('What if I quit smoking like my brother did?', NO_SMOKING),
    ('What if I lose 5 kg but keep smoking?', {'weight': 77.0}),
    ('What if I stop smoking, but my weight stays the same?', NO_SMOKING),
    ('What if I quit smoking and my LDL drops?', NO_SMOKING),
    ("What if my BP is 130/80 and I don't lose any weight?", {'systolic_bp': 130.0, 'diastolic_bp': 80.0}),
    ('What if I lose 5 kg in 3 months?', {'weight': 77.0}),
    ('What if my cholesterol is 190 and my HDL is 60?', {'total_cholesterol': 190.0}),
    ('What if I am no longer a smoker?', NO_SMOKING),
    ('What if I got my cholesterol under 5 mmol/L?', {'total_cholesterol': 189.0}),
    ("What if I can't quit smoking?", None),
    ('What if I fail to lose weight?', None),
    ("What if quitting doesn't work and I keep on smoking?", None),
    ('What if my son stops smoking?', None),
    ("What if my grandmother's blood pressure is 120/80?", None),
    ('What if my friend loses 10 kg?', None),
    ('If my wife quit smoking, would my risk drop?', None),
    ('What if my good cholesterol goes up by 10?', None),
    ('What if my LDL falls by 30%?', None),
    ('What if my A1C drops to 6?', None),
    ('What if my resting heart rate is 60?', None),
    ('What if I switch to e-cigarettes?', None),
    ('What if I start taking blood pressure tablets?', None),
    ('What if I skip my pills and lose 5 kg?', None),
    ('What if I double my dose?', None),
    ('What if I lose between 5 and 10 kg?', None),
    ('What if my cholesterol is 180-200?', None),
    ('What if my BP goes down by 20?', None),
    ('What if my weight goes up?', None),
    ('What if my cholesterol gets better?', None),
    ('What if I lose 5 kg then put on 2 kg?', None),
    ('What if my weight is 5% something?', None),
    ('What if my blood sugar falls by 2?', None),
    ('What if I become 70 years old?', None),
    ('What if my BMI drops by 2?', None),
    ('What if I smoke 5 cigarettes less?', None),
    ('What if I halve my smoking?', None),
    ('What if I weigh 160 pounds?', {'weight': 72.6}),
    ('What if I lose half my belly fat?', None),
    ('What if my cholesterol improves to 190?', {'total_cholesterol': 190.0}),
]


def test_the_first_run_set_stays_right():
    for message, changes in FIRST_RUN_SET:
        got = scenario(message)
        assert parse(message) is not None, f"{message}: would reach the AI with no reason"
        assert got is None if changes is None else got == pytest.approx(changes, abs=0.11), message


# ---------------------------------------------------------------- changing the previous scenario


@pytest.mark.parametrize("message,previous,levers", [
    ("also lose 3 kg more", LOSE_5, {"weight": {"delta_kg": -8.0}}),
    ("What if I lose another 3 kg?", LOSE_5, {"weight": {"delta_kg": -8.0}}),
    ("What if I also lose another 3 kg?", {"weight": {"kg": 75.0}}, {"weight": {"kg": 72.0}}),
    ("What if I lose 10 kg instead?", {**QUIT, **LOSE_5}, {**QUIT, "weight": {"delta_kg": -10.0}}),
    ("what about without quitting smoking?", {**QUIT, **LOSE_5}, LOSE_5),
    ("and without losing weight", {**QUIT, **LOSE_5}, QUIT),
    ("and my BP 130/80?", QUIT, {**QUIT, "blood_pressure": {"systolic": 130.0, "diastolic": 80.0}}),
    ("What if I also quit smoking?", LOSE_5, {**LOSE_5, **QUIT}),
])
def test_follow_ups_change_the_right_part(message, previous, levers):
    parsed = parse(message, previous_levers=previous)
    assert parsed.merged and parsed.levers == levers and parsed.needs_score


def test_removing_a_change_with_the_card_button_still_works():
    parsed = parse("Try it without the smoking change", previous_levers=LOSE_5, from_chip=True)
    assert parsed.levers == LOSE_5 and parsed.needs_score and parsed.explanations == []


def test_also_losing_weight_twice_asks_which_total():
    parsed = parse("What if I also lose 3 kg?", previous_levers=LOSE_5)
    assert not parsed.needs_score
    chips = clarification_chips(parsed.clarify, parsed.impossible, baseline())
    assert [chip.message for chip in chips[:2]] == ["What if I lose 8 kg?", "What if I lose 3 kg?"]
    assert parse(chips[0].message, previous_levers=LOSE_5, from_chip=True).levers == {"weight": {"delta_kg": -8.0}}


def test_an_unclear_follow_up_does_not_repeat_the_old_card():
    assert not parse("also lose some weight", previous_levers=QUIT).needs_score


def test_removing_the_only_change_leaves_nothing_to_score():
    parsed = parse("what about without quitting smoking?", previous_levers=QUIT)
    assert parsed.levers == {} and not parsed.needs_score


# ---------------------------------------------------------------- missing starting values


@pytest.mark.parametrize("message,saved", [
    ("What if my cholesterol is reduced by 10%?", {"cholesterol_input_type": "category", "total_cholesterol": None, "cholesterol_category": "above_normal"}),
    ("What if my systolic drops by 10?", {"bp_input_type": "unknown", "systolic_bp": None, "diastolic_bp": None}),
    ("What if I reduce my weight by 10%?", {"weight": None}),
])
def test_a_relative_change_needs_a_saved_value(message, saved):
    assert scenario(message, **saved) is None
    start = baseline(**saved)
    levers, clarify = resolve_relative(parse(message).levers, start)
    assert clarify or to_scenario(levers, start).clarify


def test_every_clarification_chip_is_itself_clear():
    for message in NOT_SCORED:
        parsed = parse(message)
        for chip in clarification_chips(parsed.clarify, parsed.impossible, baseline()):
            again = parse(chip.message, from_chip=True)
            assert again is None or not again.clarify, (message, chip.message)


# ---------------------------------------------------------------- through the endpoint


def test_a_denied_change_shows_no_card_and_says_why(signed_in, history, fake_ml, ai):  # noqa: F811
    body = ask("What if I don't quit smoking?")
    turn = body["what_if_turn"]
    assert body["what_if"] is None and fake_ml == [] and turn["status"] == "no_change"
    assert turn["explanations"] and turn["explanations"][0] in body["reply"] and ai == []
    assert turn["chips"][0]["message"] == "What if I quit smoking?"


def test_someone_else_and_medicine_are_never_scored(signed_in, history, fake_ml, ai):  # noqa: F811
    for message in ("What if my dad quit smoking?", "What if I stop my medication and quit smoking?"):
        body = ask(message)
        assert body["what_if"] is None and body["what_if_turn"]["status"] == "clarify" and body["what_if_turn"]["explanations"]
    assert fake_ml == []


def test_a_relative_change_is_shown_as_the_value_it_became(signed_in, history, fake_ml, ai):  # noqa: F811
    saved = history[0]["total_cholesterol"]
    body = ask("What if my cholesterol is reduced by 10%?")
    assert body["what_if"]["levers"] == {"cholesterol": {"mgdl": float(round(saved * 0.9))}}  # what follow-ups build on
    assert body["what_if"]["changes"][0]["to_value"] == cholesterol_text(saved * 0.9)


def test_a_card_says_what_was_left_out(signed_in, history, fake_ml, ai):  # noqa: F811
    body = ask("What if I quit smoking and my HDL goes up to 60?")
    assert body["what_if"]["levers"] == QUIT
    assert any("HDL" in line for line in body["what_if_turn"]["explanations"])


def test_the_fallback_gives_the_reason_too(signed_in, history, fake_ml, monkeypatch):  # noqa: F811
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", lambda *args, **kwargs: [])
    assert "HDL" in ask("What if my HDL increases?")["reply"]
    assert "doctor" in ask("What if I stop my medication and quit smoking?")["reply"]
