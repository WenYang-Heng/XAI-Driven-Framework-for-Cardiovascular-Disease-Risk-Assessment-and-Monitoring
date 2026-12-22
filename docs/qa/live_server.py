"""The QA server (in memory, no database, no email) with the REAL OpenAI, on http://localhost:8040. COSTS MONEY.

Only with the owner's approval, and with the limit they gave:   cd server-api && LIVE_LIMIT_RM=0.05 .venv/Scripts/python ../docs/qa/live_server.py
then, in another terminal:                                      node docs/qa/live_check.cjs
A request that could pass the limit is refused, as is any after 14. GET /live/state shows what was spent.
"""
import os
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "server-api")); sys.path.insert(0, str(REPO / "docs/qa"))
from dotenv import dotenv_values
import openai
Real = openai.OpenAI
import qa_server  # replaces openai.OpenAI by its fake and blanks database, mail and admin settings
from scripts.eval_paid import EMBEDDING_PRICE, MODEL_PRICE
from types import SimpleNamespace
os.environ["OPENAI_API_KEY"] = dotenv_values(REPO / "server-api/.env")["OPENAI_API_KEY"]
LIMIT, RATE, MAX_CALLS = float(os.environ["LIVE_LIMIT_RM"]), 4.19, 14  # no default: the limit comes with the approval
M = {"rm": 0.0, "calls": 0, "embeddings": 0, "last": None}
price_in, price_out = MODEL_PRICE["input"], MODEL_PRICE["output"]
def embed_price(): return EMBEDDING_PRICE["input"] if isinstance(EMBEDDING_PRICE, dict) else EMBEDDING_PRICE
def room(cost):
    if M["rm"] + cost > LIMIT: raise RuntimeError("limit reached")
def client(**options):
    real = Real(**options)
    def create(**request):
        size = sum(len(m["content"]) for m in request["input"]) / 3
        room((size * price_in + request["max_output_tokens"] * price_out) / 1e6 * RATE)
        if M["calls"] >= MAX_CALLS: raise RuntimeError("call limit reached")
        M["calls"] += 1; M["last"] = {"input": request["input"], "usage": None, "raw": ""}
        def done(usage):
            M["rm"] += (usage.input_tokens * price_in + usage.output_tokens * price_out) / 1e6 * RATE
            M["last"]["usage"] = [usage.input_tokens, usage.output_tokens]
        out = real.responses.create(**request)
        if not request.get("stream"): done(out.usage); M["last"]["raw"] = out.output_text; return out
        def events():
            for e in out:
                if e.type == "response.output_text.delta": M["last"]["raw"] += e.delta
                if e.type in ("response.completed", "response.incomplete"): done(e.response.usage)
                yield e
        return events()
    def embed(**request):
        room(0.001); M["embeddings"] += 1
        out = real.embeddings.create(**request); M["rm"] += out.usage.total_tokens * embed_price() / 1e6 * RATE; return out
    return SimpleNamespace(responses=SimpleNamespace(create=create), embeddings=SimpleNamespace(create=embed))
openai.OpenAI = client
@qa_server.app.get("/live/state")
def state(): return M
if __name__ == "__main__":
    import uvicorn; uvicorn.run(qa_server.app, host="127.0.0.1", port=8040, log_level="warning")
