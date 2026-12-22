"""One what-if after another (stage 8, commit 4a). A new question starts from the saved check-in, so the AI must hear about
that scenario only; a combined one ("also", or a "+" chip) carries every change the app merged. Fictional patient."""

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

    def ask(self, message, from_chip=False):
        body = {"message": message, "conversation_history": self.messages[-6:], "what_if_levers": self.levers, "from_chip": from_chip}
        response = client.post(f"/api/chatbot/{self.path}", json=body)
        assert response.status_code == 200, response.text
        reply = response.json() if self.path == "message" else events(response.text)[-1][1]
        self.messages += [{"role": "user", "content": message}, {"role": "assistant", "content": reply["reply"]}]
        if reply.get("what_if"):
            self.levers = reply["what_if"]["levers"]
        return reply


@pytest.fixture(params=["message", "stream"])
def chat(request, signed_in, history, fake_ml, ai):  # noqa: F811
    history[0] = history_item(systolic_bp=160, diastolic_bp=104)  # so smoking, weight and blood pressure each move the score
    return Chat(request.param)


def outgoing(call):
    """The exact messages for the AI, without the fixed system prompt."""
    return chatbot_ai_service.build_input_messages(**call)[1:]


def changes_line(call):
    return next(line for line in call["what_if_block"].splitlines() if line.startswith("- Changes tried"))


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
    assert [item["content"] for item in sent[1:]] == [second]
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


def test_an_ordinary_follow_up_still_has_the_conversation(chat, ai):  # noqa: F811
    chat.ask("What if I quit smoking?")
    chat.ask("How does quitting smoking help my heart?")
    assert ai[-1]["what_if_block"] is None and len(outgoing(ai[-1])) == 4
