"""server-api for browser QA: the real app with the proposed rollout settings, no database, no email and no OpenAI.

    cd server-api && .venv/Scripts/python ../docs/qa/qa_server.py      # http://localhost:8010 (or QA_PORT)

Patients use the Tehran model (patient_tehran_qa, tehran_what_if_qa). The older scripts were written for the score card: start the server
with PATIENT_RISK_MODEL=fasterrisk_score_card for them.

Everything is kept in memory and lost on exit. Sign-in is still checked against the project's Supabase Auth.
GET /qa/ai/down makes the fake AI fail, /qa/ai/up brings it back; /qa/ai/calls lists the request kinds sent.
"""

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2] / "server-api"
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

from dotenv import dotenv_values, load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")
from scripts.eval_action_plans import DATABASE_ENV_VARS, block_databases  # noqa: E402

GENERATOR = os.environ.get("QA_GENERATOR", "slots")  # "rules" is what the app uses; the older scripts describe "slots"
for name in list(os.environ):
    # Supabase Auth needs its URL and key; database and mail settings go.
    if (name in DATABASE_ENV_VARS and not name.startswith("SUPABASE")) or name.startswith("SMTP"):
        os.environ[name] = ""
# Sign-in is checked with the browser's public key only: this process holds nothing that could write to the project.
for name in ("SUPABASE_SECRET_KEY", "SUPABASE_SERVICE_ROLE_KEY"):
    os.environ[name] = ""
os.environ["SUPABASE_PUBLISHABLE_KEY"] = dotenv_values(ROOT.parent / "frontend" / ".env")["VITE_SUPABASE_PUBLISHABLE_KEY"]
os.environ.update(OPENAI_API_KEY="qa-fake", ACTION_PLAN_GENERATOR=GENERATOR, ACTION_PLAN_V2_ENABLED="true",
                  OPENAI_ACTION_PLAN_MODEL="gpt-6-luna", OPENAI_CHATBOT_MODEL="gpt-6-luna")
# The scripts send messages faster than a person would. Set AI_LIMIT_PER_PERSON to try the limit itself.
os.environ.setdefault("AI_LIMIT_PER_PERSON", "0")
os.environ.setdefault("AI_LIMIT_PER_DAY", "0")

import openai  # noqa: E402
import uvicorn  # noqa: E402

STATE = {"up": True, "calls": [], "chat": "down", "last_chat": [], "embeddings": 0}


def slot_text(slot: dict, rewrite: bool) -> dict:
    values = [value for value in slot["patient_values"] if not value.replace(".", "").isdigit()]
    return {
        "slot_id": slot["slot_id"], "title": f"{'Swapped' if rewrite else 'AI'} card {'abcdefghij'[int(slot['slot_id'].split('_')[1]) - 1]}", "factor": slot["factor"],
        "difficulty": "easy", "reason": f"Your value {values[0] if values else ''} matters here.", "timeframe": "This week",
        "specific_examples": [*(slot.get("required_examples") or []), "Ask for less kuah"][:4], "next_step": "Start on Monday after lunch.",
        "barrier_plan": "Short on time? Do the smallest version after lunch.", "measure": "Log it each day",
        "target": slot["goal"]["target"], "source_refs": [],
    }


CHAT = {  # what the fake chat model answers (GET /qa/chat/<name>); "down" raises, so the prepared text is used
    "good": "Stopping smoking helps your heart and blood vessels. A good first step is to set a quit date.",
    "cites": "Chemicals in smoke damage the blood vessels, so plaque builds up (US NHLBI Smoking and Your Heart). It also stiffens them (US NHLBI Smoking and Your Heart).",  # says the first, not the second
    "numbers": "Your risk would fall to 3%, which is 60% lower risk.",
    "suggests": "The walk is short on purpose, so it fits after a meal.\n[[What's an easier version? | Should I stop my tablets? | Can I swap it for something else?]]",
    "reversed": "These changes would raise your estimate, so be careful.",
}


def chat_reply(request):
    STATE["calls"].append("chat")
    STATE["last_chat"] = request["input"]
    if STATE["chat"] not in CHAT:
        raise TimeoutError("fake chat outage")
    text = CHAT[STATE["chat"]]
    if not request.get("stream"):
        return SimpleNamespace(output_text=text, usage=None)
    return iter([SimpleNamespace(type="response.output_text.delta", delta=text[i : i + 9]) for i in range(0, len(text), 9)])


def create(**request):
    if "text" not in request:
        return chat_reply(request)
    name = request["text"]["format"]["name"]
    STATE["calls"].append(name)
    if not STATE["up"]:
        raise TimeoutError("fake outage")
    user = json.loads(request["input"][1]["content"])
    if name == "first_steps":
        items = [{"slot_id": slot["slot_id"], "next_step": f"{slot['goal']['target']}, starting tomorrow."} for slot in user["slots"]]
    else:
        items = [slot_text(slot, "replace_text" in user) for slot in user["slots"]]
    return SimpleNamespace(output_text=json.dumps({"items": items}), usage=SimpleNamespace(input_tokens=1, output_tokens=1))


def no_embeddings(**_request):
    STATE["embeddings"] += 1
    raise RuntimeError("no embeddings in QA")


openai.OpenAI = lambda **_options: SimpleNamespace(
    responses=SimpleNamespace(create=create), embeddings=SimpleNamespace(create=no_embeddings))

from app.main import app  # noqa: E402

block_databases()
from app.services import storage  # noqa: E402

assert not storage.database_enabled() and not storage._supabase_enabled()


@app.get("/qa/ai/{action}")
def qa_ai(action: str) -> dict:
    if action in ("up", "down"):
        STATE["up"] = action == "up"
        STATE["calls"].clear()
    return {"up": STATE["up"], "calls": list(STATE["calls"])}


@app.get("/qa/chat/{mode}")
def qa_chat(mode: str) -> dict:
    STATE["chat"] = mode
    STATE["calls"].clear()
    return {"chat": mode}


@app.get("/qa/last-chat")
def qa_last_chat() -> dict:
    """The messages of the last chat request, as they would have gone to OpenAI, and the requests made so far."""
    return {"input": STATE["last_chat"], "replies": STATE["calls"].count("chat"), "embeddings": STATE["embeddings"]}


read_history = storage.patient_assessment_history


@app.get("/qa/storage/{action}")
def qa_storage(action: str) -> dict:
    """down: reading saved check-ins fails, as in a database outage."""
    def down(_user_id):
        raise ConnectionError("qa: storage is down")

    storage.patient_assessment_history = down if action == "down" else read_history
    return {"storage": action}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("QA_PORT", "8010")), log_level="warning")
