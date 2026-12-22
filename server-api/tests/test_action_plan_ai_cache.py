"""Response cache and token counts for action-plan AI calls, with a fake OpenAI client (no network, no database)."""

import asyncio
import json
from types import SimpleNamespace

import pytest

from app.services import action_plan_ai_service as ai, action_plan_service, chatbot_rag_service
from tests.conftest import PREFS, USER


class FakeClient:
    """Stands in for OpenAI(): counts calls and returns a fixed response with token usage."""

    def __init__(self, output_text: str = '{"ok": true}', usage: tuple[int, int, int] = (100, 20, 50)):
        self.calls: list[dict] = []
        self.output_text = output_text
        self.usage = usage
        self.responses = SimpleNamespace(create=self.create)

    def create(self, **request):
        self.calls.append(request)
        input_tokens, cached, output = self.usage
        return SimpleNamespace(
            output_text=self.output_text,
            usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output, input_tokens_details=SimpleNamespace(cached_tokens=cached)),
        )


@pytest.fixture
def fake_client(monkeypatch):
    client = FakeClient()
    monkeypatch.setattr(ai, "_client", lambda: client)
    return client


@pytest.fixture
def cache(monkeypatch, tmp_path):
    monkeypatch.setenv(ai.CACHE_DIR_ENV, str(tmp_path))
    monkeypatch.delenv(ai.CACHE_MODE_ENV, raising=False)
    for name in ("ENV", "APP_ENV", "FASTAPI_ENV"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


REQUEST = {"model": "gpt-4.1-mini", "temperature": 0.2, "input": [{"role": "user", "content": "fictional"}]}


def test_cache_miss_calls_the_client_and_writes_a_file(fake_client, cache):
    with ai.track_usage() as usage:
        response = ai._create(**REQUEST)
    assert response.output_text == '{"ok": true}'
    assert len(fake_client.calls) == 1
    files = list(cache.glob("response-*.json"))
    assert len(files) == 1
    stored = json.loads(files[0].read_text(encoding="utf-8"))
    found = stored
    assert {key: found[key] for key in ("output_text", "usage")} == {"output_text": '{"ok": true}', "usage": {"input_tokens": 100, "cached_input_tokens": 20, "output_tokens": 50, "reasoning_tokens": 0, "cache_write_tokens": 0}}
    assert usage.live_calls == 1 and usage.cache_hits == 0


def test_cache_hit_skips_the_client(fake_client, cache):
    ai._create(**REQUEST)
    with ai.track_usage() as usage:
        response = ai._create(**REQUEST)
    assert len(fake_client.calls) == 1
    assert response.output_text == '{"ok": true}'
    assert response.usage == {"input_tokens": 100, "cached_input_tokens": 20, "output_tokens": 50, "reasoning_tokens": 0, "cache_write_tokens": 0}
    assert usage.calls == 1 and usage.cache_hits == 1 and usage.live_calls == 0
    assert usage.input_tokens == 100 and usage.live_input_tokens == 0


def test_a_different_request_is_a_different_entry(fake_client, cache):
    ai._create(**REQUEST)
    ai._create(**{**REQUEST, "temperature": 0.7})
    assert len(fake_client.calls) == 2
    assert len(list(cache.glob("response-*.json"))) == 2


def test_volatile_fields_do_not_change_the_key():
    assert ai._cache_key("response", {**REQUEST, "metadata": {"run": 1}}) == ai._cache_key("response", REQUEST)
    assert ai._cache_key("response", REQUEST) != ai._cache_key("response", {**REQUEST, "model": "other"})


@pytest.mark.parametrize("name", ["ENV", "APP_ENV"])
def test_cache_is_ignored_in_production(fake_client, cache, monkeypatch, name):
    monkeypatch.setenv(name, "production")
    monkeypatch.setenv(ai.CACHE_MODE_ENV, "replay")
    assert ai.cache_dir() is None and not ai.replay_only()
    ai._create(**REQUEST)
    ai._create(**REQUEST)
    assert len(fake_client.calls) == 2
    assert list(cache.iterdir()) == []


def test_cache_is_off_without_the_folder_setting(fake_client, monkeypatch):
    monkeypatch.delenv(ai.CACHE_DIR_ENV, raising=False)
    assert ai.cache_dir() is None
    ai._create(**REQUEST)
    ai._create(**REQUEST)
    assert len(fake_client.calls) == 2


def test_replay_only_miss_raises_without_calling_the_api(cache, monkeypatch):
    monkeypatch.setenv(ai.CACHE_MODE_ENV, "replay")

    def no_client():
        raise AssertionError("replay-only must not create an OpenAI client")

    monkeypatch.setattr(ai, "_client", no_client)
    with pytest.raises(ai.AICacheMiss):
        ai._create(**REQUEST)
    ai._require_ai()  # no API key needed when every response comes from the cache


def test_replay_only_hit_works_without_an_api_key(fake_client, cache, monkeypatch):
    ai._create(**REQUEST)
    monkeypatch.setenv(ai.CACHE_MODE_ENV, "replay")
    monkeypatch.setattr(ai, "_client", lambda: (_ for _ in ()).throw(AssertionError("no client in replay")))
    assert ai._create(**REQUEST).output_text == '{"ok": true}'


def test_guideline_search_is_cached_and_replayable(cache, monkeypatch):
    calls = []

    def fake_search(queries, per_query=2, source_ids=None):
        calls.append(queries)
        return {label: [{"id": "c1", "content": "text", "source_name": "CPG", "page": 1, "topic": ""}] for label in queries}

    monkeypatch.setattr(chatbot_rag_service, "search_guidelines", fake_search)
    first = ai._search_guidelines({"blood_pressure": "salt"}, 2, {"msh_hypertension_2018"})
    second = ai._search_guidelines({"blood_pressure": "salt"}, 2, {"msh_hypertension_2018"})
    assert first == second and len(calls) == 1
    monkeypatch.setenv(ai.CACHE_MODE_ENV, "replay")
    with pytest.raises(ai.AICacheMiss):
        ai._search_guidelines({"smoking": "quit"}, 2, {"msh_hypertension_2018"})


def test_usage_adds_up_across_calls_and_holds_counts_only(fake_client, cache):
    with ai.track_usage() as usage:
        ai._create(**REQUEST)
        ai._create(**{**REQUEST, "temperature": 0.5})
        ai._create(**REQUEST)  # cached
    totals = usage.as_dict()
    assert totals["calls"] == 3 and totals["live_calls"] == 2 and totals["cache_hits"] == 1
    assert totals["input_tokens"] == 300 and totals["cached_input_tokens"] == 60 and totals["output_tokens"] == 150
    assert totals["live_input_tokens"] == 200 and totals["live_output_tokens"] == 100
    assert all(isinstance(value, int) for value in totals.values())


def test_calls_outside_a_tracking_block_are_not_counted(fake_client):
    with ai.track_usage() as usage:
        pass
    ai._create(**REQUEST)
    assert usage.calls == 0


# ---------- through the plan generator ----------


def ai_item(factor_key: str, pillar: str, title: str) -> dict:
    return {
        "title": title, "priority": "high", "factor": factor_key, "factor_key": factor_key, "pillar": pillar, "difficulty": "easy",
        "reason": "Fictional reason.", "timeframe": "This week", "specific_examples": ["Example one"], "next_step": "Do a small step.",
        "barrier_plan": "On busy days, do the smallest version.", "measure": "Log it", "target": "Small step",
        "sessions_per_week": 3, "suggested_days": ["monday", "wednesday", "friday"], "helps_with": [], "source_refs": [],
    }


PLAN_JSON = json.dumps({
    "title": "Plan", "summary": "Summary.", "disclaimer": "Not a diagnosis.",
    "items": [
        ai_item("weight", "exercise", "Walk after dinner"),
        ai_item("blood_pressure", "diet", "Less kuah at lunch"),
        ai_item("blood_pressure", "habits", "Check BP at home"),
        ai_item("smoking", "habits", "Set a quit date"),
    ],
})


def run_generate() -> dict:
    return asyncio.run(action_plan_service.generate_action_plan("a-1", USER, regenerate=True, preferences=dict(PREFS)))


def test_plan_metadata_has_token_counts_and_no_text(patient, cache, monkeypatch, capsys):
    # Regenerates with unchanged inputs to replay the AI call; with V2 that would reuse the saved goals instead.
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "false")
    client = FakeClient(output_text=PLAN_JSON, usage=(1200, 0, 600))
    monkeypatch.setattr(ai, "_client", lambda: client)
    monkeypatch.setattr(ai, "openai_available", lambda: True)
    plan = run_generate()
    usage = plan["generation_metadata"]["ai_usage"]
    assert plan["generated_by"] == "ai_assisted"
    assert usage["live_calls"] == len(client.calls) >= 1
    assert usage["input_tokens"] == 1200 * usage["calls"] and usage["output_tokens"] == 600 * usage["calls"]
    assert set(usage) == set(ai.AIUsage().as_dict()) and all(isinstance(value, int) for value in usage.values())
    printed = capsys.readouterr()
    for secret in ("145", "Fictional reason", "kuah"):
        assert secret not in printed.out and secret not in printed.err

    # Same request again: everything comes from the cache, nothing is sent.
    again = run_generate()
    assert len(client.calls) == usage["live_calls"]
    replayed = again["generation_metadata"]["ai_usage"]
    assert replayed["live_calls"] == 0 and replayed["cache_hits"] == replayed["calls"] >= 1


def test_replay_miss_stops_generation_instead_of_using_templates(patient, cache, monkeypatch):
    monkeypatch.setenv(ai.CACHE_MODE_ENV, "replay")
    monkeypatch.setattr(ai, "_client", lambda: (_ for _ in ()).throw(AssertionError("no client in replay")))
    with pytest.raises(ai.AICacheMiss):
        run_generate()


# ---------- reasoning models (gpt-5-mini) ----------


def test_reasoning_tokens_are_counted_and_cached(cache, monkeypatch):
    client = FakeClient()

    def create(**request):
        client.calls.append(request)
        return SimpleNamespace(output_text="{}", usage=SimpleNamespace(
            input_tokens=100, output_tokens=300, input_tokens_details=SimpleNamespace(cached_tokens=0),
            output_tokens_details=SimpleNamespace(reasoning_tokens=200)))

    client.responses = SimpleNamespace(create=create)
    monkeypatch.setattr(ai, "_client", lambda: client)
    with ai.track_usage() as usage:
        ai._create(**REQUEST)
        ai._create(**REQUEST)  # cached: the reasoning count is replayed too
    assert len(client.calls) == 1
    assert usage.output_tokens == 600 and usage.reasoning_tokens == 400


@pytest.mark.parametrize("model, reasoning", [
    ("gpt-4.1-mini", False), ("gpt-4o-mini", False), ("gpt-5-mini", True), ("gpt-5", True), ("o4-mini", True),
    ("gpt-6-luna", True), ("gpt-6.1-terra", True),
    ("gpt-5-chat-latest", False),
])
def test_reasoning_models_are_recognised(model, reasoning):
    assert ai.is_reasoning_model(model) is reasoning


def test_reasoning_models_get_an_effort_instead_of_a_temperature(monkeypatch):
    monkeypatch.setenv("OPENAI_ACTION_PLAN_MODEL", "gpt-5-mini")
    monkeypatch.delenv("OPENAI_ACTION_PLAN_REASONING_EFFORT", raising=False)
    assert ai._sampling() == {"reasoning": {"effort": "minimal"}}
    settings = ai.generation_settings()
    assert settings["temperature"] is None and settings["reasoning_effort"] == "minimal"
    monkeypatch.setenv("OPENAI_ACTION_PLAN_REASONING_EFFORT", "low")
    assert ai._sampling() == {"reasoning": {"effort": "low"}}


def test_other_models_keep_the_temperature_only(monkeypatch):
    monkeypatch.setenv("OPENAI_ACTION_PLAN_MODEL", "gpt-4.1-mini")
    assert ai._sampling() == {"temperature": ai.temperature()}
    assert "reasoning_effort" not in ai.generation_settings()
