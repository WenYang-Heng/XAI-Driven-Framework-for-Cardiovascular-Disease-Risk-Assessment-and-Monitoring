"""Teaching (stage 8, commit 14a): a general question gets no personal values, a personal one gets the right value, total
cholesterol never passes for LDL, and "simpler" or "tell me more" stays on the subject. Fictional patient, fake AI."""

import json

import pytest

from app.services import chatbot_rag_service, chatbot_teaching
from app.services.chatbot_router import asks_to_simplify
from tests.test_chatbot_what_if_endpoint import ai, fake_ml, history, history_item, signed_in  # noqa: F401 (fixtures)
from tests.test_chatbot_what_if_sequence import Chat, outgoing, show_in_chat

ARTERIES = "What does high cholesterol do to my arteries?"


@pytest.fixture(params=["message", "stream"])
def chat(request, signed_in, history, fake_ml, ai, monkeypatch):  # noqa: F811
    history[0] = history_item(systolic_bp=150, diastolic_bp=92, total_cholesterol=236)
    chat = Chat(request.param)
    chat.searches = []
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", lambda *a, **k: chat.searches.append((a[0], k)) or [])
    return chat


def context(call):
    return json.loads(outgoing(call)[0]["content"])["page_context"]


GENERAL = [
    "What is cholesterol?", ARTERIES, "How does high cholesterol affect my arteries?", "What is the difference between LDL and HDL?", "What is LDL?",
    "Why does cholesterol cause heart disease?", "How does smoking damage my heart?", "How does extra weight affect my heart?", "How does blood sugar affect my heart?",
    "Why is high blood pressure dangerous?", "What happens in my body when my blood pressure is high?", "Can you explain what a stroke is?", "How does plaque form?", "Can plaque be reversed?",
]
PERSONAL = {"How does my cholesterol affect my heart?": "236", "What does my cholesterol result mean?": "236", "Should I worry about my blood pressure?": "150/92", "How can I lower my cholesterol?": "236"}


@pytest.mark.parametrize("question", GENERAL)
@pytest.mark.parametrize("before", [None, "Why is my risk at this level?"])
def test_a_general_question_gets_nothing_personal(question, before, chat, ai):  # noqa: F811
    if before:
        chat.ask(before)
    chat.ask(question)
    known = context(ai[-1])
    assert "patient" not in known and "general question" in known["how_to_explain"]
    assert chat.searches[-1][1]["guidelines"] is True


@pytest.mark.parametrize("question,value", PERSONAL.items())
def test_a_personal_question_gets_that_value(question, value, chat, ai):  # noqa: F811
    chat.ask(question)
    known = context(ai[-1])
    assert value in json.dumps(known["patient"]) and "general question" not in known.get("how_to_explain", "")
    assert ("their LDL and HDL are not known" in json.dumps(known)) == ("cholesterol" in question)


def test_how_a_value_affects_their_risk_uses_the_saved_result(chat, ai):  # noqa: F811
    chat.ask("How does my cholesterol affect my risk?")
    assert "raising_it_biggest_first" in context(ai[-1])["patient"]


@pytest.mark.parametrize("saved,expected", [
    ({"total_cholesterol": 236}, "above normal (200 to 239 mg/dL)"), ({"total_cholesterol": 240}, "well above normal (240 mg/dL or more)"), ({"total_cholesterol": 199}, "in the normal range"),
    ({"total_cholesterol": None, "cholesterol_input_type": "category", "cholesterol_category": "normal"}, "normal (under 200 mg/dL)"),
])
def test_is_my_cholesterol_high_is_answered_by_the_app(saved, expected, chat, history, ai):  # noqa: F811
    history[0] = history_item(**saved)
    reply = chat.ask("Is my cholesterol high?")["reply"]
    assert expected in reply and "does not show whether your LDL" in reply and ai == []


@pytest.mark.parametrize("question", ["Is my LDL high?", "What is my LDL level?", "what's my HDL", "Do I have high LDL?"])
def test_ldl_is_never_made_from_total_cholesterol(question, chat, ai):  # noqa: F811
    reply = chat.ask(question)["reply"]
    assert "I don't have that number" in reply and "236 mg/dL" in reply and "not the same thing" in reply and ai == []


@pytest.mark.parametrize("text,bad", [
    ("Your LDL is normal.", True), ("That means your bad cholesterol level was fine.", True), ("Good news: your LDL cholesterol looks healthy.", True),
    ("The app cannot tell whether your LDL is high.", False), ("If your LDL is high, plaque can build up.", False), ("Your total cholesterol was 236 mg/dL.", False), ("Your LDL is not known.", False), ("LDL is often called bad cholesterol.", False),
])
def test_a_reply_that_states_their_ldl_is_refused(text, bad, chat, ai, monkeypatch):  # noqa: F811
    assert chatbot_teaching.invents_ldl(text) is bad


# ---------- the conversation goes on ----------

SIMPLER = ["Can you explain that more simply?", "I still don't get it", "I don't understand", "Explain it in simple words please", "Sorry, could you say that again in easier words for me?", "explain like I'm 12", "that's confusing"]


@pytest.mark.parametrize("question", SIMPLER)
def test_simpler_explains_the_same_thing_again(question, chat, ai):  # noqa: F811
    chat.ask("Why is my risk at this level?")
    chat.ask(ARTERIES)
    chat.ask(question)
    known = context(ai[-1])
    assert "different way" in known["how_to_explain"] and "patient" not in known
    # Searched with the subject, not with "simpler words".
    assert chat.searches[-1][0] == ARTERIES and chat.searches[-1][1]["previous_user_message"] is None
    assert any(item["content"] == ARTERIES for item in outgoing(ai[-1]))


def test_the_subject_survives_several_follow_ups(chat, ai):  # noqa: F811
    for question in (ARTERIES, "Can you explain that more simply?", "Tell me more"):
        chat.ask(question)
    known = context(ai[-1])
    assert "next part" in known["how_to_explain"] and "patient" not in known and chat.searches[-1][1]["previous_user_message"] == ARTERIES


def test_is_mine_high_takes_the_measurement_from_the_conversation(chat, ai):  # noqa: F811
    chat.ask(ARTERIES)
    calls = len(ai)
    assert "236 mg/dL" in chat.ask("Is mine high?")["reply"] and len(ai) == calls
    # What it means is personal; the next general question is general again, with the value out of the history too.
    chat.ask("What does that mean?")
    assert "236" in json.dumps(context(ai[-1])["patient"])
    chat.ask("How does plaque form?")
    assert "236" not in json.dumps(outgoing(ai[-1]))


def test_is_mine_high_after_ldl_is_about_ldl(chat):
    chat.ask("What is LDL?")
    assert "I don't have that number" in chat.ask("Is mine high?")["reply"]


@pytest.mark.parametrize("question", ["What about LDL?", "What about smoking?", "how about blood pressure"])
def test_what_about_after_an_explanation_explains_the_next_thing(question, chat, ai):  # noqa: F811
    chat.ask(ARTERIES)
    assert chat.ask(question)["what_if_turn"] is None and "patient" not in context(ai[-1])


def test_simpler_after_a_what_if_card_explains_the_score(chat, ai):  # noqa: F811
    show_in_chat(chat)
    assert "each with a fixed cut-off" in chat.ask("I don't understand")["reply"] and ai == []


@pytest.mark.parametrize("question", ["I don't understand my plan", "Explain cholesterol simply", "What is a simpler action in my plan?", "Is there a simple exercise?"])
def test_a_question_with_its_own_subject_is_not_a_request_to_simplify(question):
    assert not asks_to_simplify(question)


def test_a_question_about_an_action_is_not_a_general_lesson():
    assert not any(chatbot_teaching.is_concept(question) for question in ("What's an easier version?", "Why is that one first?", "What is the next step?", "Is it far?", "How do I lower my cholesterol?"))
    assert chatbot_teaching.is_concept("What is an arrhythmia?")


def test_limits_still_apply_to_a_general_question(chat, history, ai):  # noqa: F811
    history[0] = history_item(systolic_bp=190, diastolic_bp=125, total_cholesterol=236)
    chat.ask("Is exercise good for me?")
    assert ai == []


def test_the_guidance_holds_no_figures():
    """The number check takes any figure in the context for one the reply may use."""
    for question, concept, follow_up in ((ARTERIES, True, False), ("Tell me more", True, True), ("I don't understand", True, True)):
        assert not any(character.isdigit() for character in chatbot_teaching.guidance(question, concept, follow_up))


# ---------- finding the evidence ----------


def test_the_patients_words_find_the_clinical_passages(monkeypatch):
    """Keyword search only (no key, no request): "arteries" is "atherosclerosis" in the guidelines."""
    if chatbot_rag_service._load_guideline_index() is None:
        pytest.skip("the guideline index is not built here")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert chatbot_rag_service.retrieve_guidelines(ARTERIES) == []
    found = chatbot_rag_service.retrieve_guidelines(ARTERIES, keywords=chatbot_teaching.clinical_words(ARTERIES))
    assert found and any("atheroscl" in item["content"].lower() for item in found)
