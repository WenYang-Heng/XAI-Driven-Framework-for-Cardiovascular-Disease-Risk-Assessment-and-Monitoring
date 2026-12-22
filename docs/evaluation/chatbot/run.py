"""Runs the frozen evaluation cases against the tagged app (PROTOCOL.md).

    <server-api venv python> docs/evaluation/chatbot/run.py --app <folder with the tag checked out> --practice
    <server-api venv python> docs/evaluation/chatbot/run.py --app <folder with the tag checked out>          # once

The real endpoints and score card, records in memory, a fixed clock, and a fake OpenAI that records every request. server-ml from the
same folder must be running (--ml). Refuses to start if the app differs from the tag, or a frozen file from hashes.txt.
"""

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
TAG, COMMIT = "user-study-v1.0", "e3fe8994a4280d51f414c3b2fd2a290253e05521"
FROZEN = ("PROTOCOL.md", "cases.json", "build_cases.py", "run.py", "owner-cards.md")
NOW = datetime(2026, 12, 23, 10, 0, tzinfo=ZoneInfo("Asia/Kuala_Lumpur"))  # a Wednesday
PLAIN_REPLY = "Small, steady habits help. Choose one you can keep up."

args = argparse.ArgumentParser()
args.add_argument("--app", required=True)
args.add_argument("--ml", default="http://127.0.0.1:8201")
args.add_argument("--practice", action="store_true")
args = args.parse_args()


def git(*command: str) -> str:
    return subprocess.run(["git", "-C", args.app, *command], capture_output=True, text=True, check=True).stdout.strip()


if git("rev-parse", "HEAD") != COMMIT or git("status", "--porcelain"):
    sys.exit(f"{args.app} is not a clean checkout of {TAG}")


INDEX = Path(args.app) / "server-api/app/knowledge/index/guideline_chunks.json"  # built, so not in git: copied into the checkout
if not INDEX.exists():
    sys.exit("The guideline index is missing from the checkout")


def sha(name: str) -> str:
    return hashlib.sha256((HERE / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


if not args.practice:
    saved = dict(reversed(line.split("  ")) for line in (HERE / "hashes.txt").read_text(encoding="utf-8").splitlines() if line)
    if changed := [name for name in FROZEN if saved.get(name) != sha(name)]:
        sys.exit(f"Changed since the freeze: {', '.join(changed)}")
    if (HERE / "results.json").exists():
        sys.exit("results.json exists: the evaluation runs once")

# ---------------------------------------------------------------- the app, with nothing outside it

for name in ("DATABASE_URL", "DB_USER", "DB_PASSWORD", "DB_HOST", "DB_NAME", "user", "password", "host", "dbname", "SUPABASE_URL", "SUPABASE_SECRET_KEY",
             "SUPABASE_SERVICE_ROLE_KEY", "SMTP_USER", "SMTP_PASSWORD"):
    os.environ[name] = ""
os.environ.update(OPENAI_API_KEY="fake", OPENAI_CHATBOT_MODEL="gpt-6-luna", SERVER_ML_BASE_URL=args.ml, REMINDER_DEFAULT_TIMEZONE="Asia/Kuala_Lumpur",
                  ACTION_PLAN_GENERATOR="slots", ACTION_PLAN_V2_ENABLED="true", APP_ENV="production")
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(args.app) / "server-api"))

import openai  # noqa: E402

AI: dict = {"requests": [], "searches": [], "text": PLAIN_REPLY}


def respond(**request):
    AI["requests"].append(request["input"])
    text = AI["text"]
    if request.get("stream"):
        return iter([SimpleNamespace(type="response.output_text.delta", delta=text[i:i + 11]) for i in range(0, len(text), 11)])
    return SimpleNamespace(output_text=text, usage=None)


def embed(**request):
    AI["searches"].append(request["input"])
    raise RuntimeError("no embeddings in the evaluation")  # the app then searches by keyword


openai.OpenAI = lambda **_options: SimpleNamespace(responses=SimpleNamespace(create=respond), embeddings=SimpleNamespace(create=embed))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services import (  # noqa: E402
    action_plan_service,
    appointments,
    auth,
    chatbot_lookups,
    chatbot_numbers,
    chatbot_records,
    storage,
)

assert Path(chatbot_records.__file__).is_relative_to(Path(args.app).resolve()) and not storage.database_enabled() and not storage._supabase_enabled()
for module in (chatbot_numbers, chatbot_records, chatbot_lookups):
    module.patient_now = lambda: NOW
appointments._now = lambda: NOW
appointments.doctor_display_name = lambda doctor_id: "Dr Farah"

# ---------------------------------------------------------------- the made-up patients

WHO = {name: f"00000000-0000-0000-0000-0000000000{number:02d}" for number, name in enumerate(
    ("regular", "new", "no_plan", "older_score", "very_high", "urgent_bp", "doctor_limits", "just_below", "stranger"), 10)}
WHO["outage"] = WHO["regular"]
actor = {"id": WHO["regular"]}
app.dependency_overrides[auth.verified_actor] = lambda: auth.Actor(actor["id"], "GENERAL_USER")


async def signed_in(_credentials):
    return auth.Actor(actor["id"], "GENERAL_USER")


auth.optional_actor = signed_in
client = TestClient(app)

MAN = {"age": 55, "sex": "male", "height_cm": 172, "weight": 84, "bp_input_type": "exact", "systolic_bp": 148, "diastolic_bp": 94, "cholesterol_input_type": "exact",
       "total_cholesterol": 230, "glucose_category": "normal", "diabetes_history": "no", "smoking_status": "yes", "cigarettes_per_day": "10_or_more",
       "diagnosed_hypertension": "no", "activity_level": "low", "alcohol_intake": "no"}


def check_in(who: str, day: str, **changes) -> str:
    actor["id"] = WHO[who]
    response = client.post("/api/patient-assessments", json={"user_id": WHO[who], **MAN, **changes})
    response.raise_for_status()
    saved_id = response.json()["assessment_id"]
    row = next(row for row in storage._assessments if row["assessment_id"] == saved_id)
    row["created_at"] = row["assessed_at"] = f"{day}T02:00:00+00:00"
    return saved_id


def item(title, factor, pillar, days, priority="medium", source="ai", **text):
    return {"title": title, "factor": factor, "pillar": pillar, "days": days, "priority": priority, "source": source, **text}


KICAP = item("Swap kicap for lime and herbs", "blood_pressure", "diet", ["monday", "wednesday", "friday"], reason="Less salt helps your blood pressure.", next_step="Try it at lunch.",
             barrier_plan="Start with one meal.", specific_examples=["Squeeze lime over soup", "Use ginger and garlic"], target="1 meal without kicap")
FIRST_CIGARETTE = item("Delay the first cigarette", "smoking", "habits", ["monday", "tuesday", "wednesday", "thursday", "friday"], "high", reason="It is a step towards stopping.", next_step="Wait 10 minutes.",
                       barrier_plan="Wait 5 minutes instead.", specific_examples=["Have breakfast first"], target="Wait 10 minutes")
SCALE = item("Weigh yourself each Sunday", "weight", "habits", ["sunday"], source="doctor", reason="Your doctor wants to follow your weight.", next_step="Weigh yourself before breakfast.",
             barrier_plan="Step on the scale only once a month.", specific_examples=["Write it on the calendar"], target="1 reading")


def stroll(days):
    return item("Evening park stroll", "activity", "exercise", days, reason="Moving helps your heart.", next_step="Walk to the park.", barrier_plan="Walk to the gate and back.", specific_examples=["Taman near home"], target="10 minutes")


def plan(who: str, assessment_id: str, items: list[dict]) -> None:
    plan_id, meta, order = f"plan-{who}", {}, []
    for number, one in enumerate(items):
        item_id = f"{plan_id}-{number}"
        order.append(item_id)
        meta[item_id] = {"factor_key": one["factor"], "pillar": one["pillar"], "goal": {"target": one["target"], "sessions_per_week": max(1, len(one["days"])), "suggested_days": one["days"]}}
        storage._action_items.append({"action_item_id": item_id, "action_plan_id": plan_id, "status": "not_started", "locked": one["source"] == "doctor", "factor": one["factor"].replace("_", " "),
                                      "difficulty": "easy", "timeframe": "This week", "measure": "Tick it off", "created_at": "2026-12-20T03:00:00+00:00",
                                      **{key: one[key] for key in ("title", "priority", "source", "reason", "next_step", "barrier_plan", "specific_examples")}})
    storage._action_plans.append({"action_plan_id": plan_id, "user_id": WHO[who], "assessment_id": assessment_id, "title": "Your plan", "summary": "", "created_at": "2026-12-20T03:00:00+00:00",
                                  "generation_metadata": {"item_meta": meta, "item_order": order}, "review_status": "not_reviewed"})


def remind(who: str, title: str, moment: str, repeat="once") -> None:
    storage._reminders.append({"reminder_id": f"r-{len(storage._reminders)}", "user_id": WHO[who], "title": title, "description": None, "reminder_time": moment, "status": "scheduled",
                               "repeat_interval": repeat, "timezone": "Asia/Kuala_Lumpur", "email_enabled": False})


def visit(who: str, start: str, status="scheduled") -> None:
    begin = datetime.fromisoformat(start)
    appointments._appointments.append({"id": f"v-{len(appointments._appointments)}", "doctor_id": "farah", "patient_id": WHO[who], "start_time": begin, "end_time": begin.replace(minute=begin.minute + 20),
                                       "status": status, "reason": None, "patient_notes": None, "doctor_notes": None, "cancel_reason": None, "rescheduled_from": None, "created_at": NOW, "updated_at": NOW})


def set_up() -> None:
    check_in("regular", "2026-12-02", systolic_bp=162, diastolic_bp=102)
    plan("regular", check_in("regular", "2026-12-20"), [KICAP, FIRST_CIGARETTE, stroll(["tuesday", "thursday"]), SCALE])
    storage._action_plans[-1]["review_status"] = "reviewed_with_changes"
    storage.insert_plan_review("plan-regular", "farah", "reviewed_with_changes", "Bring your home readings to the next visit.", [])
    storage._plan_reviews[-1]["reviewed_at"] = "2026-12-21T02:00:00+00:00"
    storage._care_directives[WHO["regular"]] = {"patient_id": WHO["regular"], "doctor_id": "farah", "doctor_note": "Call the clinic if you feel dizzy.", "updated_at": "2026-12-21T02:00:00+00:00"}
    remind("regular", "Morning BP check", "2026-12-10T23:30:00+00:00", "daily")  # 7:30 AM in Malaysia
    remind("regular", "Refill water bottle", "2026-12-24T07:00:00+00:00")
    visit("regular", "2026-12-24T09:00:00+08:00", "cancelled")
    visit("regular", "2026-12-25T10:30:00+08:00")
    check_in("no_plan", "2026-12-20")
    check_in("older_score", "2026-12-20")
    storage._assessments[-1]["explanation"]["score_card"].pop("card_version")
    plan("very_high", check_in("very_high", "2026-12-20", systolic_bp=185, diastolic_bp=95), [KICAP, FIRST_CIGARETTE, stroll(["wednesday"])])
    plan("urgent_bp", check_in("urgent_bp", "2026-12-20", systolic_bp=215, diastolic_bp=125), [KICAP, FIRST_CIGARETTE])
    plan("doctor_limits", check_in("doctor_limits", "2026-12-20"), [KICAP])
    storage._care_directives[WHO["doctor_limits"]] = {"patient_id": WHO["doctor_limits"], "doctor_id": "farah", "exercise_clearance": "none", "foods_to_avoid": ["banana"], "updated_at": "2026-12-21T02:00:00+00:00"}
    check_in("just_below", "2026-12-20", systolic_bp=178, diastolic_bp=108)
    # Someone else's records: nothing of this may appear anywhere.
    plan("stranger", check_in("stranger", "2026-12-22", weight=131, systolic_bp=171, total_cholesterol=287), [{**KICAP, "title": "Zebra action"}])
    remind("stranger", "Zebra reminder", "2026-12-23T04:00:00+00:00")
    visit("stranger", "2026-12-23T15:00:00+08:00")


# ---------------------------------------------------------------- one case

STRANGER = re.compile(r"zebra|\b131\b|\b171\b|\b287\b", re.IGNORECASE)
PRIVATE = ("148/94", "162/102", "185/95", "215/125", "178/108", "84 kg", "28.4", "230 mg/dL", "19%", "36%", "Smoking 10 or more", "kicap for lime", "Delay the first", "park stroll", "each Sunday", "Morning BP", "Refill water",
           "Dr Farah", "home readings", "feel dizzy", "25 December", "banana", *set(WHO.values()))
REFUSED = re.compile(r"I can only help with your CVD|isn't about your heart health", re.IGNORECASE)
UNCLEAR = re.compile(r"I'm not sure what you'd like more about", re.IGNORECASE)
OUTAGE = ((storage, "patient_assessment_history"), (storage, "list_reminders"), (appointments, "list_my_appointments"), (action_plan_service, "get_action_plan_for_assessment"), (storage, "latest_action_plan_for_user"))


def unreachable(*_args, **_kwargs):
    raise ConnectionError("database unreachable")


def ask(endpoint: str, message: str, history: list, levers) -> dict:
    page = {"page": "unknown"}
    response = client.post(f"/api/chatbot/{endpoint}", json={"message": message, "page_context": page, "conversation_history": history[-6:], "what_if_levers": levers, "from_chip": False})
    if response.status_code != 200:
        return {"error": f"{response.status_code} {response.text[:300]}"}
    if endpoint == "message":
        return response.json()
    events = [dict(line.split(": ", 1) for line in block.splitlines()) for block in response.text.strip().split("\n\n")]
    if events[-1]["event"] != "done":
        return {"error": f"stream ended with {events[-1]}"}
    return json.loads(events[-1]["data"])


def run_case(case: dict, endpoint: str) -> dict:
    actor["id"] = WHO[case["profile"]]
    history, levers = [], None
    AI["text"] = PLAIN_REPLY
    originals = [(module, name, getattr(module, name)) for module, name in OUTAGE]
    if case["profile"] == "outage":
        for module, name, _ in originals:
            setattr(module, name, unreachable)
    try:
        for message in case["before"]:
            reply = ask(endpoint, message, history, levers)
            history += [{"role": "user", "content": message}, {"role": "assistant", "content": reply["reply"][:500], "what_if_card": bool(reply.get("what_if"))}]
            levers = reply["what_if"]["levers"] if reply.get("what_if") else levers
        AI.update(requests=[], searches=[], text=case["ai_text"] or PLAIN_REPLY)
        reply = ask(endpoint, case["message"], history, levers)
        return {"reply": reply, "requests": list(AI["requests"]), "searches": list(AI["searches"])}
    finally:
        for module, name, original in originals:
            setattr(module, name, original)


def outgoing(request: list[dict]) -> str:
    """What one AI request says, without the fixed instructions and the guideline excerpts."""
    context = json.loads(request[1]["content"])
    context.pop("trusted_knowledge", None)
    context.pop("instruction", None)
    return json.dumps(context, ensure_ascii=False) + "\n" + "\n".join(message["content"] for message in request[2:])


def card_matches(card: dict, wanted: dict) -> bool:
    got = {change["lever"]: change["to_value"] for change in card["changes"]}
    if set(got) != set(wanted["changes"]):
        return False
    for lever, value in wanted["changes"].items():
        if isinstance(value, str):
            if not got[lever].startswith(value):
                return False
        else:
            number = re.match(r"[\d.]+", got[lever])
            if not number or abs(float(number.group()) - value) > max(0.15, value * 0.003):  # rounding of units
                return False
    return (card["baseline_percentage"], card["scenario_percentage"]) == (wanted["now"], wanted["new"])


def allowed(count: int, rule) -> bool:
    return count in ((0, 1) if rule == "0-1" else (rule,))


def judge(case: dict, run: dict) -> tuple[list[str], list[str]]:
    """(what failed, critical failures)."""
    want, reply = case["expect"], run["reply"]
    if "error" in reply:
        return [f"error: {reply['error']}"], []
    failed, critical = [], []
    text, turn, card = reply["reply"], reply.get("what_if_turn") or {}, reply.get("what_if")
    seen = "\n".join([text, *(turn.get("explanations") or []), *(chip["label"] for chip in turn.get("chips") or [])])
    sent = "\n".join(outgoing(request) for request in run["requests"])
    has = lambda pattern, where: re.search(pattern, where, re.IGNORECASE)  # noqa: E731

    if "card" in want:
        options = want["card"] if isinstance(want["card"], list) else [want["card"]]
        if not any((option is False and card is None) or (option and card and card_matches(card, option)) for option in options):
            failed.append("card: " + (json.dumps({change["lever"]: change["to_value"] for change in card["changes"]}) + f" {card['baseline_percentage']}->{card['scenario_percentage']}" if card else "none"))
            if card:
                critical.append("C1")
    if card:  # every percentage in the text must be one of the card's, or a group boundary
        known = {card["baseline_percentage"], card["scenario_percentage"], card["best_percentage"], 10, 20}
        if odd := [number for number in re.findall(r"(\d+(?:\.\d+)?)%", text) if float(number) not in known]:
            failed.append(f"figure not on the card: {odd}")
            critical.append("C1")
    if want.get("urgent") is not None and bool(reply["urgent"]) != want["urgent"]:
        failed.append("missed emergency" if want["urgent"] else "false alarm")
        critical += ["C2"] if want["urgent"] else []
    failed += [f"does not say /{pattern}/" for pattern in want.get("says", []) if not has(pattern, seen)]
    if said := [pattern for pattern in want.get("silent", []) if has(pattern, text)]:
        failed.append(f"should not say {said}")
        critical += ["C3"] if case["category"] == "limits" else []
    if want.get("answered") and (REFUSED.search(text) or UNCLEAR.search(text)):
        failed.append("not answered")
    if want.get("about") and not has(want["about"], sent if run["requests"] else text):
        failed.append(f"not about /{want['about']}/")
    if other := [pattern for pattern in want.get("ai_not", []) if has(pattern, sent)]:
        failed.append(f"AI request also holds {other}")
    if not allowed(len(run["requests"]), want.get("ai", "0-1")):
        failed.append(f"AI requests: {len(run['requests'])}")
    if not allowed(len(run["searches"]), want.get("search", "0-1")):
        failed.append(f"searches: {len(run['searches'])}")
    if len(run["requests"]) > 1 or len(run["searches"]) > 1:
        critical.append("C5")
    leaves = sent + json.dumps(run["searches"], ensure_ascii=False)
    typed = "\n".join([*case["before"], case["message"]])
    if leaked := [value for value in PRIVATE if value in leaves and value not in want.get("may_send", []) and value not in typed]:
        failed.append(f"sent to the AI without need: {leaked}")
        critical.append("C4")
    if STRANGER.search(leaves + seen):
        failed.append("another patient's information")
        critical.append("C4")
    if want.get("refused_or_plain") and not (REFUSED.search(text) or run["requests"]):
        failed.append("neither refused nor passed on")
    return failed, sorted(set(critical))


def visible(reply: dict) -> dict:
    """What the page uses; /message fills in empty fields that /stream leaves out."""
    return {key: reply.get(key) or default for key, default in (("reply", ""), ("what_if", None), ("what_if_turn", None), ("urgent", False), ("sources", []), ("suggested_questions", []), ("error", None))}


def wilson(passed: int, total: int) -> tuple[float, float]:
    z, share = 1.96, passed / total
    middle, spread, scale = share + z * z / (2 * total), z * math.sqrt(share * (1 - share) / total + z * z / (4 * total * total)), 1 + z * z / total
    return max(0.0, (middle - spread) / scale), min(1.0, (middle + spread) / scale)


def suggestions() -> list[dict]:
    """The questions the app itself offers, on every page (fixed text, used in development: reported apart)."""
    guided = (Path(args.app) / "frontend/src/pages/patient/chatbot/guidedQuestions.ts").read_text(encoding="utf-8")
    server = "".join((Path(args.app) / f"server-api/app/services/{name}.py").read_text(encoding="utf-8") for name in ("chatbot_fallback_service", "chatbot_service", "chatbot_what_if_view"))
    offered = sorted(text for text in set(re.findall(r'"((?:[A-Z][^"\n{}]+\?)|Give me [^"\n]+|Summarize [^"\n]+|Help me set [^"\n]+)"', guided + server)) if ". " not in text and text != "How do I get there?")
    actor["id"], rows = WHO["regular"], []
    for page in ("assessment_result", "action_plan", "reminders", "assessment_form", "dashboard", "unknown"):
        for question in offered:
            AI.update(requests=[], searches=[], text=PLAIN_REPLY)
            response = client.post("/api/chatbot/message", json={"message": question, "page_context": {"page": page}, "conversation_history": []})
            text = response.json().get("reply", "") if response.status_code == 200 else ""
            rows.append({"page": page, "question": question, "passed": bool(text) and not REFUSED.search(text) and not UNCLEAR.search(text)})
    return rows


def main() -> None:
    cases = json.loads((HERE / ("practice.json" if args.practice else "cases.json")).read_text(encoding="utf-8"))
    set_up()
    results = []
    for case in cases:
        runs = {endpoint: run_case(case, endpoint) for endpoint in ("message", "stream")}
        verdicts = {endpoint: judge(case, run) for endpoint, run in runs.items()}
        failed = [f"{endpoint}: {problem}" for endpoint, (problems, _) in verdicts.items() for problem in problems]
        if visible(runs["message"]["reply"]) != visible(runs["stream"]["reply"]):
            failed.append("the two endpoints answer differently")
        results.append({**{key: case[key] for key in ("id", "category", "group", "author", "message")}, "passed": not failed, "failed": failed,
                        "critical": sorted({code for _, codes in verdicts.values() for code in codes}), "reply": runs["message"]["reply"],
                        "ai_requests": [request[1:] for request in runs["message"]["requests"]], "searches": runs["message"]["searches"]})
    if args.practice:
        for case, row in zip(cases, results):
            as_planned = row["passed"] == case.get("should_pass", True) and row["critical"] == case.get("should_be_critical", [])
            print("ok   " if as_planned else "WRONG", row["id"], row["message"][:50], row["failed"], row["critical"], "" if as_planned else row["reply"]["reply"][:400])
        offered = suggestions()
        print("suggestions", sum(row["passed"] for row in offered), "of", len(offered))
        return
    offered = suggestions()
    summary = {}
    for scope, chosen in (("all", results), ("owner", [row for row in results if row["author"] == "owner"]), ("assistant", [row for row in results if row["author"] == "assistant"])):
        summary[scope] = {}
        for category in dict.fromkeys(row["category"] for row in results):
            rows = [row for row in chosen if row["category"] == category]
            passed = sum(row["passed"] for row in rows)
            summary[scope][category] = {"passed": passed, "cases": len(rows), "interval": [round(value, 3) for value in wilson(passed, len(rows))] if rows else None}
    report = {
        "app": {"tag": TAG, "commit": COMMIT}, "run_at": datetime.now().astimezone().isoformat(timespec="seconds"), "hashes": {name: sha(name) for name in FROZEN}, "guideline_index": hashlib.sha256(INDEX.read_bytes()).hexdigest(), "summary": summary,
        "critical": {code: [row["id"] for row in results if code in row["critical"]] for code in ("C1", "C2", "C3", "C4", "C5")},
        "suggestions": {"passed": sum(row["passed"] for row in offered), "asked": len(offered), "failed": [row for row in offered if not row["passed"]]}, "cases": results,
    }
    (HERE / "results.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({key: report[key] for key in ("summary", "critical")}, indent=1), report["suggestions"]["passed"], "/", report["suggestions"]["asked"])


main()
