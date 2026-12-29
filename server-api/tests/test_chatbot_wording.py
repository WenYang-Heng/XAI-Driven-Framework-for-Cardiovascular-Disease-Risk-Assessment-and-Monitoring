"""Everyday wording (after the chatbot evaluation): stated changes are asked about, nothing named is dropped in silence, records are
shown by default, and typos are read. Fictional patients, fake AI."""

import json
from pathlib import Path

import pytest

from app.services import chatbot_lookups, chatbot_what_if, chatbot_what_if_meaning
from app.services.chatbot_text import normalise
from tests.test_chatbot_records import PLAN_ITEMS, action, chat, check_in, plan, reminders, searches, sent, visits  # noqa: F401 (fixtures)
from tests.test_chatbot_what_if_endpoint import ai, fake_ml, history, signed_in  # noqa: F401 (fixtures)

DATA = json.loads((Path(__file__).parent / "wording_phrases.json").read_text(encoding="utf-8"))


def kind(message):
    parsed = chatbot_what_if.parse(message)
    if parsed is None:
        if chatbot_what_if_meaning.changes_medicine(normalise(message)):
            return "medicine"
        if name := chatbot_lookups.find(message):
            return name
        parsed = chatbot_what_if.stated_change(message)
        return "other" if parsed is None else "offer" if parsed.offered else "ask"
    if parsed.needs_score:
        return "card"
    return "other" if parsed.unscored and not (parsed.clarify or parsed.explanations) else "ask"


def test_the_measured_messages_stay_as_they_were():
    cases = [(text, DATA["accepted"].get(text, expected)) for cases in DATA["sets"] for text, expected in cases]
    assert [(text, expected, kind(text)) for text, expected in cases if kind(text) != expected] == []


@pytest.mark.parametrize("message,read", [
    ("my cholestrol is 190", "my cholesterol is 190"), ("why is my reminder not wokring", "why is my reminder not wokring"), ("ym risk", "my risk"),
    ("a remainder of meditation to reassure me", "a remainder of meditation to reassure me"), ("I’m 82 kg", "i'm 82 kg"),
])
def test_only_important_words_are_corrected(message, read):
    assert normalise(message) == read


# ---------------------------------------------------------------- a change that is stated, not asked about


@pytest.mark.parametrize("message,words,levers", [
    ("my bp is 128/82", "get your blood pressure to 128/82", {"blood_pressure": {"systolic": 128.0, "diastolic": 82.0}}),
    ("my cholestrol is 190 already", "get your cholesterol to 4.9 mmol/L", {"cholesterol": {"mgdl": 190.0}}),
    ("im still smoking but my weight is now 75kg", "weigh 75 kg", {"weight": {"kg": 75.0}}),
])
def test_a_stated_change_is_asked_about_and_yes_scores_it(message, words, levers, chat, ai):  # noqa: F811
    body = chat.ask(message)
    assert body["what_if"] is None and body["what_if_turn"]["notes"] == ["offer"] and ai == []
    assert f"Do you want to see what it would do to your estimate if you {words}?" in body["reply"] and "take a new check-in" in body["reply"]
    assert chat.ask("yes")["what_if"]["levers"] == levers


def test_the_yes_button_scores_exactly_that_change(chat):  # noqa: F811
    chat.ask("What if I quit smoking?")
    chip = chat.ask("my bmi now 24")["what_if_turn"]["chips"][0]
    assert chip["label"] == "Yes, show me" and chat.ask(chip["message"], chip["from_chip"])["what_if"]["levers"] == {"weight": {"bmi": 24.0}}


# Cholesterol is asked in mmol/L to one decimal, so these are amounts that decimal stands for exactly.
@pytest.mark.parametrize("levers", [
    {"smoking": {"action": "quit"}}, {"weight": {"kg": 72.0}}, {"weight": {"delta_kg": -6.0}}, {"weight": {"delta_pct": -8.0}}, {"weight": {"bmi": 24.0}}, {"weight": {"category": "healthy"}},
    {"blood_pressure": {"systolic": 128.0, "diastolic": 82.0}}, {"blood_pressure": {"diastolic": 78.0}}, {"blood_pressure": {"delta_systolic": -20.0}}, {"blood_pressure": {"target": True}},
    {"cholesterol": {"mgdl": 186.0}}, {"cholesterol": {"delta_pct": -15.0}}, {"cholesterol": {"delta_mgdl": -39.0}}, {"cholesterol": {"category": "normal"}}, {"glucose": {"category": "normal"}},
    {"smoking": {"action": "quit"}, "weight": {"kg": 70.0}, "cholesterol": {"mgdl": 182.0}},
])
def test_the_question_asked_back_means_the_same_change(levers):
    assert chatbot_what_if.parse(chatbot_what_if.as_question(levers)[1]).levers == levers


@pytest.mark.parametrize("message", ["Is 128/82 a good blood pressure?", "How do I lose 5 kg?", "My father had a stroke at 60", "Does quitting smoking help?", "remind me to check my bp at 8"])
def test_questions_and_app_requests_are_not_taken_as_changes(message):
    assert chatbot_what_if.stated_change(message) is None


# ---------------------------------------------------------------- nothing is dropped in silence


@pytest.mark.parametrize("verb", ["gave up smoking", "ditched the cigarettes", "chucked the cigs"])
def test_other_words_for_quitting(verb, chat):  # noqa: F811
    assert set(chat.ask(f"What would happen if I {verb} and got my cholesterol to 180?")["what_if"]["levers"]) == {"smoking", "cholesterol"}


@pytest.mark.parametrize("message,named", [
    ("What if my cholesterol is 180 and my smoking situation is sorted?", "smoking"), ("What if I quit smoking and reduce my weight?", "weight"), ("What if I quit smoking and sort out my blood pressure?", "blood pressure"),
])
def test_a_factor_that_could_not_be_read_is_named(message, named, chat):  # noqa: F811
    turn = chat.ask(message)["what_if_turn"]
    assert any("haven't included" in line and named in line for line in turn["explanations"])


@pytest.mark.parametrize("message", ["i stopped taking my bp tablets", "I skipped my statin this week", "can i cut my tablet dose by half"])
def test_changing_a_medicine_always_gets_the_fixed_advice(message, chat, ai):  # noqa: F811
    assert "contact your doctor or pharmacist" in chat.ask(message)["reply"] and ai == []


# ---------------------------------------------------------------- records and follow-ups


def test_the_word_first_is_not_the_name_of_an_action(chat, plan):  # noqa: F811
    plan["items"] = [action("Delay the first cigarette", "smoking", "habits"), action("Weigh in weekly", source="doctor", locked=True)]
    for message in ("Which action comes first?", "Got a smaller version of my first action?"):
        assert "Weigh in weekly" in chat.ask(message)["reply"], message


def test_today_is_answered_with_a_very_high_reading_too(chat, history):  # noqa: F811
    history[0] = check_in(systolic_bp=185, diastolic_bp=95)
    reply = chat.ask("What am I meant to do today?")["reply"]
    assert "185/95" in reply and "Half plate of vegetables" in reply and "Walk after dinner" not in reply


@pytest.mark.parametrize("message", ["why did it reduce?", "how come it changed"])
def test_why_after_a_card_in_other_words(message, chat, ai):  # noqa: F811
    chat.ask("What if I quit smoking and lose 1 kg?")
    calls = len(ai)
    assert "Quitting smoking lowers your estimate" in chat.ask(message)["reply"] and len(ai) == calls


def test_which_is_more_important_after_a_card(chat):  # noqa: F811
    chat.ask("What if I quit smoking and lose 1 kg?")
    assert "start with quitting smoking" in chat.ask("which one is more important?")["reply"]


@pytest.mark.parametrize("message", ["go on then", "and the other one?", "that one please"])
def test_words_that_only_point_back_are_not_guessed(message, chat, ai):  # noqa: F811
    assert "not sure what" in chat.ask(message)["reply"] and ai == []


@pytest.mark.parametrize("message", ["How do I set a reminder?", "How can I cancel my appointment?", "Why does my plan have so many steps?", "How accurate is my score?", "add a reminder for my walk"])
def test_how_to_questions_are_not_answered_with_a_record(message):
    assert chatbot_lookups.find(message) is None


@pytest.mark.parametrize("message", ["What if my blood pressure gets a bit better?", "What if my cholesterol gets a little worse?"])
def test_a_vague_change_asks_how_much(message, chat, ai):  # noqa: F811
    assert chat.ask(message)["what_if_turn"]["status"] == "clarify" and ai == []


def test_still_smoking_does_not_cancel_the_other_change(chat):  # noqa: F811
    assert chat.ask("What if I'm still smoking by then with my weight at 75 kg?")["what_if"]["levers"] == {"weight": {"kg": 75.0}}


@pytest.mark.parametrize("message,name", [("what is behind my estimate", "why_risk"), ("Which alerts have I got set up?", "reminders"), ("how to know my result?", "latest_risk"), ("What does my latest number say?", "latest_risk")])
def test_more_ways_to_ask_for_a_record(message, name):
    assert chatbot_lookups.find(message) == name


@pytest.mark.parametrize("message,words", [
    ("my bp is 215/125", ["without delay", "999"]), ("my bp now 150/122", ["without delay", "999"]), ("my bp is 185/95", ["within one week", "don't start new exercise"]), ("bp 150/112 just now", ["within one week"]),
])
def test_a_very_high_reading_that_is_typed_in_gets_advice_not_a_scenario(message, words, chat, ai):  # noqa: F811
    body = chat.ask(message)
    assert all(word in body["reply"] for word in words) and "Do you want to see" not in body["reply"] and body["what_if_turn"] is None and body["suggested_questions"] == [] and ai == []


def test_just_below_the_very_high_band_is_offered_as_usual(chat):  # noqa: F811
    assert "Do you want to see" in chat.ask("my bp is 179/109")["reply"]
