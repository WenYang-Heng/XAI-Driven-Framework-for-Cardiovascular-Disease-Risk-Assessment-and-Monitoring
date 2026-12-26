"""Commit 7c: gpt-6-luna request settings on every AI path, checked through the real OpenAI SDK.

A local HTTP server stands in for api.openai.com, so what is asserted is what the installed SDK really sends, parses
and retries. It answers in the documented Responses API shape; it cannot show that OpenAI accepts the request.
"""

import http.server
import json
import threading

import pytest

from app.services import action_plan_ai_service as ai, chatbot_ai_service as chatbot, openai_models as models, storage
from tests.conftest import generate
from tests.test_action_plan_reuse import regenerate

FEATURE_VARIABLES = ("OPENAI_ACTION_PLAN_MODEL", "OPENAI_CHATBOT_MODEL", "OPENAI_ACTION_PLAN_REASONING_EFFORT",
                     "OPENAI_CHATBOT_REASONING_EFFORT", "OPENAI_ACTION_PLAN_TEMPERATURE")


class FakeAPI:
    def __init__(self):
        self.requests: list[dict] = []
        self.text = "Hello"
        self.incomplete = False
        self.status = 200
        api = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                request = json.loads(self.rfile.read(int(self.headers["content-length"])))
                api.requests.append(request)
                if api.status != 200:
                    self.send_response(api.status)
                    self.send_header("content-length", "2")
                    self.end_headers()
                    self.wfile.write(b"{}")
                elif request.get("stream"):
                    self.send_response(200)
                    self.send_header("content-type", "text/event-stream")
                    self.end_headers()
                    for event in api.events():
                        self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())
                else:
                    body = json.dumps(api.response()).encode()
                    self.send_response(200)
                    self.send_header("content-type", "application/json")
                    self.send_header("content-length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def response(self) -> dict:
        return {
            "id": "resp_1", "object": "response", "created_at": 1, "model": "gpt-6-luna", "error": None,
            "status": "incomplete" if self.incomplete else "completed",
            "incomplete_details": {"reason": "max_output_tokens"} if self.incomplete else None,
            "output": [{"type": "message", "id": "m", "role": "assistant", "status": "completed",
                        "content": [{"type": "output_text", "text": self.text, "annotations": []}]}],
            "parallel_tool_calls": True, "tool_choice": "auto", "tools": [],
            "usage": {"input_tokens": 12000, "output_tokens": 300, "total_tokens": 12300,
                      "input_tokens_details": {"cached_tokens": 4000, "cache_write_tokens": 7000},
                      "output_tokens_details": {"reasoning_tokens": 0}},
        }

    def events(self) -> list[dict]:
        deltas = [{"type": "response.output_text.delta", "sequence_number": 2, "item_id": "m", "output_index": 0,
                   "content_index": 0, "delta": piece} for piece in self.text.split("|") if piece]
        return [{"type": "response.created", "sequence_number": 0, "response": self.response()},
                {"type": "response.a_future_event", "sequence_number": 1}, *deltas,
                {"type": "response.incomplete" if self.incomplete else "response.completed", "sequence_number": 9, "response": self.response()}]


@pytest.fixture
def api(monkeypatch):
    fake = FakeAPI()
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_BASE_URL", f"http://127.0.0.1:{fake.server.server_port}/v1")
    monkeypatch.setattr(ai, "_search_guidelines", lambda queries, per_query, source_ids: {label: [] for label in queries})
    for name in FEATURE_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


def is_luna(request: dict) -> bool:
    return request["model"] == "gpt-6-luna" and request["reasoning"] == {"effort": "none"} and not {"temperature", "top_p"} & set(request)


# ---------- settings ----------


@pytest.mark.parametrize("model, effort, expected", [
    ("gpt-6-luna", None, {"reasoning": {"effort": "none"}}), ("gpt-6-luna", "low", {"reasoning": {"effort": "low"}}),
    ("gpt-6-luna", "minimal", {"reasoning": {"effort": "none"}}),  # left over from gpt-5-mini: Luna rejects it
    ("gpt-6.1-sol", "none", {"reasoning": {"effort": "low"}}), ("gpt-5-mini", None, {"reasoning": {"effort": "minimal"}}),
    ("gpt-4.1-mini", "low", {"temperature": 0.2}),
])
def test_each_model_gets_only_settings_it_accepts(model, effort, expected):
    assert models.request_settings(model, effort, 0.2) == expected


def test_an_unsupported_effort_is_logged(capsys):
    models.reasoning_effort("gpt-6-luna", "minimal")
    assert "'minimal' is not supported by gpt-6-luna" in capsys.readouterr().err


def test_environment_variables_still_choose_the_model(monkeypatch):
    monkeypatch.setenv("OPENAI_ACTION_PLAN_MODEL", "gpt-4.1-mini")
    monkeypatch.setenv("OPENAI_CHATBOT_MODEL", "gpt-4.1-mini")
    assert ai._sampling() == {"temperature": ai.temperature()}
    assert chatbot._model_settings() == {"model": "gpt-4.1-mini"}  # exactly the old chatbot request


# ---------- every path, through the SDK ----------


def test_action_plan_writers_send_luna_settings_and_a_strict_schema(api, client, patient, monkeypatch):
    api.text = '{"items": []}'
    for generator in ("legacy", "slots"):
        monkeypatch.setenv("ACTION_PLAN_GENERATOR", generator)
        storage._action_plans.clear()  # a first plan each time, not a "New plan"
        plan = generate(client)  # an unusable answer: the deterministic fallback still makes a plan
        assert plan["items"]
    assert len(api.requests) >= 2 and all(is_luna(request) for request in api.requests)
    names = {request["text"]["format"]["name"] for request in api.requests}
    assert names == {"action_plan", "action_slots"} and all(request["text"]["format"]["strict"] for request in api.requests)
    assert all(request["store"] is False for request in api.requests)


def test_first_steps_send_one_luna_request_even_when_the_server_fails(api, client, patient, monkeypatch):
    monkeypatch.setenv("ACTION_PLAN_V2_ENABLED", "true")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    generate(client)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    api.status = 500
    report = regenerate(client).json()["action_plan"]["generation_metadata"]["regeneration"]
    assert len(api.requests) == 1  # the SDK would send three without max_retries=0
    assert is_luna(api.requests[0]) and api.requests[0]["store"] is False and api.requests[0]["max_output_tokens"] == ai.STEPS_MAX_OUTPUT_TOKENS
    assert report["fallback_reasons"] == {"ai_unavailable": report["eligible"]}


def test_plan_metadata_records_the_effort(api):
    settings = ai.generation_settings()
    assert settings["ai_model"] == "gpt-6-luna" and settings["temperature"] is None and settings["reasoning_effort"] == "none"


def test_chatbot_reply_and_stream(api):
    arguments = {"message": "How can I eat less salt?", "page_context": {}, "conversation_history": []}
    assert chatbot.generate_ai_reply(**arguments)["reply"] == "Hello"
    api.text = "Less |kuah."
    assert list(chatbot.stream_ai_reply(**arguments)) == ["Less ", "kuah."]
    assert len(api.requests) == 2 and all(is_luna(request) and request["max_output_tokens"] == 380 for request in api.requests)
    assert api.requests[1]["stream"] is True
    # Otherwise OpenAI keeps the patient's messages for at least 30 days.
    assert all(request["store"] is False for request in api.requests)


@pytest.mark.parametrize("path", ["message", "stream"])
def test_a_chatbot_answer_cut_off_before_any_text_uses_the_fallback(api, client, monkeypatch, path):
    from app.services import chatbot_rag_service

    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", lambda *args, **kwargs: [])
    api.text, api.incomplete = "", True
    response = client.post(f"/api/chatbot/{path}", json={"message": "How do reminders work?"})
    assert response.status_code == 200 and "Reminders" in response.text and len(api.requests) == 1


# ---------- usage and cut-off answers ----------


def test_cache_write_tokens_are_read_and_kept_in_the_cache(api, monkeypatch, tmp_path):
    monkeypatch.setenv("ACTION_PLAN_AI_CACHE_DIR", str(tmp_path))
    with ai.track_usage() as usage:
        ai._create(model="gpt-6-luna", input="x")
        ai._create(model="gpt-6-luna", input="x")
    assert len(api.requests) == 1
    assert (usage.input_tokens, usage.cached_input_tokens, usage.cache_write_tokens) == (24000, 8000, 14000)
    assert usage.live_cache_write_tokens == 7000
    saved = json.loads(next(tmp_path.glob("response-*.json")).read_text(encoding="utf-8"))
    assert saved["model"] == "gpt-6-luna" and saved["created_at"]


def test_a_cut_off_structured_answer_is_rejected_live_and_replayed_but_still_counted(api, monkeypatch, tmp_path):
    monkeypatch.setenv("ACTION_PLAN_AI_CACHE_DIR", str(tmp_path))
    api.incomplete = True
    with ai.track_usage() as usage:
        for _ in range(2):
            with pytest.raises(models.IncompleteResponse, match="max_output_tokens"):
                ai._create(model="gpt-6-luna", input="x")
    assert len(api.requests) == 1 and usage.calls == 2 and usage.output_tokens == 600


def test_a_cut_off_plan_falls_back_to_templates(api, client, patient):
    api.incomplete = True
    plan = generate(client)
    assert plan["generated_by"] == "rule_based" and plan["items"]
