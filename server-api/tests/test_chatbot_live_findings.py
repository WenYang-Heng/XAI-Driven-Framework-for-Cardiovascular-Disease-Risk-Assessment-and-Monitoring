"""What the live check of 2026-12-23 showed (commit 14d): replies appear as they are written, limits belong to advice and not to
explanations, and good next questions are kept. Fictional patient, fake AI."""

import json

import pytest

from app.services import chatbot_suggestions, storage
from tests.conftest import USER
from tests.test_chatbot_conversation import says
from tests.test_chatbot_next_questions import counted  # noqa: F401 (fixture)
from tests.test_chatbot_records import AGE, SMOKING, ai_down, chat, check_in, plan, reminders, searches, visits  # noqa: F401 (fixtures)
from tests.test_chatbot_teaching import ARTERIES, on_screen
from tests.test_chatbot_what_if_endpoint import ai, fake_ml, history, signed_in  # noqa: F401 (fixtures)
from tests.test_chatbot_what_if_sequence import outgoing

PRESSURE = "How does high blood pressure damage my heart?"


def limit(**limits):
    storage._care_directives[USER] = {"patient_id": USER, "doctor_id": "doc-1", **limits}


def told(call):
    return json.loads(outgoing(call)[0]["content"])["page_context"]


@pytest.mark.parametrize("limits", [{"exercise_clearance": "none"}, {"foods_to_avoid": ["banana"]}, {"exercise_clearance": "light"}])
@pytest.mark.parametrize("question", [ARTERIES, "How can I eat less salt?"])
def test_a_reply_under_a_limit_appears_as_it_is_written(question, limits, chat, monkeypatch):  # noqa: F811
    limit(**limits)
    says(monkeypatch, "Fat can build up in the walls. That makes less room for blood. Over time it can block the way.")
    if chat.path == "stream":
        assert len(on_screen(question)) > 4


@pytest.mark.parametrize("question", ["How can I lower my cholesterol?", "What foods help with cholesterol?", "Which foods raise blood sugar?", "What can people do to protect their arteries?", "Is walking good for the heart?"])
@pytest.mark.parametrize("bad", ["Try a 20-minute walk every day.", "Eat a banana at breakfast."])
def test_nothing_against_a_limit_is_ever_on_screen(question, bad, chat, monkeypatch):  # noqa: F811
    limit(exercise_clearance="none", foods_to_avoid=["banana"])
    says(monkeypatch, f"Small steps count. {bad} Then keep going.")
    states = on_screen(question) if chat.path == "stream" else [chat.ask(question)["reply"]]
    assert states[-1] and not any("20-minute walk" in state or "Eat a banana" in state for state in states)


@pytest.mark.parametrize("question", [PRESSURE, ARTERIES, "How does smoking damage my heart?"])
def test_an_explanation_says_nothing_of_their_limits(question, chat, ai, monkeypatch):  # noqa: F811
    limit(exercise_clearance="none", foods_to_avoid=["banana"])
    reply = chat.ask(question)["reply"]
    assert "limits" not in told(ai[-1]) and "exercise" not in reply.lower()


@pytest.mark.parametrize("question", ["What foods help with cholesterol?", "What can people do to protect their arteries?", "How can I lower my cholesterol?"])
def test_advice_still_hears_of_them(question, chat, ai):  # noqa: F811
    limit(foods_to_avoid=["banana"])
    chat.ask(question)
    assert "banana" in str(told(ai[-1])["limits"])


# ---------- next questions ----------


@pytest.mark.parametrize("asked,reply,proposal", [
    ("How does smoking damage my heart?", "Quitting helps the lining heal.", "What can make quitting easier?"),
    (ARTERIES, "Think of a road. Fatty buildup makes it narrower.", "What makes the buildup grow?"),
    (ARTERIES, "The lining gets irritated first.", "What irritates the lining?"),
])
def test_a_proposal_that_takes_up_a_word_of_the_reply_is_kept(asked, reply, proposal, chat, monkeypatch, counted):  # noqa: F811
    says(monkeypatch, f"{reply}\n[[{proposal}]]")
    assert chat.ask(asked)["suggested_questions"][0] == proposal and counted[-1]["rejected"] == "0"


def test_that_does_not_open_the_door_to_other_subjects(chat, monkeypatch, counted):  # noqa: F811
    says(monkeypatch, "Many people sleep badly and want better health. Smoking changes the lining.\n[[How can I sleep better? | What is blood pressure? | Why is my risk at this level? | What do people want?]]")
    chat.ask(ARTERIES)
    assert counted[-1]["shown_ai"] == "0"


def test_what_was_just_explained_is_not_offered(chat, monkeypatch, counted):  # noqa: F811
    says(monkeypatch, "These deposits are called **plaque**.\n[[What is plaque? | What is a blood clot?]]")
    offered = chat.ask(ARTERIES)["suggested_questions"]
    assert "What is plaque?" not in offered and offered[0] == "What is a blood clot?" and counted[-1]["reasons"] == "just_explained:1"


@pytest.mark.parametrize("questions,gone", [
    (["What does smoking actually do to my heart?"], "How does smoking damage my heart?"), ([ARTERIES, "What about smoking?"], "How does smoking damage my heart?"), (["Why is smoking so bad?", "Tell me more"], "How does smoking damage my heart?"),
    (["What happens when blood pressure is high?"], "Why is high blood pressure dangerous?"), (["How does cholesterol clog arteries?"], ARTERIES),
])
def test_the_same_question_in_other_words_is_not_offered_again(questions, gone, chat, history, ai_down):  # noqa: F811
    history[0] = check_in(factors=[AGE, SMOKING])
    for question in questions:
        offered = chat.ask(question)["suggested_questions"]
    assert offered and gone not in offered


def test_it_is_still_offered_after_what_it_is(chat, ai_down):  # noqa: F811
    assert chat.ask("What is cholesterol?")["suggested_questions"][0] == ARTERIES
    assert chatbot_suggestions.fixed(set(), "How can I quit smoking?", None, asked=["How can I quit smoking?"])[-2] == "How does smoking damage my heart?"
