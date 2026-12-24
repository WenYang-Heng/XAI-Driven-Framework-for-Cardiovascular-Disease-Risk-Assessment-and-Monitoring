"""The limit on requests that can spend OpenAI credit. "Hello" gets a prepared reply, so nothing here calls OpenAI."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import action_plan_service, ai_usage_limit, auth
from tests.conftest import PREFS, USER

PLAN = {"assessment_id": "a-1", "user_id": USER, "regenerate": True, "preferences": PREFS}


@pytest.fixture(autouse=True)
def small_limits(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("AI_LIMIT_PER_PERSON", "2")
    monkeypatch.setenv("AI_LIMIT_PER_DAY", "5")


@pytest.fixture
def clock(monkeypatch):
    """Moves time forward: clock(seconds)."""
    time = {"now": 1000.0}
    monkeypatch.setattr(ai_usage_limit, "monotonic", lambda: time["now"])
    return lambda seconds: time.update(now=time["now"] + seconds)


@pytest.fixture
def plans(monkeypatch):
    """Records the plan requests that got past the limit."""
    made = []

    async def make(*_args, **_kwargs):
        made.append(1)
        return {"items": []}

    monkeypatch.setattr(action_plan_service, "generate_action_plan", make)
    monkeypatch.setattr(action_plan_service, "swap_action_item", make)
    return made


def ask(address="203.0.113.1", message="Hello", path="message", token=None):
    headers = {"X-Forwarded-For": address, **({"Authorization": f"Bearer {token}"} if token else {})}
    return TestClient(app).post(f"/api/chatbot/{path}", json={"message": message}, headers=headers)


@pytest.mark.parametrize("path", ["message", "stream"])
def test_the_chat_stops_at_the_limit_and_says_when_to_come_back(clock, path):
    assert [ask(path=path).status_code for _ in range(3)] == [200, 200, 429]
    clock(60)
    refused = ask(path=path)
    assert refused.json()["detail"] == "You've reached the limit for now. Please try again in 9 minutes."
    assert refused.headers["retry-after"] == "540"


def test_a_refused_request_does_not_lengthen_the_wait(clock):
    ask(), ask()
    clock(599)
    assert ask().json()["detail"] == "You've reached the limit for now. Please try again in 1 minute."
    clock(1)
    assert ask().status_code == 200


def test_visitors_are_counted_apart_by_the_address_the_proxy_saw():
    ask(), ask()
    assert ask("203.0.113.2").status_code == 200
    # Only the last address comes from our proxy. Anything before it was sent by the visitor.
    assert ask("198.51.100.7, 203.0.113.1").status_code == 429


def test_signed_in_people_are_counted_by_account(monkeypatch):
    async def verified(credentials):
        return auth.Actor(credentials.credentials, "GENERAL_USER")

    monkeypatch.setattr(auth, "verified_actor", verified)
    assert ask("203.0.113.1", token="ana").status_code == 200
    assert ask("203.0.113.2", token="ana").status_code == 200
    assert ask("203.0.113.3", token="ana").status_code == 429
    assert ask("203.0.113.1", token="ben").status_code == 200


@pytest.mark.parametrize("path", ["message", "stream"])
def test_an_emergency_is_always_answered(path):
    ask(), ask()
    assert ask().status_code == 429
    urgent = ask(message="I have crushing chest pain right now", path=path)
    assert urgent.status_code == 200 and "999" in urgent.text


def test_everyone_shares_a_daily_total(clock):
    assert [ask(f"203.0.113.{n}").status_code for n in range(6)] == [200] * 5 + [429]
    assert ask("203.0.113.50").json()["detail"] == "The AI assistant has reached its daily limit. Please try again in 24 hours."
    clock(24 * 3600)
    assert ask("203.0.113.50").status_code == 200


def test_plans_and_swaps_share_the_allowance_with_the_chat(client, plans):
    assert client.post("/api/action-plans/generate", json=PLAN).status_code == 200
    assert client.post("/api/action-plans/p-1/items/i-1/swap").status_code == 200
    assert client.post("/api/action-plans/generate", json=PLAN).status_code == 429
    assert client.post("/api/action-plans/p-1/items/i-1/swap").status_code == 429
    assert len(plans) == 2


def test_nothing_is_limited_without_a_key(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    assert {ask().status_code for _ in range(8)} == {200}


def test_zero_turns_a_limit_off(monkeypatch):
    monkeypatch.setenv("AI_LIMIT_PER_PERSON", "0")
    assert [ask().status_code for _ in range(6)] == [200] * 5 + [429]
    monkeypatch.setenv("AI_LIMIT_PER_DAY", "0")
    assert ask().status_code == 200


@pytest.mark.parametrize("value", [None, "", "lots"])
def test_a_missing_or_wrong_setting_keeps_the_default_limit(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("AI_LIMIT_PER_PERSON")
    else:
        monkeypatch.setenv("AI_LIMIT_PER_PERSON", value)
    monkeypatch.setenv("AI_LIMIT_PER_DAY", "0")
    assert [ask().status_code for _ in range(31)] == [200] * 30 + [429]
