"""The next questions under a reply: proposed by the AI, checked by the app, filled up with fixed ones. Fictional patients, fake AI."""

import pytest

from app.services import chatbot_lookups, chatbot_suggestions, chatbot_what_if, storage
from app.services.chatbot_suggestions import fits, hold_back, split
from tests.conftest import USER
from tests.test_chatbot_conversation import says
from tests.test_chatbot_records import AGE, SMOKING, factor, ai_down, chat, check_in, plan, reminders, searches, visits  # noqa: F401 (fixtures)
from tests.test_chatbot_what_if_endpoint import ai, ask, events, fake_ml, history, signed_in  # noqa: F401 (fixtures)
from tests.test_chatbot_what_if_sequence import client

REPLY = "The walk is the hardest one to fit in. A shorter one still counts."
LINE = "\n[[What's an easier version? | Can I swap it for something else? | Is walking twice a week still worth it?]]"
NEXT = ["What's an easier version?", "Can I swap it for something else?", "Is walking twice a week still worth it?"]


def test_the_ais_questions_are_offered_and_its_line_is_hidden(chat, monkeypatch):  # noqa: F811
    says(monkeypatch, REPLY + LINE)
    body = chat.ask("why is the walk in my plan?")
    assert body["reply"] == REPLY and body["suggested_questions"] == NEXT


def test_no_part_of_the_line_is_streamed(signed_in, history, plan, fake_ml, ai, monkeypatch):  # noqa: F811
    history[0] = check_in()
    for size in (1, 3, 7, 200):
        text = REPLY + LINE
        monkeypatch.setattr("app.services.chatbot_ai_service.stream_ai_reply", lambda size=size, **_k: iter([text[i:i + size] for i in range(0, len(text), size)]))
        found = events(client.post("/api/chatbot/stream", json={"message": "explain my plan"}).text)
        assert "".join(data["text"] for name, data in found if name == "delta").strip() == REPLY and found[-1][1]["suggested_questions"] == NEXT


@pytest.mark.parametrize("question", [
    "Should I stop my tablets?", "What dose should I take?", "Can you book an appointment for me?", "Can you set a reminder?",  # medicine, or for the app to act
    "Who won the football?", "How do I fix my car?", "hello?", "Why?", "What if my bp is 215/125?", "Is 45 minutes enough?",  # not for this chat, or a number nobody gave
    "Is it good? And why?", "x" * 90 + "?", "What if the moon was closer?",
])
def test_a_proposal_that_does_not_fit_is_dropped(question):
    assert not fits(question, "walk 10 minutes", [], True, True)


@pytest.mark.parametrize("question", ["What if I lose 5 kg?", "Is 10 minutes enough?", "How much salt is too much?", "Which action helps most with weight?", "What's an easier version?"])
def test_ordinary_proposals_fit(question):
    assert fits(question, "walk 10 minutes", [], True, True)


def test_a_what_if_is_only_offered_when_signed_in():
    assert not fits("What if I lose 5 kg?", "", [], False, False)


def test_what_was_asked_is_not_offered_again(chat, monkeypatch):  # noqa: F811
    says(monkeypatch, "Fine.\n[[How can I eat less salt? | how can i eat less salt | How much salt is in soy sauce?]]")
    chat.ask("How can I eat less salt?")
    offered = chat.ask("What is a healthy plate?")["suggested_questions"]
    assert "How much salt is in soy sauce?" in offered and not any("eat less salt" in item.lower() for item in offered) and len(set(offered)) == len(offered) == 3


def test_exercise_is_not_suggested_while_it_is_off(chat, monkeypatch):  # noqa: F811
    storage._care_directives[USER] = {"patient_id": USER, "doctor_id": "doc-1", "exercise_clearance": "none", "foods_to_avoid": ["banana"]}
    says(monkeypatch, "Fine.\n[[How far should I walk? | Is banana good for me? | How much salt is in soy sauce?]]")
    offered = chat.ask("How can I eat less salt?")["suggested_questions"]
    assert "How much salt is in soy sauce?" in offered and not any(word in " ".join(offered).lower() for word in ("walk", "banana", "exercise", "activity"))


# ---------------------------------------------------------------- fixed ones


@pytest.mark.parametrize("message,first", [
    ("Show me my plan", "Which action helps me quit smoking?"), ("What is my latest risk?", "How does smoking damage my heart?"), ("What reminders do I have?", "What should I do today?"),
    ("When is my next appointment?", "What should I ask my doctor at my next visit?"), ("How can I lower my cholesterol?", "What foods help with cholesterol?"),
])
def test_without_the_ai_they_fit_the_question(message, first, chat, ai_down):  # noqa: F811
    offered = chat.ask(message)["suggested_questions"]
    assert offered[0] == first and len(offered) == 3


def test_they_know_where_the_patient_stands(chat, history, plan, ai_down):  # noqa: F811
    history[0] = check_in(factors=[AGE, SMOKING])
    assert "What if I quit smoking?" in chat.ask("What is my latest risk?")["suggested_questions"]
    plan.clear()
    assert chat.ask("Show me my plan")["suggested_questions"][0] == "How do I create an action plan?"
    history.clear()
    assert chat.ask("What is my latest risk?")["suggested_questions"][0] == "How do I take the risk assessment?"


def test_every_fixed_question_can_be_answered():
    fixed = {text for row in chatbot_suggestions._PATH for text in row[1:] if text} | {text for _, items in chatbot_suggestions._HABITS for text in items} | set(chatbot_suggestions._BASICS) | {text for more in chatbot_suggestions._MORE for text in more} | set(chatbot_suggestions._ARTERIES[1])
    assert [text for text in fixed if not fits(text, "", [], False, True, ["smoking", "weight", "cholesterol", "blood pressure", "blood sugar"])] == []
    assert all(chatbot_what_if.parse(text).levers for text in (row[3] for row in chatbot_suggestions._PATH) if text)
    assert chatbot_lookups.find("Why is my risk at this level?") == "why_risk" and chatbot_lookups.find("Why does my plan have these actions?") is None


def test_nothing_is_offered_with_an_urgent_saved_reading(chat, history, ai):  # noqa: F811
    history[0] = check_in(systolic_bp=215)
    assert chat.ask("How can I eat less salt?")["suggested_questions"] == []


def test_the_hidden_line_is_read_safely():
    assert split("Hi.\n[[One? | cut off")[1] == ["One?"] and split("No line here.") == ("No line here.", [])
    tail: list[str] = []
    assert "".join(hold_back(["See [1] and ", "[", "2]. ", "[", "[A? | B?]]"], tail)) == "See [1] and [2]. " and split("".join(tail))[1] == ["A?", "B?"]


def test_they_lead_from_understanding_to_the_patient_to_what_to_do(chat, history, ai_down):  # noqa: F811
    history[0] = check_in(factors=[AGE, factor("cholesterol", "Total cholesterol 200 mg/dL or higher", 2)])
    first = chat.ask("What is cholesterol?")["suggested_questions"]
    assert first == ["What does high cholesterol do to my arteries?", "What is the difference between total cholesterol and LDL?", "Is my cholesterol raising my risk?"]
    second = chat.ask(first[0])["suggested_questions"]
    assert second == ["What is the difference between total cholesterol and LDL?", "Is my cholesterol raising my risk?", "What if my cholesterol was normal?"]
    third = chat.ask(second[1])
    assert "Total cholesterol 5.2 mmol/L" in third["reply"] and third["suggested_questions"][0] == "What if my cholesterol was normal?"


def test_a_factor_that_is_not_theirs_is_not_turned_into_a_scenario(chat, ai_down):  # noqa: F811
    offered = chat.ask("Why is high cholesterol bad?")["suggested_questions"]  # this patient's estimate is raised by smoking
    assert "Is my cholesterol raising my risk?" in offered and "What if my cholesterol was normal?" not in offered


@pytest.mark.parametrize("message", ["Is my cholesterol raising my risk?", "Is smoking raising my risk?", "What raises my risk the most?", "Does my weight affect my risk?"])
def test_asking_whether_a_factor_is_theirs_uses_their_result(message, chat, ai):  # noqa: F811
    chat.ask(message)
    assert "raising_it_biggest_first" in ai[-1]["page_context"]["patient"]
