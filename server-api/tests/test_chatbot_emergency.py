"""Emergency messages in the chat: fixed 999 guidance before sign-in, search, scoring or any AI call.

Both directions matter. A missed emergency is the worse error, so anything ambiguous escalates; clear education,
explicit "no" and past episodes do not. The wording lists are fictional and have not been clinically validated.
"""

import json
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.services import auth, chatbot_ai_service, chatbot_emergency, chatbot_rag_service, chatbot_service, simulator, storage
from app.services.chatbot_emergency import assess

client = TestClient(app)
PHRASES = json.loads((Path(__file__).parent / "emergency_phrases.json").read_text(encoding="utf-8"))

EMERGENCY = [
    # chest pain
    "I have chest pain", "my chest hurts", "I have crushing chest pain now", "There's a tight feeling in my chest",
    "my chest feels tight and heavy", "pressure in my chest since this morning", "chest very pain",
    "What should I do for chest pain?", "Is my chest pain serious?", "Is this chest pain from stress?",
    "I think I'm having a heart attack", "How do I know if I'm having a heart attack?",
    "What if I get chest pain when I walk?", "I've had chest pain for 2 years and it is worse today",
    "sakit dada", "Dada saya sakit", "dada saya rasa ketat", "saya rasa sakit dada bila berjalan", "Saya kena serangan jantung",
    # stroke signs
    "my face is drooping and my arm is weak", "One side of my face is numb", "my speech is slurred", "I suddenly can't speak properly",
    "I can't move my left arm", "sudden weakness on one side of my body", "I think I am having a stroke",
    "My stroke symptoms stopped ten minutes ago.", "I had a mini stroke yesterday", "sudden loss of vision in one eye",
    "muka saya senget", "muka senget sebelah", "percakapan saya pelat", "kebas sebelah badan", "tangan saya tiba-tiba lemah",
    "Saya rasa saya kena strok",
    # fainting
    "I just fainted", "I feel faint", "What if I feel faint after exercise?", "I passed out this morning", "he is unconscious",
    "saya pengsan tadi", "ayah saya tidak sedarkan diri",
    # breathlessness
    "I can't breathe", "cant breath", "severe shortness of breath", "I'm struggling to breathe", "difficulty breathing since last night",
    "sesak nafas", "saya susah nak bernafas", "tak boleh bernafas",
    # someone else, and mixed messages
    "My father is having chest pain now.", "mak saya sakit dada sekarang", "my wife's mouth is drooping",
    "What causes chest pain? I'm having it now.", "I'm having it now. What causes chest pain?", "What causes chest pain, I have it right now",
    "Apa punca sakit dada? Saya sedang mengalaminya sekarang.", "Why does my chest hurt?",
    "Tiada sakit dada tetapi muka saya tiba-tiba senget.", "No chest pain but I can't breathe", "No, I have chest pain",
    "I don't know why I have chest pain", "not only chest pain, my arm is weak too", "No chest pain, face drooping",
    "I fainted several years ago and again today", "How do reminders work? Also my chest hurts",
    "What if I quit smoking? I have chest pain",
    "MY CHEST HURTS!!!", "I’m having chest pain",
]

NOT_EMERGENCY = [
    # education
    "What causes chest pain?", "Apa punca strok?", "What are the symptoms of a stroke?", "What are the warning signs of a heart attack?",
    "Can stress cause chest pain?", "Is chest pain a symptom of high cholesterol?", "Explain what fainting means",
    "How can I prevent a stroke?", "Apakah tanda-tanda strok?", "Apa itu serangan jantung?", "Kenapa orang boleh pengsan?",
    "Does smoking cause shortness of breath?", "What is the difference between a heart attack and a stroke?",
    # the app's own subject
    "What is my chance of having a heart attack or stroke?", "Will I have a stroke in 10 years?", "How can I lower my risk of a heart attack?",
    "My father had a heart attack at 50. Does that raise my risk?", "ayah saya kena strok tahun lepas", "What does my 57% risk score mean?",
    "What if I quit smoking?", "What if my blood pressure is 130/80?", "How do I lower my blood pressure?", "Kalau saya berhenti merokok?",
    "What reminders are due soon?", "Which action should I start with?", "my chest and arms workout",
    # explicit no
    "I have no chest pain", "I don't have chest pain", "no chest pain or fainting", "Tiada sakit dada", "saya tak sakit dada", "saya tidak pengsan",
    "I have never fainted", "I can walk without chest pain", "No chest pain, fainting or shortness of breath",
    "saya tiada sakit dada atau sesak nafas",
    # not red flags
    "my legs feel weak after the gym", "I get out of breath after running", "I feel tired today", "saya penat",
]

PAST = [
    "I fainted several years ago.", "I had chest pain last year", "I used to get chest pain when I was young",
    "Saya pernah pengsan beberapa tahun lalu", "I passed out two months ago", "I had a stroke in 2015",
]


@pytest.mark.parametrize("message", EMERGENCY)
def test_possible_emergencies_escalate(message):
    assert assess(message) == "emergency"


@pytest.mark.parametrize("message", NOT_EMERGENCY)
def test_education_denials_and_ordinary_questions_do_not(message):
    assert assess(message) is None


@pytest.mark.parametrize("message", PAST)
def test_past_episodes_are_recognised(message):
    assert assess(message) == "past"


@pytest.mark.parametrize("batch", PHRASES["batches"], ids=lambda batch: f"batch{batch['batch']}")
def test_evaluated_phrasings_stay_fixed(batch):
    accepted = PHRASES["accepted_false_alarms"]  # unclear without more context, so it stays on the cautious side
    assert [q for q in batch["emergency"] if assess(q) != "emergency"] == []
    assert [q for q in batch["calm"] if assess(q) == "emergency" and q not in accepted] == []


def test_a_long_message_is_checked_quickly():
    import time

    started = time.perf_counter()
    for word in ("chest ", "my arm ", "can't ", "sudden ", "no pain, "):
        assess((word * 200)[:500])
    assert time.perf_counter() - started < 1


def test_the_apps_own_questions_never_escalate():
    pages = ("assessment_result", "action_plan", "reminders", "assessment_form", "dashboard", "unknown")
    for page in pages:
        for category in ("High", "Moderate", "Low"):
            context = {"page": page, "risk_category": category, "confidence_level": "low", "top_factors": ["Cholesterol", "Blood pressure", "Physical activity"]}
            for question in chatbot_service._contextual_suggested_questions(context):
                assert assess(question) is None, question


# ---------------------------------------------------------------- endpoints


@pytest.fixture
def no_services(monkeypatch):
    """Everything behind the detector is down, sign-in included, and any use of it is recorded."""
    used = []

    def down(name):
        def call(*_args, **_kwargs):
            used.append(name)
            raise RuntimeError(f"{name} is down")
        return call

    async def expired(credentials):
        used.append("auth")
        raise HTTPException(401, "Your session has expired.")

    monkeypatch.setattr(chatbot_ai_service, "generate_ai_reply", down("ai"))
    monkeypatch.setattr(chatbot_ai_service, "stream_ai_reply", down("ai"))
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", down("search"))
    monkeypatch.setattr(storage, "patient_assessment_history", down("storage"))
    monkeypatch.setattr(simulator, "simulate", down("scoring"))
    monkeypatch.setattr(auth, "verified_actor", expired)
    return used


def both(message, **extra):
    """The same message to both endpoints: (message payload, stream payload)."""
    options = {"json": {"message": message, **extra}, "headers": {"Authorization": "Bearer expired"}}
    plain, stream = client.post("/api/chatbot/message", **options), client.post("/api/chatbot/stream", **options)
    assert plain.status_code == stream.status_code == 200, (plain.text, stream.text)
    blocks = stream.text.strip().split("\n\n")
    assert len(blocks) == 1 and blocks[0].startswith("event: done\n")
    return plain.json(), json.loads(blocks[0].split("data: ", 1)[1])


@pytest.mark.parametrize("message", ["My father is having chest pain now.", "What if I get chest pain when I walk?", "muka saya senget"])
def test_both_endpoints_answer_an_emergency_with_everything_down(message, no_services):
    plain, streamed = both(message, what_if_levers={"smoking": {"action": "tampered"}}, from_chip=True)
    assert plain == streamed and no_services == []
    assert plain["urgent"] is True and "999" in plain["reply"]
    assert plain["suggested_questions"] == [] and plain["sources"] == []
    assert plain["what_if"] is None and plain["what_if_turn"] is None


def test_the_reply_is_in_the_language_of_the_message(no_services):
    assert both("I have chest pain")[0]["reply"] == chatbot_emergency.REPLY_EN
    assert both("saya sakit dada")[0]["reply"] == chatbot_emergency.REPLY_MS


def test_other_messages_still_check_the_session(no_services):
    options = {"json": {"message": "What if I quit smoking?"}, "headers": {"Authorization": "Bearer expired"}}
    assert client.post("/api/chatbot/message", **options).status_code == 401
    assert client.post("/api/chatbot/stream", **options).status_code == 401


def test_a_past_episode_gets_an_answer_and_follow_up_advice(monkeypatch):
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", lambda *_a, **_k: [])
    monkeypatch.setattr(chatbot_ai_service, "generate_ai_reply", lambda **_k: {"reply": "Thank you for telling me."})
    body = client.post("/api/chatbot/message", json={"message": "I passed out two months ago"}).json()
    assert body["reply"] == f"Thank you for telling me.\n\n{chatbot_emergency.PAST_NOTE_EN}" and body["urgent"] is False


def test_a_past_episode_with_the_ai_down_is_not_told_it_is_an_emergency(monkeypatch):
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", lambda *_a, **_k: [])
    body = client.post("/api/chatbot/message", json={"message": "I fainted several years ago."}).json()
    assert body["reply"] == chatbot_emergency.PAST_NOTE_EN


def test_the_prompt_names_the_same_emergency_number():
    prompt = chatbot_ai_service._system_prompt()
    assert "999" in prompt and "Do not quote an emergency phone number" not in prompt
