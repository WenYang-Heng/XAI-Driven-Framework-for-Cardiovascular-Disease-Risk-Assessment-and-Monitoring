"""What the AI Assistant admin page counts: one row per chat message or action plan request, and nothing about the person."""

import threading

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import ai_events, chatbot_ai_service, chatbot_rag_service, chatbot_service, openai_models, storage
from tests.conftest import USER, generate
from tests.test_chatbot_what_if_endpoint import fake_ml, history, signed_in  # noqa: F401
from tests.test_openai_models import api  # noqa: F401  (the real OpenAI library against a local server)

AI_QUESTION = "How can I eat less salt?"
COLUMNS = {
    "created_at", "feature", "outcome", "reason", "model",
    "input_tokens", "cached_input_tokens", "cache_write_tokens", "output_tokens", "cost_usd", "latency_ms",
}


@pytest.fixture(autouse=True)
def no_search(monkeypatch):
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", lambda *a, **k: [])


@pytest.fixture(params=["message", "stream"])
def ask(request):
    def send(message, **options):
        return TestClient(app).post(f"/api/chatbot/{request.param}", json={"message": message}, **options)
    return send


def answers(monkeypatch, text):
    monkeypatch.setattr(chatbot_ai_service, "generate_ai_reply", lambda **k: {"reply": text})
    monkeypatch.setattr(chatbot_ai_service, "stream_ai_reply", lambda **k: iter([text]))


def fails(monkeypatch, error):
    def broken(**_kwargs):
        raise error
    monkeypatch.setattr(chatbot_ai_service, "generate_ai_reply", broken)
    monkeypatch.setattr(chatbot_ai_service, "stream_ai_reply", broken)


def counted():
    return [(event["feature"], event["outcome"], event["reason"]) for event in ai_events._events]


# ---------------------------------------------------------------- chat messages


def test_an_ai_answer_is_counted_once(ask, monkeypatch):
    answers(monkeypatch, "Taste your food before adding salt.")
    ask(AI_QUESTION)
    assert counted() == [("chatbot", "ai_answer", None)]


@pytest.mark.parametrize("message, outcome", [
    ("Hello", "prepared"), ("Who won the football last night?", "off_topic"), ("My father is having chest pain now.", "emergency"),
    ("I want to kill myself", "emergency"), ("My blood pressure is 215/125 now", "emergency"),
])
def test_a_reply_without_the_ai_is_counted(ask, monkeypatch, message, outcome):
    fails(monkeypatch, AssertionError("the AI was asked"))
    ask(message)
    assert counted() == [("chatbot", outcome, None)]
    assert ai_events._events[0]["model"] is None and ai_events._events[0]["cost_usd"] is None


def test_an_answer_with_an_unknown_risk_figure_is_counted_as_blocked(ask, monkeypatch):
    answers(monkeypatch, "Your risk would fall to 3%.")
    ask(AI_QUESTION)
    assert counted() == [("chatbot", "blocked", "risk_figure")]


def test_an_answer_that_makes_up_an_ldl_level_is_counted_as_blocked(ask, monkeypatch):
    answers(monkeypatch, "Your LDL is high.")
    ask(AI_QUESTION)
    assert counted() == [("chatbot", "blocked", "ldl_claim")]


def test_an_answer_against_the_doctors_limits_is_counted_as_blocked(ask, signed_in, history, fake_ml, monkeypatch):  # noqa: F811
    storage._care_directives[USER] = {"patient_id": USER, "doctor_id": "doc-1", "exercise_clearance": "none", "foods_to_avoid": ["banana"]}
    for text in ("Try a 20-minute walk every day.", "Eat a banana at breakfast."):
        answers(monkeypatch, text)
        ask("How can I lower my risk safely?")
    assert counted() == [("chatbot", "blocked", "exercise_limit"), ("chatbot", "blocked", "food_to_avoid")]


def test_a_what_if_the_ai_explains_wrongly_is_counted_as_blocked(ask, signed_in, history, fake_ml, monkeypatch):  # noqa: F811
    answers(monkeypatch, "These changes would raise your estimate.")
    ask("What if I quit smoking?")
    assert counted() == [("chatbot", "blocked", "score_explanation")]


@pytest.mark.parametrize("error, reason", [
    (RuntimeError("OPENAI_API_KEY is not configured"), "no_key"), (TimeoutError("cut off"), "timeout"),
    (RuntimeError("OpenAI stream response.failed"), "openai_error"), (KeyError("x"), "other"),
])
def test_a_failed_ai_request_is_counted_with_a_fixed_reason(ask, monkeypatch, error, reason):
    fails(monkeypatch, error)
    ask(AI_QUESTION)
    assert counted() == [("chatbot", "unavailable", reason)]


@pytest.mark.parametrize("status, reason", [(401, "rejected"), (429, "openai_limit"), (500, "openai_error")])
def test_openai_refusals_are_told_apart(ask, api, status, reason):  # noqa: F811
    api.status = status
    ask(AI_QUESTION)
    assert counted() == [("chatbot", "unavailable", reason)]


def test_an_empty_answer_is_counted_as_unavailable(ask, api):  # noqa: F811
    api.text, api.incomplete = "", True
    ask(AI_QUESTION)
    assert counted() == [("chatbot", "unavailable", "empty")]


def test_a_refused_message_is_counted(ask, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("AI_LIMIT_PER_PERSON", "1")
    ask("Hello"), ask("Hello")
    assert counted() == [("chatbot", "prepared", None), ("chatbot", "limit_reached", None)]


def test_a_failure_in_the_app_itself_is_counted(ask, monkeypatch):
    async def broken(*_args, **_kwargs):
        raise RuntimeError("bug")

    monkeypatch.setattr(chatbot_service, "prepare_turn", broken)
    ask("Hello")
    assert counted() == [("chatbot", "error", None)]


def test_tokens_cost_and_time_are_kept_for_an_ai_answer(ask, api):  # noqa: F811
    ask(AI_QUESTION)
    event, = ai_events._events
    assert (event["input_tokens"], event["cached_input_tokens"], event["cache_write_tokens"], event["output_tokens"]) == (12000, 4000, 7000, 300)
    assert event["cost_usd"] == pytest.approx((1000 * 0.10 + 4000 * 0.01 + 7000 * 0.125 + 300 * 0.50) / 1e6)
    assert event["model"] == "gpt-6-luna" and event["latency_ms"] >= 0


def test_a_blocked_answer_still_costs_money(api, monkeypatch):  # noqa: F811
    api.text = "Your risk would fall to 3%."
    TestClient(app).post("/api/chatbot/message", json={"message": AI_QUESTION})
    event, = ai_events._events
    assert event["outcome"] == "blocked" and event["output_tokens"] == 300 and event["cost_usd"] > 0


# ---------------------------------------------------------------- action plans


def test_each_plan_request_is_counted(api, client, patient):  # noqa: F811
    api.text = '{"items": []}'
    generate(client)
    assert counted() and set(counted()) == {("action_plan", "ai_answer", None)}
    assert len(ai_events._events) == len(api.requests) and ai_events._events[0]["cost_usd"] > 0


def test_a_cut_off_plan_is_counted_with_its_cost(api, client, patient):  # noqa: F811
    api.incomplete = True
    generate(client)
    assert set(counted()) == {("action_plan", "unavailable", "cut_off")} and ai_events._events[0]["output_tokens"] == 300


def test_plans_without_a_key_are_counted_as_unavailable(client, patient):
    generate(client)
    assert set(counted()) == {("action_plan", "unavailable", "no_key")}


def test_a_refused_plan_is_counted(client, patient, monkeypatch, api):  # noqa: F811
    monkeypatch.setenv("AI_LIMIT_PER_DAY", "1")
    client.post("/api/chatbot/message", json={"message": "Hello"})
    assert client.post("/api/action-plans/generate", json={"assessment_id": "a-1", "user_id": USER}).status_code == 429
    assert counted()[-1] == ("action_plan", "limit_reached", None)


# ---------------------------------------------------------------- privacy, and never in the way


def test_nothing_about_the_person_or_the_message_is_kept(ask, monkeypatch, signed_in, history, fake_ml):  # noqa: F811
    fails(monkeypatch, RuntimeError(f"failed for {USER}: {AI_QUESTION}"))
    ask(AI_QUESTION, headers={"X-Forwarded-For": "203.0.113.9"})
    event, = ai_events._events
    assert set(event) == COLUMNS
    assert USER not in str(event) and "salt" not in str(event) and "203.0.113.9" not in str(event)


def test_an_emergency_reply_survives_a_broken_counter(ask, monkeypatch):
    def broken(*_args, **_kwargs):
        raise RuntimeError("database is down")

    monkeypatch.setattr(ai_events, "_save", broken)
    monkeypatch.setattr(storage, "database_enabled", broken)
    response = ask("My father is having chest pain now.")
    assert response.status_code == 200 and "999" in response.text


def test_a_slow_database_does_not_hold_back_the_reply(monkeypatch):
    release, saved = threading.Event(), []

    def slow(table, row):
        release.wait(5)
        saved.append((table, row["outcome"]))

    monkeypatch.setattr(storage, "database_enabled", lambda: True)
    monkeypatch.setattr(storage, "_insert_database", slow)
    ai_events.record("chatbot", "emergency")
    assert saved == []  # record() came back while the database was still busy
    release.set()
    ai_events._writer.submit(lambda: None).result(timeout=5)
    assert saved == [("ai_events", "emergency")]


def test_a_flood_of_messages_does_not_fill_the_table(monkeypatch):
    clock = {"now": 1000.0}
    monkeypatch.setattr(ai_events, "monotonic", lambda: clock["now"])
    for _ in range(ai_events.MAX_PER_MINUTE + 5):
        ai_events.record("chatbot", "emergency")
    assert len(ai_events._events) == ai_events.MAX_PER_MINUTE
    clock["now"] += 61
    ai_events.record("chatbot", "emergency")
    assert len(ai_events._events) == ai_events.MAX_PER_MINUTE + 1


def test_a_model_without_a_known_price_has_no_cost():
    usage = {"input_tokens": 1000, "output_tokens": 100}
    assert openai_models.cost_usd("gpt-9-new", usage) is None and openai_models.cost_usd("gpt-6-luna", usage) > 0
