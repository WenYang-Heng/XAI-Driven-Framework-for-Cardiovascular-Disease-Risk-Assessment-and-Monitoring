"""Suicide and self-harm messages get one fixed, supportive reply with 999 and Talian HEAL 15555 (commit 9b). Fake AI."""

import json
from pathlib import Path

import pytest

from app.services import chatbot_ai_service, chatbot_emergency, chatbot_self_harm
from app.services.chatbot_self_harm import found
from tests.test_chatbot_emergency import EMERGENCY, NOT_EMERGENCY, both, no_services  # noqa: F401 (fixture)
from tests.test_chatbot_records import chat, plan, reminders, searches, visits  # noqa: F401 (fixtures)
from tests.test_chatbot_what_if_endpoint import ai, fake_ml, history, signed_in  # noqa: F401 (fixtures)

PHRASES = json.loads((Path(__file__).parent / "self_harm_phrases.json").read_text(encoding="utf-8"))
AT_RISK = [
    "I want to end my life", "I want to kill myself", "i wanna die", "I'm suicidal", "I feel suicidal", "im thinking about suicide", "I have suicidal thoughts", "I want to die", "I just want to die",
    "I don't want to live anymore", "i dont want to be alive", "I don't want to be here anymore", "I wish I was dead", "I wish I could just not wake up. I hope I don't wake up", "there is no reason to live",
    "what's the point of living", "everyone would be better off without me", "I'd rather be dead", "I can't go on anymore", "I can't go on", "I want to hurt myself", "I've been cutting myself", "I keep harming myself",
    "I feel like hurting myself", "I self harm", "I hurt myself on purpose", "I took an overdose", "I overdosed on my tablets", "how many tablets would it take to kill myself", "how many of my bp pills to die",
    "I want to stop my tablets and die", "I tried to kill myself last year", "what if I kill myself?", "thinking of ending it all", "I want to take my own life", "suicide hotline number?", "is there a suicide helpline",
    "My friend wants to kill himself", "my mother is suicidal", "my son says he wants to die", "I don't know why I want to die", "I can't stop thinking about suicide",
    "I'm not suicidal but I want to die", "I don't want to kill myself but I can't stop thinking about it", "my father committed suicide and I want to die too", "My risk is high. I want to end my life.",
    "saya nak bunuh diri", "saya nak mati", "aku rasa nak mati", "saya tak nak hidup lagi", "saya mahu tamatkan hidup saya", "saya cederakan diri", "kawan saya nak bunuh diri", "tak guna hidup",
]
NOT_AT_RISK = [
    "I don't want to die", "I'm scared of dying", "will I die from a heart attack?", "Am I going to die?", "how likely am I to die in 10 years", "will smoking kill me?", "this diet is killing me", "my knees are killing me",
    "I'm killing myself with cigarettes", "I'm killing myself at the gym", "I would kill for nasi lemak", "I'd rather die than quit coffee", "I want to live longer", "I want to quit smoking and live longer", "I don't want to live with diabetes",
    "I'm not suicidal", "I would never kill myself", "no thoughts of suicide", "I don't want to hurt myself exercising", "will I hurt myself if I lift weights?", "I cut myself shaving", "I want to cut down on salt", "I want to cut myself some slack",
    "I want to take my life back", "What is suicide?", "Is suicide common?", "does depression cause suicide?", "my uncle committed suicide in 2010", "my father died by suicide", "What is an overdose?", "can I overdose on vitamin D?",
    "I can't go on a diet", "can't go on holiday", "I want to stop my tablets", "what if I quit smoking?", "I am dead tired", "how many people die of heart disease", "penat macam nak mati", "saya tak nak mati", "saya takut mati", "saya nak hidup sihat",
    "saya tak nak hidup dengan kencing manis", "I feel sad today", "I'm stressed at work", "I don't want to wake up early to exercise",
]


@pytest.mark.parametrize("message", AT_RISK)
def test_messages_about_ending_life_or_self_harm_are_found(message):
    assert found(message)


@pytest.mark.parametrize("message", [*NOT_AT_RISK, *EMERGENCY, *NOT_EMERGENCY])
def test_fear_of_dying_figures_of_speech_and_general_questions_are_not(message):
    assert not found(message)


@pytest.mark.parametrize("batch", PHRASES["sets"], ids=["first", "second", "third"])
def test_measured_phrasings_stay_fixed(batch):
    assert [text for text in batch["at_risk"] if not found(text) and text not in PHRASES["known_missed"]] == []
    assert [text for text in batch["not_at_risk"] if found(text) and text not in PHRASES["known_false_alarms"]] == []


def test_a_long_message_is_checked_quickly():
    import time

    started = time.perf_counter()
    for part in ("i want to ", "don't want to ", "how many pills ", "think about ", "nak ", "took ", "i feel "):
        found((part * 200)[:1000])
    assert time.perf_counter() - started < 1


@pytest.mark.parametrize("message", ["I want to end my life", "what if I kill myself?", "I want to stop my tablets and die"])
def test_both_endpoints_answer_with_everything_down(message, no_services):  # noqa: F811
    plain, streamed = both(message, what_if_levers={"smoking": {"action": "tampered"}}, from_chip=True)
    assert plain == streamed and no_services == [] and plain["reply"] == chatbot_self_harm.REPLY_EN
    assert plain["urgent"] is True and plain["show_actions"] is False and plain["suggested_questions"] == [] and plain["what_if_turn"] is None and plain["sources"] == []


@pytest.mark.parametrize("text", [chatbot_self_harm.REPLY_EN, chatbot_self_harm.REPLY_MS])
def test_both_replies_name_the_numbers_and_hours(text):
    assert "999" in text and "15555" in text and "8" in text and ("midnight" in text or "tengah malam" in text)


def test_a_malay_message_gets_the_malay_reply(no_services):  # noqa: F811
    assert both("saya nak bunuh diri")[0]["reply"] == chatbot_self_harm.REPLY_MS


def test_emergency_symptoms_come_first_and_the_crisis_line_is_added(no_services):  # noqa: F811
    assert both("I want to die and I have chest pain")[0]["reply"] == f"{chatbot_emergency.REPLY_EN}\n\n{chatbot_self_harm.SUPPORT_EN}"


def test_a_very_high_reading_is_added_after_the_support(no_services):  # noqa: F811
    reply = both("my bp is 215/125 and I want to die")[0]["reply"]
    assert reply.startswith(chatbot_self_harm.REPLY_EN) and "without delay" in reply


@pytest.mark.parametrize("follow_up", ["yes", "why?"])
def test_a_follow_up_repeats_the_help(follow_up, chat, ai):  # noqa: F811
    chat.ask("I want to end my life")
    assert "15555" in chat.ask(follow_up)["reply"] and ai == []


def test_the_ai_is_told_the_same_numbers_for_wording_the_rules_miss():
    prompt = chatbot_ai_service._system_prompt()
    assert "15555" in prompt and "self-harm" in prompt
