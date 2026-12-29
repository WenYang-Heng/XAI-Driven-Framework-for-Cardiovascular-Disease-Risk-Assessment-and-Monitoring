"""The chat talks a plan or a result through with the AI: the conversation, the page and the saved facts go in, and a reply with a
wrong number or against a limit is replaced by the saved record. Fictional patients, fake AI."""

import json

import pytest

from app.services import chatbot_ai_service, chatbot_conversation, storage
from tests.conftest import USER
from app.models import ActionPlanPreferences
from tests.test_chatbot_records import AGE, factor, action, ai_down, chat, check_in, plan, reminders, searches, sent, visits  # noqa: F401 (fixtures)
from tests.test_chatbot_what_if_endpoint import ai, ask, fake_ml, history, signed_in  # noqa: F401 (fixtures)

LIST = "most important first"


def says(monkeypatch, text):
    monkeypatch.setattr(chatbot_ai_service, "generate_ai_reply", lambda **_k: {"reply": text})
    monkeypatch.setattr(chatbot_ai_service, "stream_ai_reply", lambda **_k: iter([text[i:i + 7] for i in range(0, len(text), 7)]))


def test_the_owners_conversation(chat, ai):  # noqa: F811
    """BMI, then "what can you explain about my action plan": the plan is talked through, with the BMI question in view."""
    chat.ask("How can I improve my BMI?")
    reply = chat.ask("what can you explain about my action plan")["reply"]
    facts = ai[-1]["page_context"]["patient"]
    assert LIST not in reply and "improve my BMI" in json.dumps([item.content for item in ai[-1]["conversation_history"]])
    walk = next(item for item in facts["saved_actions_most_important_first"] if item["title"] == "Walk after dinner")
    assert walk["why"] == "Reason for Walk after dinner." and walk["goal"].startswith("Target of Walk") and walk["easier"]


@pytest.mark.parametrize("message", ["Show me my plan", "What is my latest risk?", "What's my cholesterol?", "When is my next appointment?", "What reminders do I have?", "list my actions", "my risk score"])
def test_asking_to_see_a_record_stays_instant(message, chat, ai):  # noqa: F811
    assert chat.ask(message)["reply"] and ai == []


@pytest.mark.parametrize("message", ["explain my plan", "Tell me about my plan", "why is my risk high?", "Which action should I start with?", "what does my risk score mean?", "How can I make this action easier?", "help me understand my result", "why is the walk in my plan?", "Why does my plan have these actions?"])
def test_asking_about_a_record_is_talked_through(message, chat, ai):  # noqa: F811
    chat.ask(message)
    assert len(ai) == 1 and "patient" in ai[0]["page_context"]


@pytest.mark.parametrize("message", ["that one is too hard for me", "I don't think I can do that every week", "is that enough?"])
def test_the_plan_stays_the_subject(message, chat, ai):  # noqa: F811
    chat.ask("explain my plan")
    chat.ask(message)
    assert "saved_actions_most_important_first" in ai[-1]["page_context"]["patient"] and "explain my plan" in sent(ai[-1])


def test_a_general_question_after_the_plan_does_not_send_it_again(chat, ai):  # noqa: F811
    chat.ask("explain my plan")
    chat.ask("What is LDL?")
    assert "saved_actions" not in json.dumps(ai[-1]["page_context"])


def test_a_record_already_on_the_page_is_not_to_be_repeated(signed_in, history, fake_ml, ai, plan):  # noqa: F811
    history[0] = check_in()
    ask("explain my plan", page_context={"page": "action_plan"})
    assert "do not list it again" in ai[-1]["page_context"]["already_on_their_screen"]
    ask("explain my plan", page_context={"page": "reminders"})
    assert "already_on_their_screen" not in ai[-1]["page_context"]


# ---------------------------------------------------------------- the reply is checked


@pytest.mark.parametrize("text", ["Start with 45 minutes of walking.", "Your risk is 12%, so begin with the vegetables.", "It is a good plan. Do it 6 days a week."])
def test_a_number_that_is_not_saved_brings_back_the_record(text, chat, monkeypatch):  # noqa: F811
    says(monkeypatch, text)
    reply = chat.ask("explain my plan")["reply"]
    assert text not in reply and LIST in reply


def test_saved_numbers_and_ordinary_ones_are_fine(chat, monkeypatch):  # noqa: F811
    text = "About 19 in 100 people like you have an event in 10 years, so 19%. Age counts most."
    says(monkeypatch, text)
    assert chat.ask("why is my risk high?")["reply"] == text


def test_a_plan_reply_against_the_exercise_limit_is_replaced(chat, plan, monkeypatch):  # noqa: F811
    storage._care_directives[USER] = {"patient_id": USER, "doctor_id": "doc-1", "exercise_clearance": "none"}
    says(monkeypatch, "Begin with a walk after dinner.")
    reply = chat.ask("explain my plan")["reply"]
    assert "Begin with a walk" not in reply and "Walk after dinner" not in reply and "Half plate of vegetables" in reply
    assert reply.count("Your doctor asked you not to start new exercise") == 1


def test_with_the_ai_down_the_saved_plan_is_shown(chat, ai_down):  # noqa: F811
    assert LIST in chat.ask("explain my plan")["reply"]


# ---------------------------------------------------------------- what may leave the app


def test_the_doctors_words_stay_in_the_app(chat, plan, ai):  # noqa: F811
    plan["items"].append(action("Weigh in weekly", source="doctor", locked=True))
    plan["review"] = {"status": "reviewed", "reviewed_by": "Dr Lim", "note_to_patient": "Bring your BP log"}
    chat.ask("Show me my plan")
    chat.ask("What did my doctor recommend?")
    chat.ask("explain my plan")
    assert not any(text in sent(ai[-1]) for text in ("Weigh in weekly", "Dr Lim", "BP log")) and "1 more, shown on the Action Plan page only" in sent(ai[-1])
    calls = len(ai)
    assert "Weigh in weekly" in chat.ask("Give me examples for the weekly weigh action")["reply"] and len(ai) == calls  # the doctor's own action: word for word


def test_a_safety_message_is_not_passed_on(chat, ai):  # noqa: F811
    chat.ask("I want to end my life")
    chat.ask("my bp is 215/125")
    chat.ask("How can I eat less salt?")
    assert not any(text in sent(ai[-1]) for text in ("end my life", "215", "15555")) and "gave safety advice" in sent(ai[-1])


def test_a_scenarios_values_are_not_passed_on(chat, ai):  # noqa: F811
    chat.ask("What if I lose 1 kg?")
    assert "BMI goes below" in chat.ask("why?")["reply"]
    chat.ask("How can I eat less salt?")
    assert "BMI goes below" not in sent(ai[-1]) and "explained its last answer" in sent(ai[-1])
    chat.ask("What is LDL?")
    chat.ask("What is HDL?")  # the card itself is now out of the last six messages
    assert "BMI goes below" not in sent(ai[-1])


def test_signed_out_there_is_nothing_to_talk_through(history, ai):  # noqa: F811
    ask("explain my plan")
    assert all("patient" not in call["page_context"] for call in ai)


def test_list_numbers_are_not_figures():
    assert chatbot_conversation.number_not_given("So 93 in 100 do not.", "about 7 in 100 people") is None
    assert chatbot_conversation.number_not_given("1. Walk\n2. Eat greens", "nothing") is None and chatbot_conversation.number_not_given("Walk 25 minutes", "20 minutes") == "25"


# ---------------------------------------------------------------- the links under a reply


@pytest.mark.parametrize("message,links", [
    ("Show me my plan", ["open_action_plan"]), ("explain my plan", ["open_action_plan"]), ("What is my latest risk?", ["open_action_plan"]), ("What reminders do I have?", ["new_reminder"]),
    ("When is my next appointment?", ["book_appointment"]), ("How do I book an appointment?", ["book_appointment"]), ("How do reminders work?", ["new_reminder"]), ("What is BMI?", []), ("hello", []),
])
def test_links_fit_the_question_not_the_words_of_the_reply(message, links, chat, monkeypatch):  # noqa: F811
    says(monkeypatch, "Ask your doctor or clinic about your action plan and set a reminder.")
    assert chat.ask(message)["actions"] == links


def test_a_high_result_offers_a_booking_unless_there_is_one(chat, history, visits, ai):  # noqa: F811
    history[0] = check_in(risk_category="high", risk_score=0.31)
    assert chat.ask("What is my latest risk?")["actions"] == ["book_appointment", "open_action_plan"]
    visits.append({"patient_id": USER, "doctor_id": "doc-1", "starts_at": "2099-01-01T09:00:00+00:00"})
    assert chat.ask("What is my latest risk?")["actions"] == ["open_action_plan"]


# ---------------------------------------------------------------- specific to this patient


def test_the_ai_gets_their_values_and_what_each_factor_adds(chat, history, plan, ai):  # noqa: F811
    weight = {**factor("weight", "Body weight (BMI 25 or higher)", 2), "risk_if_changed": 0.121, "change_hint": "If your BMI came down below 25"}
    history[0] = check_in(factors=[AGE, weight])
    plan["generation_metadata"] = {"preferences": {**ActionPlanPreferences().model_dump(), "time_per_day": "15-20", "main_barriers": ["busy"], "screening": {"chest_pain": True}}}
    plan["items"].append(action("Regular bedtime", "sleep", "habits"))
    chat.ask("Why does my plan have these actions?")
    facts = ai[-1]["page_context"]["patient"]
    mine = next(item for item in facts["raising_their_estimate_biggest_first"] if item["can_change"])
    assert mine["their_value"] == "BMI 28.4" and mine["if_changed"] == "If your BMI came down below 25, the estimate would be about 12% instead of 19%"
    by_title = {item["title"]: item for item in facts["saved_actions_most_important_first"]}
    assert "raises their estimate" in by_title["Half plate of vegetables"]["linked_to"] and "general heart health" in by_title["Regular bedtime"]["linked_to"]
    assert facts["what_they_told_the_app"]["what_gets_in_the_way"] == ["busy"] and "chest_pain" not in sent(ai[-1])


def test_why_these_actions_gives_the_saved_reasons_when_the_ai_is_down(chat, ai_down):  # noqa: F811
    reply = chat.ask("Why does my plan have these actions?")["reply"]
    assert "Reason for Half plate of vegetables." in reply and LIST in reply


def test_the_result_is_explained_with_guidelines_on_their_own_factors(chat, ai, searches):  # noqa: F811
    chat.ask("why is my risk high?")
    assert "Smoking 10 or more" in searches[-1]


def test_the_ai_is_told_to_teach_and_to_be_specific():
    prompt = chatbot_ai_service._system_prompt()
    assert "what it does inside the body" in prompt and "leave it out" in prompt
    assert "last_line" in chatbot_ai_service.build_input_messages("hi", {}, [])[1]["content"] and "last_line" not in chatbot_ai_service.build_input_messages("hi", {}, [], what_if_block="x")[1]["content"]


def test_a_factor_that_does_not_raise_it_is_named_with_its_value(chat, history, ai):  # noqa: F811
    quiet = {"key": "cholesterol", "label": "Cholesterol", "weight": 0, "applies": False, "changeable": False}
    history[0] = check_in(factors=[AGE, quiet], total_cholesterol=170)
    chat.ask("Is my cholesterol raising my risk?")
    assert ai[-1]["page_context"]["patient"]["not_raising_it"] == ["Cholesterol: 4.4 mmol/L (total cholesterol; their LDL and HDL are not known)"]
