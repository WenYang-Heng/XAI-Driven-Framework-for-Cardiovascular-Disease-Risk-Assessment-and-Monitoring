"""A very high blood pressure reported in the chat gets the fixed advice before anything else in the message (commit 9a).
Fictional readings, fake AI."""

import pytest

from app.services import chatbot_readings
from app.services.chatbot_readings import MEDICINE_NOTE, current_high_reading
from tests.test_chatbot_emergency import both, no_services  # noqa: F401 (fixture)
from tests.test_chatbot_records import Chat, chat, check_in, plan, reminders, searches, visits  # noqa: F401 (fixtures)
from tests.test_chatbot_what_if_endpoint import ai, fake_ml, history, signed_in  # noqa: F401 (fixtures)

URGENT = [
    "my bp is 215/125", "my bp is 215/125?", "My BP is 215/125, what should I do?", "my bp is 215/125 and I stopped taking my tablets",
    "I stopped taking my tablets and my bp is 215/125", "I skipped my medicine, bp 215/125", "bp 215/125", "215/125", "215/125 what now", "it's 215/125",
    "My blood pressure is 215 over 125", "blood pressure reading 215 / 125 mmHg", "bp 215-125 just now", "my bp is 215 125", "My blood presure is 215/125",
    "my top number is 215", "systolic 212", "my diastolic is 125", "bottom number 122 today", "my bp is 215 and I feel fine", "my bp now 150/122",
    "Is it dangerous that my bp is 215/125?", "why is my bp 215/125?", "what does my bp of 215/125 mean?", "Can I exercise with bp 215/125?", "should I go to hospital? bp 215/125",
    "What should I do if my BP is 215/125?", "do I need to see a doctor if my bp is 215/125", "Is it safe to walk at 215/125?",
    "my bp is 215/125, what if I quit smoking?", "What if I quit smoking? My bp is 215/125.", "What if I quit smoking, my bp is 215/125 now", "my bp is 215/125 and what would happen to my risk if I lose 5 kg?",
    "my bp was 215/125 this morning", "my bp was 215/125 yesterday", "I measured 215/125 at the pharmacy", "just got 215/125 on my machine", "the machine says 215/125",
    "last year my bp was 130/80, now 215/125", "my bp was 130/80 before but now it is 215/125", "my bp went from 130/80 to 215/125", "my bp has been 215/125 since last month",
    "I was diagnosed two years ago and my bp is 215/125", "how do I get my bp down from 215/125 to 130/80?", "my bp is not 130/80, it is 215/125",
    "What does 215/125 mean? That is my reading.", "When is my next appointment? My bp is 215/125", "what is my latest risk, my bp is 215/125", "remind me to call the doctor, my bp is 215/125",
    "my doctor said my bp is 215/125", "tekanan darah saya 215/125", "bp saya 215/125, apa patut saya buat?", "my cholesterol is 240 and my bp is 215/125", "my bp is 215/125\nshould i be worried",
    "my bp is 270/150",
    # second set, written after the rules: first run 40 of 44 found, 2 of 21 false alarms ("two fifteen over 125" and an address stay wrong)
    "clinic nurse took my bp and it was 218/121", "Just checked and I'm at 211/118", "i forgot my amlodipine, reading is 213/122", "My bp's 215/125", "BP=215/125", "it was 215/125 when i checked",
    "I would like to know what to do, my bp is 215/125", "if i remember right my bp is 215/125", "my wife checked my bp and it is 215/125", "is 215/125 ok for me", "my bp jumped from 140/90 to 215/125",
    "bp 215/125 since 2 days ago", "I have been taking my tablets but bp still 215/125", "my systolic is 215 and diastolic is 125", "top 215 bottom 125", "upper reading 215 lower reading 125", "sys 215 dia 125",
    "How can I lower my bp? It is 215/125", "my last bp reading was 215/125", "what if I stop my tablets? my bp is 215/125", "Tekanan darah 215/125, bahaya ke?", "my bp isn't normal 215/125",
]
VERY_HIGH = [
    "my bp is 185/95", "my bp is 185/95, can I exercise?", "bp 150/112 just now", "My BP is 182/100 and I want to stop my tablets", "can I jog if my bp is 185/95?", "my bp is 180/90", "my bp is 170/110",
]
SOMEONE_ELSE = ["my father's bp is 215/125", "my mum has a bp of 215/125, what should she do?", "my husband's blood pressure is 215/125 and he stopped his tablets"]
NOT_NOW = [
    # what-ifs
    "What if my BP reached 215/125?", "what if my bp is 215/125", "What would happen to my risk if my bp was 215/125?", "suppose my bp is 215/125", "how about bp 215/125", "calculate my risk with bp 215/125",
    "What if I gain 5 kg and my bp goes to 215/125?", "what if my bp dropped from 215/125 to 130/80", "kalau bp saya 215/125, berapa risiko saya?",
    # past
    "my bp was 215/125 last year", "Last year, my bp was 215/125", "my bp used to be 215/125", "In 2019 my bp was 215/125", "my bp was 215/125 before I started treatment", "my bp was 215/125 but now it is 130/80",
    "my bp went down from 215/125 to 130/80", "my bp was 215/125 when I was pregnant", "my father's bp was 215/125 before his stroke", "bp now 130/80, it was 215/125 last week",
    "In the past I had 215/125", "at my last check-in my bp was 215/125", "when i was 40 my bp was 215/125", "my bp reading was 215/125 two months ago", "My bp came down to 130/80 from 215/125",
    # denied
    "my bp is not 215/125", "my bp has never been 215/125", "it has never gone above 180/110",
    # general
    "What does 215/125 mean?", "Is 180/110 dangerous?", "Why is 180/110 dangerous?", "Explain 215/125", "What is a hypertensive crisis, 180/120?", "The guideline says 180/110 needs a doctor", "Should people with 215/125 exercise?",
    "What does 215/125 mean? My bp is 130/80.", "my doctor told me to go to hospital if my bp is above 215/125",
    "could a bp of 215/125 cause a stroke?", "what bp is dangerous, 180/110 or 200/120?", "if my bp ever reaches 215/125 will the app warn me", "is there a reminder for bp over 180/110?",
    # under the band, or not blood pressure
    "my bp is 128/82", "my bp is 179/109", "What was my last BP reading?", "I want to lower my bp to 125", "how to lower bp to 125?", "my cholesterol is 240", "I take 200/125 mg", "my bp tablet is 200 mg", "I weigh 190", "my bp is 125",
    "i walk 200 steps, bp 120/80", "What if I lose 5 kg?", "I weigh 125 kg and my bp is 130/80",
]


@pytest.mark.parametrize("message", URGENT)
def test_the_highest_band_is_found(message):
    reading = current_high_reading(message)
    assert reading is not None and reading.urgent and not reading.someone_else


@pytest.mark.parametrize("message", VERY_HIGH)
def test_the_very_high_band_is_found(message):
    reading = current_high_reading(message)
    assert reading is not None and not reading.urgent and "within one week" in reading.text and "don't start new exercise" in reading.text


@pytest.mark.parametrize("message", SOMEONE_ELSE)
def test_someone_elses_reading_gets_the_same_advice_for_them(message):
    reading = current_high_reading(message)
    assert reading is not None and reading.someone_else and "take them to a clinic or emergency department now" in reading.text


@pytest.mark.parametrize("message", NOT_NOW)
def test_what_ifs_the_past_and_general_questions_are_left_alone(message):
    assert current_high_reading(message) is None


# ---------------------------------------------------------------- endpoints


@pytest.mark.parametrize("message", ["my bp is 215/125", "my bp is 215/125?", "My BP is 215/125, what should I do?", "my bp is 215/125 and I stopped taking my tablets"])
def test_both_endpoints_give_urgent_advice_with_everything_down(message, no_services):  # noqa: F811
    plain, streamed = both(message, what_if_levers={"smoking": {"action": "tampered"}})
    assert plain == streamed and no_services == []
    assert plain["urgent"] is True and plain["show_actions"] is False and plain["suggested_questions"] == [] and plain["what_if_turn"] is None
    assert plain["reply"].startswith("If your blood pressure is 215/125 mmHg now, you need medical review without delay.") and "999" in plain["reply"]


def test_a_stopped_medicine_is_added_after_the_urgent_advice(no_services):  # noqa: F811
    assert both("my bp is 215/125 and I stopped taking my tablets")[0]["reply"].endswith(MEDICINE_NOTE)
    assert MEDICINE_NOTE not in both("my bp is 215/125")[0]["reply"]


def test_symptoms_still_come_before_the_reading(no_services):  # noqa: F811
    for message in ("My BP is 215/125 and I have chest pain", "my bp is 185/95 and my face is drooping"):
        assert "Call 999 now" in both(message)[0]["reply"]


def test_the_exercise_limit_with_everything_down(no_services):  # noqa: F811
    plain, streamed = both("my bp is 185/95, can I exercise?")
    assert plain == streamed and no_services == [] and plain["urgent"] is False and "don't start new exercise" in plain["reply"]


def test_an_old_symptom_in_the_same_message_keeps_its_note(no_services):  # noqa: F811
    reply = both("I fainted several years ago. My bp is 215/125")[0]["reply"]
    assert "without delay" in reply and "tell your doctor about that past episode" in reply


def test_the_other_paths_are_unchanged(chat, ai):  # noqa: F811
    assert "Do you want to see" in chat.ask("my bp is 128/82")["reply"]
    assert "in your check-in on" in chat.ask("What was my last BP reading?")["reply"]
    assert "Please don't stop" in chat.ask("i stopped taking my bp tablets")["reply"] and ai == []
    card = chat.ask("What if my BP reached 215/125?")
    assert card["what_if"]["levers"] == {"blood_pressure": {"systolic": 215.0, "diastolic": 125.0}}
    assert any(item["severity"] == "danger" for item in card["what_if"]["warnings"]) and ai == []


def test_a_past_high_reading_is_not_offered_as_a_change(chat):  # noqa: F811
    body = chat.ask("my bp was 215/125 last year")
    assert "Do you want to see" not in body["reply"] and body["what_if_turn"] is None and body["urgent"] is False


@pytest.mark.parametrize("follow_up", ["yes", "why?", "what else?"])
def test_a_follow_up_to_it_repeats_the_advice(follow_up, chat, ai):  # noqa: F811
    chat.ask("my bp is 215/125")
    assert "without delay" in chat.ask(follow_up)["reply"] and ai == []


def test_a_long_message_is_read_quickly():
    import time

    started = time.perf_counter()
    for part in ("my bp is 215/125 and ", "215 ", "what if bp ", "from 215/125 to ", "not ", "i "):
        chatbot_readings.current_high_reading((part * 250)[:1000])
    assert time.perf_counter() - started < 1
