"""One what-if after another, and several changes at once (stage 8, commits 4a and 4b). A new question starts from the saved check-in, so the AI must hear about
that scenario only; a combined one ("also", or a "+" chip) carries every change the app merged. The app says which change moved the
score; the AI only gives advice. Fictional patient."""

import json

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import chatbot_ai_service, chatbot_rag_service
from tests.test_chatbot_what_if_endpoint import ai, events, fake_ml, history, history_item, signed_in  # noqa: F401 (fixtures)

client = TestClient(app)
QUIT, LOSE_12 = {"smoking": {"action": "quit"}}, {"weight": {"delta_kg": -12.0}}
LOWER_BP = {"blood_pressure": {"diastolic": 99}}


class Chat:
    """Sends what the browser sends: the last six messages, and the last card's changes for the same check-in."""

    def __init__(self, path):
        self.path, self.messages, self.levers = path, [], None

    def ask(self, message, from_chip=False, page_context=None):
        body = {"message": message, "conversation_history": self.messages[-6:], "what_if_levers": self.levers, "from_chip": from_chip}
        if page_context:
            body["page_context"] = page_context
        response = client.post(f"/api/chatbot/{self.path}", json=body)
        assert response.status_code == 200, response.text
        reply = response.json() if self.path == "message" else events(response.text)[-1][1]
        self.messages += [{"role": "user", "content": message}, {"role": "assistant", "content": reply["reply"][:500], "what_if_card": bool(reply.get("what_if"))}]
        if reply.get("what_if"):
            self.levers = reply["what_if"]["levers"]
        return reply


@pytest.fixture(params=["message", "stream"])
def chat(request, signed_in, history, fake_ml, ai):  # noqa: F811
    history[0] = history_item(systolic_bp=160, diastolic_bp=104)  # so smoking, weight and blood pressure each move the score
    return Chat(request.param)


def outgoing(call):
    """The exact messages for the AI, without the fixed system prompt."""
    prompt = {name: value for name, value in call.items() if name != "call"}  # "call" only collects the tokens used
    return chatbot_ai_service.build_input_messages(**prompt)[1:]


def changes_line(call):
    return next(line for line in call["what_if_block"].splitlines() if line.startswith("- Changes to advise on"))


@pytest.mark.parametrize("first,second,levers,word,earlier", [
    ("What if I quit smoking?", "What if I lose 12 kg?", LOSE_12, "Body weight", "Smoking"),
    ("What if I lose 12 kg?", "What if I quit smoking?", QUIT, "Smoking", "Body weight"),
    ("What if I lose 12 kg?", "What if my bottom blood pressure number drops below 100?", LOWER_BP, "Blood pressure", "Body weight"),
])
def test_an_independent_what_if_forgets_the_last_one(first, second, levers, word, earlier, chat, ai):  # noqa: F811
    previous = chat.ask(first)["reply"]
    assert chat.ask(second)["what_if"]["levers"] == levers
    assert word in changes_line(ai[-1]) and earlier not in changes_line(ai[-1])
    sent = outgoing(ai[-1])
    assert len(sent) == 2 and word.lower() in sent[1]["content"] and earlier.lower() not in sent[1]["content"]
    assert first not in json.dumps(sent) and previous not in json.dumps(sent)


@pytest.mark.parametrize("second,from_chip", [("What if I also lose 12 kg?", False), ("What if I lose 12 kg?", True)])
def test_a_combined_what_if_keeps_every_change(second, from_chip, chat, ai):  # noqa: F811
    chat.ask("What if I quit smoking?")
    assert chat.ask(second, from_chip)["what_if"]["levers"] == {**QUIT, **LOSE_12}
    # Both changes reach the AI from the app's own scenario, not from the earlier messages.
    assert "Smoking" in changes_line(ai[-1]) and "Body weight" in changes_line(ai[-1])
    assert len(outgoing(ai[-1])) == 2


def test_after_a_new_check_in_the_new_values_are_used(chat, history, ai):  # noqa: F811
    chat.ask("What if I quit smoking?")
    history.insert(0, history_item(assessment_id="assess-2", weight=80, smoking_status="no", cigarettes_per_day=None))
    chat.levers = None  # the browser drops a card's changes when the check-in changes
    card = chat.ask("What if I lose 12 kg?")["what_if"]
    assert card["assessment_id"] == "assess-2" and card["levers"] == LOSE_12 and card["changes"][0]["from_value"].startswith("80")
    assert "Smoking" not in changes_line(ai[-1]) and len(outgoing(ai[-1])) == 2


def test_the_guideline_search_does_not_use_the_last_question(chat, monkeypatch):
    searches = []
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", lambda *a, **k: searches.append((a, k)) or [])
    chat.ask("What if I quit smoking?")
    chat.ask("What if I lose 12 kg?")
    assert "smok" not in json.dumps(searches[-1]).lower()


def test_the_reviewed_case_is_answered_by_the_app(chat, ai):  # noqa: F811
    chat.ask("What if I quit smoking?")
    calls = len(ai)
    body = chat.ask("What if I lose 1 kg?")
    assert body["what_if"]["levers"] == {"weight": {"delta_kg": -1.0}} and body["what_if"]["change_direction"] == 0
    assert len(ai) == calls and "smoking" not in body["reply"].lower()
    assert body["reply"].count("For weight, this score only changes when your BMI goes below 25") == 1
    assert "A good first step" in body["reply"]


def test_habits_asked_with_an_unchanged_score_still_get_advice(chat, ai):  # noqa: F811
    body = chat.ask("What if I lose 1 kg and walk 30 minutes a day?")
    assert body["what_if"]["change_direction"] == 0 and body["what_if_turn"]["unscored"] == ["activity"] and len(ai) == 1


def test_an_ordinary_question_after_a_what_if_gets_none_of_its_numbers(chat, ai):  # noqa: F811
    chat.ask("What if I quit smoking?")
    chat.ask("How does quitting smoking help my heart?")
    assert ai[-1]["what_if_block"] is None and "%" not in json.dumps(outgoing(ai[-1])[1:])


# ---------------------------------------------------------------- which change moved the score (4b)

WEIGHT_CUT_OFF = "For weight, this score only changes when your BMI goes below 25"
QUIT_LOWERS = "Quitting smoking lowers your estimate."


def test_the_reviewed_follow_up_credits_smoking(chat, ai):  # noqa: F811
    chat.ask("What if I lose 1 kg?")
    body = chat.ask("What if I also quit smoking?")
    assert f"- {QUIT_LOWERS}\n- {WEIGHT_CUT_OFF}" in body["reply"]
    assert body["what_if"]["moved"] == [QUIT_LOWERS] and len(body["what_if"]["unchanged"]) == 1
    # The AI is asked for advice only: not which way the estimate moves, nor the patient's "also".
    sent = outgoing(ai[-1])
    assert "also" not in sent[-1]["content"] and not any(word in ai[-1]["what_if_block"] for word in ("DOWN", "UP", WEIGHT_CUT_OFF))
    assert "One next step for: Smoking" in ai[-1]["what_if_block"]


def test_both_changes_are_credited_when_both_cross_a_cut_off(chat):
    card = chat.ask("What if I quit smoking and lose 12 kg?")["what_if"]
    assert card["moved"] == ["Quitting smoking and the change in weight each lower your estimate."] and card["unchanged"] == []


def test_two_changes_that_do_nothing_are_both_explained(chat, history, ai):  # noqa: F811
    history[0] = history_item(cigarettes_per_day="under_10")
    body = chat.ask("What if I quit smoking and lose 1 kg?")
    assert body["what_if"]["moved"] == [] and len(body["what_if"]["unchanged"]) == 2 and ai == []
    assert "10 or more cigarettes" in body["reply"] and WEIGHT_CUT_OFF in body["reply"]


@pytest.mark.parametrize("saved,message,direction,moved", [
    ({"diastolic_bp": 104, "systolic_bp": 160}, "What if my BP is 130/85 and I gain 10 kg?", -1,
     ["The change in your bottom blood pressure number lowers your estimate.", "The change in weight raises your estimate."]),
    ({}, "What if I quit smoking and gain 10 kg?", 0,
     [QUIT_LOWERS, "The change in weight raises your estimate.", "Together they cancel out on this score."]),
])
def test_opposing_changes_are_each_explained(saved, message, direction, moved, chat, history, ai):  # noqa: F811
    history[0] = history_item(weight=70, **saved)
    body = chat.ask(message)
    assert body["what_if"]["change_direction"] == direction and body["what_if"]["moved"] == moved
    assert all(line in body["reply"] for line in moved) and len(ai) == (1 if direction else 0)


def test_a_single_change_has_no_list(chat):
    body = chat.ask("What if I quit smoking?")
    assert body["what_if"]["moved"] == [] and "\n- " not in body["reply"]


@pytest.mark.parametrize("text,shown", [
    ("Quitting smoking is already included in this estimate, so it does not change the result further.", False),  # seen live
    ("Your score stays the same because of your weight.", False),
    ("Smoking damages your blood vessels. Pick a quit date this week.", True),
])
def test_the_ai_may_not_explain_the_score(text, shown, chat, monkeypatch):
    monkeypatch.setattr(chatbot_ai_service, "generate_ai_reply", lambda **k: {"reply": text})
    monkeypatch.setattr(chatbot_ai_service, "stream_ai_reply", lambda **k: iter([text]))
    reply = chat.ask("What if I quit smoking and lose 1 kg?")["reply"]
    assert (text in reply) is shown and ("such as mQuit" in reply) is not shown


def test_no_extra_scoring_calls(chat, fake_ml):  # noqa: F811
    chat.ask("What if I quit smoking and lose 1 kg?")
    assert len(fake_ml) == 2


@pytest.mark.parametrize("message", ["What if my blood sugar is normal?", "What if I weigh 82 kg?", "What if I weigh 82 kg and walk more?"])
def test_a_what_if_that_matches_the_check_in_says_so(message, chat, ai):  # noqa: F811
    body = chat.ask(message)
    assert body["what_if"]["changes"] == [] and "already the value in your check-in" in body["reply"]
    assert len(ai) == ("walk" in message)


# ---------------------------------------------------------------- a card made in the editor: no message before it (13a)

EDITOR = {"smoking": {"action": "quit"}, "weight": {"kg": 80}}


def show_in_chat(chat, levers=EDITOR):
    """What the browser does for "Show in chat": a card in the conversation that answers no question."""
    chat.messages.append({"role": "assistant", "content": "Here is the what-if you tried.", "what_if_card": True})
    chat.levers = levers


@pytest.fixture(params=[None, "What is cholesterol?", "When is my next appointment?", "thanks"])
def edited(request, chat, history):  # noqa: F811
    history[0] = history_item(weight=82)
    if request.param:
        chat.ask(request.param)
    show_in_chat(chat)
    return chat


@pytest.mark.parametrize("question", ["why?", "Why did it decrease?", "why did my estimate go down?"])
def test_why_after_the_editor_is_about_its_scenario(question, edited, ai):  # noqa: F811
    calls = len(ai)
    reply = edited.ask(question)["reply"]
    assert QUIT_LOWERS in reply and WEIGHT_CUT_OFF in reply and len(ai) == calls


@pytest.mark.parametrize("question", ["Which change helped the most?", "Which change should I start with?"])
def test_which_change_after_the_editor(question, edited, ai):  # noqa: F811
    calls = len(ai)
    assert "start with quitting smoking" in edited.ask(question)["reply"] and len(ai) == calls


def test_how_to_get_there_after_the_editor(edited, ai):  # noqa: F811
    edited.ask("How do I get there?")
    sent = outgoing(ai[-1])
    assert "stopping smoking" in sent[-1]["content"] and "healthy weight" in sent[-1]["content"] and "%" not in json.dumps(sent)


def test_the_editors_scenario_can_be_changed_by_typing(edited):
    assert edited.ask("What if I also lose another 2 kg?")["what_if"]["levers"] == {**QUIT, "weight": {"kg": 78.0}}
    show_in_chat(edited)
    assert edited.ask("What if I only quit smoking?")["what_if"]["levers"] == QUIT


def test_a_question_asked_after_the_editors_card_is_the_subject_again(edited, ai):  # noqa: F811
    edited.ask("What does high cholesterol do to my arteries?")
    edited.ask("why?")
    assert "What does high cholesterol do to my arteries?" in json.dumps(outgoing(ai[-1]))


def test_why_the_estimate_changed_since_the_last_check_in_is_not_about_the_card(edited):
    assert QUIT_LOWERS not in edited.ask("Why did my estimate go down since my last check-in?")["reply"]
