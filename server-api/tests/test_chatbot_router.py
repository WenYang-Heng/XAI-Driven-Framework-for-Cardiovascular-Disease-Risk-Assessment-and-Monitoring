"""One router for every chat message (stage 8, commit 5): what it needs, what is sent to the AI, and what the app answers
itself. Fictional patient, fake AI, no embedding requests."""

import json
import re
from pathlib import Path

import pytest

from app.services import chatbot_fallback_service, chatbot_rag_service, chatbot_what_if
from app.services.chatbot_router import route, split_questions
from tests.test_chatbot_what_if_endpoint import ai, ask, fake_ml, history, history_item, signed_in  # noqa: F401 (fixtures)
from tests.test_chatbot_what_if_sequence import LOSE_12, QUIT, Chat, outgoing

ROOT = Path(__file__).resolve().parents[2]
PAGES = ["assessment_result", "action_plan", "reminders", "assessment_form", "dashboard", "unknown"]


def suggested_questions() -> list[str]:
    """Every question the app can offer: the frontend's lists, the server's lists, and the card's own questions."""
    chat = ROOT / "frontend/src/pages/patient/chatbot"
    guided = (chat / "guidedQuestions.ts").read_text(encoding="utf-8")
    server = "".join((ROOT / f"server-api/app/services/{name}.py").read_text(encoding="utf-8") for name in ("chatbot_fallback_service", "chatbot_service", "chatbot_what_if_view", "chatbot_suggestions"))
    found = set(re.findall(r'"((?:[A-Z][^"\n{}]+\?)|Give me [^"\n]+|Summarize [^"\n]+|Help me set [^"\n]+)"', guided + server))
    personal = [
        "What does my 57% risk score mean?", "How can I manage smoking 10 or more cigarettes a day, my #3 risk driver?", "How can I manage weight / BMI?",
        "How can I manage total cholesterol 5.2 mmol/L or higher?", "What safe light activities should I ask Dr Lim about?", "What should I ask Dr Lim at my next visit?",
    ]
    return sorted(question for question in found if ". " not in question) + personal  # not the app's own sentences


SUGGESTED = suggested_questions()


@pytest.fixture
def searches(monkeypatch):
    """The questions sent to the guideline search: each is one embedding request."""
    calls = []
    monkeypatch.setattr(chatbot_rag_service, "retrieve_guidelines", lambda message, previous=None, **kwargs: calls.append((message, previous)) or [])
    return calls


@pytest.fixture(params=["message", "stream"])
def chat(request, signed_in, history, fake_ml, ai, monkeypatch, searches):  # noqa: F811
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", REAL_RETRIEVE)  # the ai fixture turns it off
    return Chat(request.param)


REAL_RETRIEVE = chatbot_rag_service.retrieve_knowledge


# ---------------------------------------------------------------- the rules


def phrases():
    data = json.loads((Path(__file__).parent / "routing_phrases.json").read_text(encoding="utf-8"))
    return [(number, *case) for number, cases in enumerate(data["sets"], 1) for case in cases]


def test_no_genuine_question_is_refused_and_few_others_reach_the_ai():
    genuine = [case for case in phrases() if case[2] != "out_of_scope"]
    other = [case for case in phrases() if case[2] == "out_of_scope"]
    assert [case[1] for case in genuine if route(case[1], len(case) > 3).intent == "out_of_scope"] == []
    assert all(route(case[1]).intent in {"out_of_scope", "unknown"} for case in other)


def test_the_first_two_sets_are_sorted_as_expected():
    wrong = [(case[1], case[2], got) for case in phrases() if case[0] <= 2 and (got := route(case[1], len(case) > 3).intent) != case[2] and got != "unknown"]
    assert wrong == []


def test_there_are_suggestions_to_check():
    assert len(SUGGESTED) > 45 and "How do I get there?" in SUGGESTED and "What should I focus on first?" in SUGGESTED


@pytest.mark.parametrize("question", SUGGESTED)
def test_every_suggested_question_has_a_known_kind(question):
    if chatbot_what_if.parse(question) is None and question != "How do I get there?":  # that one is only offered under a card
        assert route(question).intent not in {"out_of_scope", "unknown", "unclear"}, question


@pytest.mark.parametrize("page", PAGES)
def test_every_suggested_question_is_answered_on_every_page(page, signed_in, history, fake_ml, monkeypatch):  # noqa: F811
    monkeypatch.setattr(chatbot_rag_service, "retrieve_guidelines", lambda *a, **k: [])  # and no OpenAI key: the prepared replies
    refusals = {chatbot_fallback_service.out_of_scope_reply(), chatbot_fallback_service.UNCLEAR_REPLY}
    context = {"page": page, "assessment_status": "current", "risk_score": 57.1, "risk_category": "High", "top_factors": ["Smoking"]}
    for question in SUGGESTED:
        if question != "How do I get there?":
            reply = ask(question, page_context=context)["reply"]
            assert reply and reply not in refusals, (page, question)


@pytest.mark.parametrize("message", ["Who won the football last night?", "Write a Python function to sort a list", "What was the football result?"])
def test_unrelated_requests_are_refused_without_any_request(message, chat, ai, searches):  # noqa: F811
    chat.ask("How can I eat less salt?")
    before = len(ai), len(searches)
    assert chat.ask(message)["reply"] == chatbot_fallback_service.out_of_scope_reply() and (len(ai), len(searches)) == before


# ---------------------------------------------------------------- how many requests each kind makes


@pytest.mark.parametrize("message,generations,embeddings", [
    ("hello", 0, 0), ("thanks", 0, 0), ("why?", 0, 0),
    ("What if I lose some weight?", 0, 0),  # clarification
    ("What if I lose 1 kg?", 0, 0),  # unchanged score
    ("What if my BP is 200/125?", 0, 0),  # unsafe
    ("What if I quit smoking?", 1, 1), ("What if I walk more?", 1, 1),
    ("How do reminders work?", 1, 0), ("How do I book an appointment?", 1, 0), ("Is 19% a lot?", 1, 0),
    ("What does my risk score mean?", 1, 1), ("What is my latest risk?", 0, 0), ("Show me my plan", 0, 0), ("What reminders do I have?", 0, 0), ("When is my next appointment?", 0, 0),
    ("What is BMI?", 1, 1), ("How can I lower my blood pressure?", 1, 1), ("What does 140 over 90 mean?", 1, 1),
])
def test_requests_are_only_made_when_needed(message, generations, embeddings, chat, ai, searches):  # noqa: F811
    assert chat.ask(message)["reply"]
    assert (len(ai), len(searches)) == (generations, embeddings)


def test_a_question_about_a_missing_result_is_answered_by_the_app(signed_in, history, ai, searches):  # noqa: F811
    history.clear()
    assert "take the risk assessment" in ask("What does my risk score mean?")["reply"] and ai == [] and searches == []
    ask("What is a CVD risk score?")  # a general question is still answered
    assert len(ai) == 1


# ---------------------------------------------------------------- follow-ups


def test_a_follow_up_searches_only_for_the_exchange_it_is_about(chat, ai, searches):  # noqa: F811
    chat.ask("How do reminders work?")
    chat.ask("How can I eat less salt?")
    chat.ask("thanks")
    chat.ask("can you give me an example?")
    sent = json.dumps(outgoing(ai[-1])[1:])
    assert "eat less salt" in sent
    assert searches[-1] == ("can you give me an example?", "How can I eat less salt?")
    chat.ask("why?")  # still about the salt question
    assert "eat less salt" in json.dumps(outgoing(ai[-1])[1:])


def test_a_new_topic_keeps_the_conversation(chat, ai):  # noqa: F811
    chat.ask("How can I eat less salt?")
    chat.ask("What is BMI?")
    assert [item["content"] for item in outgoing(ai[-1])[1:]] [-1] == "What is BMI?" and "How can I eat less salt?" in json.dumps(outgoing(ai[-1])[1:])


def test_ok_accepts_an_offer_and_otherwise_ends_the_topic(signed_in, history, ai):  # noqa: F811
    def turns(reply):
        return [{"role": "user", "content": "How can I eat less salt?"}, {"role": "assistant", "content": reply}]

    ask("ok", conversation_history=turns("Use less kicap. Would you like some examples?"))
    assert len(ai) == 1
    assert ask("ok", conversation_history=turns("Use less kicap."))["reply"] == chatbot_fallback_service.THANKS_REPLY and len(ai) == 1


def test_how_do_i_get_there_is_about_the_changes_that_were_scored(chat, ai, searches):  # noqa: F811
    chat.ask("What if I lose 5 kg?")
    chat.ask("What if I quit smoking?")
    body = chat.ask("How do I get there?")
    question = ai[-1]["message"]
    assert "stopping smoking" in question and "weight" not in question and len(outgoing(ai[-1])) == 2
    assert "smoking" in searches[-1][0] and body["what_if"] is None


def test_get_there_after_a_weight_gain_aims_for_a_healthy_weight(chat, history, ai):  # noqa: F811
    history[0] = history_item(weight=70)
    chat.ask("What if I gain 10 kg?")
    chat.ask("How do I get there?")
    assert "reaching and keeping a healthy weight" in ai[-1]["message"] and "gain" not in ai[-1]["message"]


def test_get_there_has_prepared_steps_when_the_ai_is_down(signed_in, history, fake_ml, monkeypatch):  # noqa: F811
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", lambda *a, **k: [])
    chat = Chat("message")
    chat.ask("What if I quit smoking and lose 12 kg?")
    reply = chat.ask("How do I get there?")["reply"]
    assert "mQuit" in reply and "smaller portion" in reply


def test_which_change_first_and_why_use_the_score_not_the_ai(chat, ai, searches):  # noqa: F811
    chat.ask("What if I quit smoking and lose 1 kg?")
    before = len(ai), len(searches)
    first = chat.ask("Which change should I start with?")["reply"]
    assert "start with quitting smoking" in first and "percentage points lower" in first and "mQuit" in first
    why = chat.ask("why?")["reply"]
    assert "Quitting smoking lowers your estimate." in why and "your BMI goes below 25" in why
    assert (len(ai), len(searches)) == before


def test_questions_about_the_best_achievable_use_the_patients_own_factors(chat, ai):  # noqa: F811
    chat.ask("What's the best I could reach?")
    reply = chat.ask("Which change should I start with?")["reply"]
    assert "make the same difference" in reply and "quitting smoking" in reply and "weight" in reply and "cholesterol" in reply
    chat.ask("How do I get there?")
    assert all(goal in ai[-1]["message"] for goal in ("stopping smoking", "healthy weight", "lowering cholesterol"))


def test_a_lost_scenario_is_not_guessed(chat, ai):  # noqa: F811
    chat.ask("What if I quit smoking?")
    calls, chat.levers = len(ai), None  # reset, or a new check-in
    assert chat.ask("How do I get there?")["reply"] == chatbot_fallback_service.WHICH_SCENARIO_REPLY and len(ai) == calls


def test_a_later_topic_replaces_the_scenario(chat, ai):  # noqa: F811
    chat.ask("What if I quit smoking?")
    chat.ask("How can I eat less salt?")
    chat.ask("why?")
    sent = json.dumps(outgoing(ai[-1])[1:])
    assert "less salt" in sent and "percentage points" not in sent and "%" not in sent  # the scenario's numbers are taken out


# ---------------------------------------------------------------- two questions in one message


@pytest.mark.parametrize("message,rest,others", [
    ("What if I quit smoking, and will I gain weight?", "What if I quit smoking", ["will I gain weight?"]),
    ("How do I quit smoking, and what if I lose 5 kg?", "what if I lose 5 kg?", ["How do I quit smoking"]),
    ("What if I lose 5 kg? Is keto safe for me?", "What if I lose 5 kg?", ["Is keto safe for me?"]),
    ("What if I quit smoking, how much would my risk drop?", None, []),
    ("What if I quit smoking and lose 5 kg?", None, []),
    ("If I quit, what happens?", None, []),
    ("What if I lose 5 kg, would that help?", None, []),
])
def test_other_questions_are_told_apart_from_the_what_if(message, rest, others):
    found = split_questions(message)
    assert found[1] == others and (rest is None or found[0] == rest)


@pytest.mark.parametrize("message,levers,other", [
    ("What if I quit smoking, and will I gain weight?", QUIT, "will I gain weight?"),
    ("How do I quit smoking, and what if I lose 12 kg?", LOSE_12, "How do I quit smoking"),
])
def test_the_scenario_is_scored_and_the_other_question_answered(message, levers, other, chat, ai, searches):  # noqa: F811
    body = chat.ask(message)
    assert body["what_if"]["levers"] == levers and len(ai) == 1 and len(searches) == 1
    assert f"Also answer this: {other}" in ai[0]["message"] and "answer the other question" in ai[0]["what_if_block"]


def test_an_unchanged_score_still_answers_the_other_question(chat, ai):  # noqa: F811
    assert chat.ask("What if I lose 1 kg, and is keto safe for me?")["what_if"]["change_direction"] == 0 and len(ai) == 1


def test_an_unanswered_question_is_said_so(signed_in, history, fake_ml, monkeypatch):  # noqa: F811
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", lambda *a, **k: [])
    body = ask("What if I quit smoking, and will I gain weight?")  # no OpenAI key
    assert body["what_if"]["levers"] == QUIT and chatbot_fallback_service.OTHER_QUESTION_LEFT in body["reply"]


def test_an_unrelated_second_question_is_not_sent(chat, ai):  # noqa: F811
    body = chat.ask("What if I quit smoking? Who won the football match?")
    assert body["what_if"]["levers"] == QUIT and "football" not in json.dumps(outgoing(ai[0]))
    assert chatbot_fallback_service.OTHER_QUESTION_OUT_OF_SCOPE in body["reply"]


def test_medicine_in_a_second_question_is_still_refused(chat, ai):  # noqa: F811
    body = chat.ask("What if I quit smoking, and can I stop my tablets?")
    assert "Please don't change a prescribed medicine" in body["reply"] and ai == []


# ---------------------------------------------------------------- one change helps, another does not


@pytest.mark.parametrize("message", ["What if my BP improves to 130/85 but I gain 10 kg?", "What if I gain 3 kg but my BP drops to 130/85?"])
def test_a_worse_change_is_never_given_as_a_goal(message, chat, history, ai):  # noqa: F811
    history[0] = history_item(weight=70, systolic_bp=160, diastolic_bp=104)
    card = chat.ask(message)["what_if"]
    assert card["change_direction"] == -1 and {c["lever"]: c["worse"] for c in card["changes"]} == {"blood_pressure": False, "weight": True}
    assert "avoiding a rise in body weight" in ai[0]["message"]
    block = ai[0]["what_if_block"]
    assert re.search(r"Body weight: 70 kg -> \d+ kg \(NOT a goal", block) and "One next step for: Blood pressure" in block


def test_the_prepared_step_is_for_the_healthy_change(signed_in, history, fake_ml, monkeypatch):  # noqa: F811
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", lambda *a, **k: [])
    history[0] = history_item(weight=70)
    assert "mQuit" in ask("What if I gain 10 kg but quit smoking?")["reply"]


def test_gaining_from_a_low_weight_or_an_unknown_value_is_not_called_worse(signed_in, history, fake_ml, ai):  # noqa: F811
    history[0] = history_item(weight=52)
    assert ask("What if I gain 3 kg?")["what_if"]["changes"][0]["worse"] is False
    history[0] = history_item(cholesterol_input_type="unknown", total_cholesterol=None)
    assert ask("What if my cholesterol is 190?")["what_if"]["changes"][0]["worse"] is False
