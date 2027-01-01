"""The chat answers from the patient's own saved records (stage 8, commit 6): the right record, for the right account, with the
action plan's safety limits, and nothing sent to the AI that the question does not need. Fictional patients, fake AI."""

import json
import re
from datetime import timedelta
from pathlib import Path

import pytest

from app.main import app
from app.models import ActionPlanPreferences
from app.services import (
    action_plan_service,
    appointments,
    auth,
    chatbot_ai_service,
    chatbot_fallback_service,
    chatbot_lookups,
    chatbot_rag_service,
    chatbot_what_if,
    score_card,
    storage,
)
from app.services.chatbot_numbers import patient_now
from app.services.chatbot_records import Limits
from app.services.chatbot_service import broken_limit
from tests.conftest import USER
from tests.test_chatbot_router import REAL_RETRIEVE
from tests.test_chatbot_what_if_endpoint import ai, ask, events, fake_ml, history, history_item, signed_in  # noqa: F401 (fixtures)
from tests.test_chatbot_what_if_sequence import Chat, client, outgoing

OTHER = "00000000-0000-0000-0000-00000000beef"
DAYS = chatbot_lookups.DAYS
TODAY = DAYS[patient_now().weekday()]
ANOTHER_DAY = DAYS[(patient_now().weekday() + 3) % 7]


def factor(key, label, weight, changeable=True):
    return {"key": key, "label": label, "weight": weight, "applies": True, "changeable": changeable}


AGE, SMOKING = factor("age", "Your age (50 or older)", 4, False), factor("smoking", "Smoking 10 or more cigarettes a day", 2)


def check_in(assessment_id="assess-1", factors=(AGE, SMOKING), **overrides):
    explanation = {"score_card": {"card_version": score_card.CARD_VERSION, "factors": list(factors)}}
    return history_item(**{"assessment_id": assessment_id, "explanation": explanation, **overrides})


def action(title, factor_key="weight", pillar="diet", days=(), sessions=3, **overrides):
    return {
        "action_item_id": title, "title": title, "factor_key": factor_key, "factor": factor_key.replace("_", " "), "pillar": pillar, "priority": "medium", "source": "ai", "locked": False,
        "reason": f"Reason for {title}.", "next_step": f"First step for {title}.", "barrier_plan": f"Easier version of {title}.", "specific_examples": [f"Example of {title}"],
        "goal": {"target": f"Target of {title}", "sessions_per_week": sessions, "suggested_days": list(days)}, **overrides,
    }


PLAN_ITEMS = [
    action("Half plate of vegetables", days=[TODAY]),
    action("Walk after dinner", "activity", "exercise", days=[TODAY]),
    action("Swap fried food", "cholesterol", days=[ANOTHER_DAY]),
    action("Book a check-up", "high_risk", "habits", sessions=1, priority="high"),
]


@pytest.fixture
def plan(monkeypatch):
    """The saved plan for assess-1; change `plan["items"]` per test, or clear it for "no plan"."""
    saved = {"action_plan_id": "plan-1", "items": [dict(item) for item in PLAN_ITEMS], "review": {"status": "not_reviewed"}, "generation_metadata": {}}
    monkeypatch.setattr(action_plan_service, "get_action_plan_for_assessment", lambda assessment_id, user_id: saved if saved and (assessment_id, user_id) == ("assess-1", USER) else None)
    monkeypatch.setattr(storage, "latest_action_plan_for_user", lambda user_id: saved if saved and user_id == USER else None)
    return saved


@pytest.fixture
def reminders(monkeypatch):
    rows = []
    monkeypatch.setattr(storage, "list_reminders", lambda user_id: [row for row in rows if row["user_id"] == user_id])
    return rows


def reminder(title, moment, user_id=USER, **overrides):
    return {"user_id": user_id, "title": title, "reminder_time": moment.isoformat(), "status": "scheduled", "repeat_interval": "once", "timezone": "Asia/Kuala_Lumpur", **overrides}


@pytest.fixture
def visits(monkeypatch):
    rows = []
    monkeypatch.setattr(appointments, "list_my_appointments", lambda patient_id, scope: [row for row in rows if row["patient_id"] == patient_id and scope == "upcoming"])
    monkeypatch.setattr(appointments, "assigned_doctor_id", lambda patient_id: "doc-1" if patient_id == USER else None)
    monkeypatch.setattr(appointments, "doctor_display_name", lambda doctor_id: "Dr Lim")
    return rows


@pytest.fixture
def searches(monkeypatch):
    calls = []
    monkeypatch.setattr(chatbot_rag_service, "retrieve_guidelines", lambda message, previous=None, **kwargs: calls.append(message) or [])
    return calls


@pytest.fixture(params=["message", "stream"])
def chat(request, signed_in, history, fake_ml, ai, monkeypatch, searches, plan, reminders, visits):  # noqa: F811
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", REAL_RETRIEVE)
    history[0] = check_in()
    return Chat(request.param)


@pytest.fixture
def ai_down(monkeypatch):
    """The AI is unavailable, so the app answers from the records by itself."""
    def down(**_kwargs):
        raise TimeoutError("fake outage")

    monkeypatch.setattr(chatbot_ai_service, "generate_ai_reply", down)
    monkeypatch.setattr(chatbot_ai_service, "stream_ai_reply", down)


def sent(call):
    """Everything in one AI request except the fixed system prompt."""
    return json.dumps(outgoing(call), ensure_ascii=False)


# ---------------------------------------------------------------- recognising the question


def test_the_evaluated_questions_stay_right():
    data = json.loads((Path(__file__).parent / "lookup_phrases.json").read_text(encoding="utf-8"))
    cases = [case for cases in data["sets"] for case in cases]
    assert [(text, expected, chatbot_lookups.find(text)) for text, expected in cases if chatbot_lookups.find(text) != expected] == []
    assert [text for text, expected in cases if expected and chatbot_what_if.parse(text)] == []


@pytest.mark.parametrize("message", [
    "What is my latest risk?", "Has my risk improved?", "What is my BMI?", "What should I do today?", "Show me my plan", "Have I completed my goals?", "What did my doctor recommend?",
    "What reminders do I have?", "When is my next appointment?", "Who is my doctor?", "What missing values should I add?",
])
def test_lookups_make_no_request(message, chat, ai, searches):  # noqa: F811
    assert chat.ask(message)["reply"] and ai == [] and searches == []


@pytest.mark.parametrize("message", ["What is my latest risk?", "What should I do today?", "Which action should I start with?", "What reminders do I have?", "When is my next appointment?"])
def test_every_page_gives_the_same_answer(message, signed_in, history, ai, plan, reminders, visits):  # noqa: F811
    pages = ["assessment_result", "action_plan", "reminders", "assessment_form", "dashboard", "unknown"]
    assert len({ask(message, page_context={"page": page})["reply"] for page in pages}) == 1


# ---------------------------------------------------------------- results


def test_latest_risk_names_the_value_group_and_date(chat):
    reply = chat.ask("What is my latest risk?")["reply"]
    assert "13 Dec 2026" in reply and "19%" in reply and "moderate (10% to under 20%)" in reply and "about 19 in 100" in reply and "not a diagnosis" in reply


def test_an_older_check_in_open_on_the_page_is_named_from_the_saved_record(chat, history, ai_down):  # noqa: F811
    history.append(check_in("old", risk_score=0.07, risk_category="low", created_at="2026-11-01T10:00:00"))
    page = {"page": "assessment_result", "assessment_status": "past", "assessment_date": "2026-11-01T10:00:00Z", "risk_score": 88}
    reply = ask("What does my risk score mean?", page_context=page)["reply"]
    assert "19%" in reply and "past check-in you have open, from 1 Nov 2026, gave 7%" in reply and "88" not in reply


def test_risk_change_compares_two_check_ins_from_the_same_score(chat, history):  # noqa: F811
    history[:] = [
        check_in("new", factors=[AGE], risk_score=0.0715, created_at="2026-12-20T10:00:00"),
        check_in("older-card", explanation={"score_card": {"factors": []}}, risk_score=0.5, created_at="2026-12-01T10:00:00"),
        check_in("first", risk_score=0.1199, created_at="2026-11-01T10:00:00"),
    ]
    reply = chat.ask("Has my risk improved?")["reply"]
    assert "down from 12% (1 Nov 2026) to 7% (20 Dec 2026): 5 percentage points lower" in reply and "50%" not in reply
    assert "No longer raising it: Smoking 10 or more cigarettes a day." in reply and "does not show what caused" in reply


def test_two_check_ins_on_one_day_are_told_apart_by_time(chat, history):  # noqa: F811
    history[:] = [check_in("b", risk_score=0.07, created_at="2026-12-20T10:05:00"), check_in("a", risk_score=0.12, created_at="2026-12-20T08:00:00")]
    reply = chat.ask("Compare my last two check-ins")["reply"]
    assert "20 Dec 2026 at 4:00 PM" in reply and "20 Dec 2026 at 6:05 PM" in reply


def test_one_check_in_or_an_older_score_is_not_compared(chat, history):  # noqa: F811
    assert "nothing to compare" in chat.ask("Has my risk improved?")["reply"]
    history[0] = check_in(explanation={"score_card": {"factors": []}})
    assert "older version" in chat.ask("Has my risk improved?")["reply"]


def test_why_lists_the_saved_factors_and_a_follow_up_works(chat, ai_down):  # noqa: F811
    chat.ask("What is my latest risk?")
    reply = chat.ask("why?")["reply"]
    assert reply.index("Your age") < reply.index("Smoking 10 or more") and reply.count("(you can change this)") == 1


@pytest.mark.parametrize("message,expected", [
    ("What is my BMI?", ["28.4", "below 23", "13 Dec 2026"]), ("What was my last blood pressure reading?", ["150/92 mmHg", "below 140/90"]),
    ("What's my cholesterol?", ["6.2 mmol/L"]), ("What is my blood sugar?", ["normal (under 5.6 mmol/L"]),
])
def test_saved_readings_come_with_their_date(message, expected, chat):
    reply = chat.ask(message)["reply"]
    assert all(text in reply for text in expected) and "not a new reading" in reply


# ---------------------------------------------------------------- the plan


def test_the_first_action_is_a_saved_one_with_safety_first(chat, ai_down):
    reply = chat.ask("Which action should I start with?")["reply"]
    assert "**Book a check-up**" in reply and "First step for Book a check-up." in reply
    assert "Example of Book a check-up" in chat.ask("can you give me an example?")["reply"]


def test_the_doctors_own_action_comes_before_the_others(chat, plan):
    plan["items"] = [action("Half plate of vegetables", priority="high"), action("Weigh in weekly", source="doctor", locked=True)]
    reply = chat.ask("Which action should I start with?")["reply"]
    assert "**Weigh in weekly**" in reply and "Your doctor added this one." in reply
    assert "swap" not in chat.ask("How can I make this easier?")["reply"]  # a locked action can't be swapped


def test_an_action_named_in_the_question_is_the_one_answered(chat, ai_down):
    assert "Example of Swap fried food" in chat.ask("Give me examples for the fried food action")["reply"]


def test_today_uses_the_plans_days_reminders_and_visits(chat, reminders, visits):
    now = patient_now()
    noon = now.replace(hour=12, minute=0, second=0, microsecond=0)
    reminders += [
        reminder("Evening walk", noon - timedelta(days=40), repeat_interval="daily"), reminder("Tomorrow only", noon + timedelta(days=1)),
        reminder("Finished", noon, status="completed"), reminder("Someone else", noon, user_id=OTHER),
    ]
    visits.append({"patient_id": USER, "doctor_id": "doc-1", "starts_at": noon.isoformat()})
    reply = chat.ask("What should I do today?")["reply"]
    planned, rest = reply.split("Not tied to a day")
    assert "Half plate of vegetables" in planned and "Walk after dinner" in planned and "Book a check-up" in rest
    assert "Swap fried food" not in reply and "12:00 PM: Evening walk" in reply and "appointment today at 12:00 PM" in reply
    assert not any(text in reply for text in ("Tomorrow only", "Finished", "Someone else"))


def test_reminders_that_share_a_time_are_all_listed_in_order(chat, reminders):
    now = patient_now()
    noon = now.replace(hour=12, minute=0, second=0, microsecond=0)
    reminders += [
        reminder("Late walk", noon + timedelta(hours=8)), reminder("Take BP", noon), reminder("Drink water", noon), reminder("Take BP", noon, repeat_interval="daily"),
        reminder("Breakfast log", noon - timedelta(hours=4)),
    ]
    listed = chat.ask("What should I do today?")["reply"].split("Reminders today:\n")[1].split("\n\n")[0].splitlines()
    # By time; reminders at the same time keep the order they were saved in.
    assert listed == ["- 8:00 AM: Breakfast log", "- 12:00 PM: Take BP", "- 12:00 PM: Drink water", "- 12:00 PM: Take BP", "- 8:00 PM: Late walk"]


def test_no_plan_explains_how_to_make_one(chat, plan, history):  # noqa: F811
    plan.clear()
    for message in ("Which action should I start with?", "Show me my plan", "Have I completed my goals?"):
        reply = chat.ask(message)["reply"]
        assert "don't have an action plan" in reply and "Create plan" in reply, message
    history.clear()
    assert "Take the risk assessment first" in chat.ask("Show me my plan")["reply"]


def test_progress_is_not_invented(chat):
    reply = chat.ask("Have I completed my goals?")["reply"]
    assert "can't see your progress" in reply and "Action Plan page" in reply


def test_the_doctors_words_are_shown_but_never_sent(chat, plan, ai):  # noqa: F811
    plan["items"].append(action("Weigh in weekly", source="doctor", locked=True))
    plan["review"] = {"status": "reviewed_with_changes", "reviewed_by": "Dr Lim", "reviewed_at": "2026-12-14T02:00:00Z", "note_to_patient": "Bring your BP log"}
    storage._care_directives[USER] = {"patient_id": USER, "doctor_id": "doc-1", "doctor_note": "Call the clinic if dizzy", "foods_to_avoid": ["banana"]}
    reply = chat.ask("What did my doctor recommend?")["reply"]
    assert all(text in reply for text in ("Bring your BP log", "Weigh in weekly", "Call the clinic if dizzy", "banana", "Dr Lim reviewed it on 14 Dec 2026"))
    chat.ask("Why does my plan have so many steps?")
    assert "Swap fried food" in sent(ai[-1]) and not any(text in sent(ai[-1]) for text in ("BP log", "Weigh in weekly", "dizzy", "Dr Lim"))


def test_no_doctor_instructions_is_said_plainly(chat):
    assert "no saved notes or instructions" in chat.ask("What did my doctor recommend?")["reply"]


# ---------------------------------------------------------------- reminders and appointments


def test_reminders_list_the_next_times(chat, reminders):
    now = patient_now()
    reminders += [reminder("Check BP", now - timedelta(days=3), repeat_interval="weekly"), reminder("Old one", now - timedelta(days=2)), reminder("Refill", now + timedelta(days=1))]
    reply = chat.ask("What reminders do I have?")["reply"]
    assert "3 active reminders" in reply and reply.index("Tomorrow at") < reply.index("Refill") < reply.index("Check BP, repeats") < reply.index("not marked complete: Old one")


def test_next_appointment(chat, visits):
    assert "no upcoming appointments" in chat.ask("When is my next appointment?")["reply"]
    start = (patient_now() + timedelta(days=1)).replace(hour=9, minute=30)
    visits += [{"patient_id": OTHER, "doctor_id": "doc-1", "starts_at": patient_now().isoformat()}, {"patient_id": USER, "doctor_id": "doc-1", "starts_at": start.isoformat()}]
    assert "with Dr Lim: Tomorrow at 9:30 AM" in chat.ask("When is my next appointment?")["reply"]


def test_a_cancelled_booking_is_not_the_next_appointment(signed_in, history, ai, monkeypatch):  # noqa: F811
    now = patient_now()

    def row(name, days, status):
        start = now + timedelta(days=days)
        return {"id": name, "doctor_id": "d", "patient_id": USER, "start_time": start, "end_time": start + timedelta(minutes=30), "status": status, "reason": None, "patient_notes": None,
                "doctor_notes": None, "cancel_reason": None, "rescheduled_from": None, "created_at": now, "updated_at": now}

    monkeypatch.setattr(appointments, "_appointments", [row("a", 1, "cancelled"), row("b", 40, "scheduled"), row("c", -1, "scheduled")])
    monkeypatch.setattr(appointments, "doctor_display_name", lambda doctor_id: "Dr Lim")
    later = now + timedelta(days=40)
    reply = ask("When is my next appointment?")["reply"]
    assert f"{later.day} {later:%B}" in reply and "more after that" not in reply


# ---------------------------------------------------------------- very high blood pressure and other limits


@pytest.mark.parametrize("systolic,diastolic", [(180, 85), (150, 110)])
@pytest.mark.parametrize("message", ["Can I start exercising?", "How can I walk more?", "What if I walk more?"])
def test_no_exercise_advice_from_180_or_110(systolic, diastolic, message, chat, history, ai):  # noqa: F811
    history[0] = check_in(systolic_bp=systolic, diastolic_bp=diastolic)
    reply = chat.ask(message)["reply"]
    assert f"{systolic}/{diastolic} mmHg" in reply and "13 Dec 2026" in reply and "see a doctor within one week" in reply
    if "What if" not in message:
        assert ai == []


@pytest.mark.parametrize("systolic,diastolic", [(179, 109)])
def test_just_below_the_limit_is_answered_as_usual(systolic, diastolic, chat, history, ai):  # noqa: F811
    history[0] = check_in(systolic_bp=systolic, diastolic_bp=diastolic)
    assert "very high" not in chat.ask("How can I walk more?")["reply"] and len(ai) == 1


def test_exercise_is_left_out_of_plan_answers_when_it_is_off(chat, history):  # noqa: F811
    history[0] = check_in(systolic_bp=185)
    for message in ("What should I do today?", "Show me my plan"):
        reply = chat.ask(message)["reply"]
        assert "Walk after dinner" not in reply and "Half plate of vegetables" in reply and "see a doctor within one week" in reply


@pytest.mark.parametrize("systolic,diastolic", [(210, 85), (150, 120)])
@pytest.mark.parametrize("message", [
    "How can I eat less salt?", "What should I do today?", "Which action should I start with?", "Show me my plan", "What if I quit smoking?", "What if I lose 1 kg?", "What if I sleep more?", "How can I lower my risk?",
])
def test_urgent_readings_get_medical_review_and_no_lifestyle_tips(systolic, diastolic, message, chat, history, ai):  # noqa: F811
    history[0] = check_in(systolic_bp=systolic, diastolic_bp=diastolic)
    reply = chat.ask(message)["reply"]
    assert "medical review without delay" in reply and "999" in reply and ai == []
    assert not re.search(r"first step|vegetables|mQuit|portion", reply)


def test_a_symptom_now_still_comes_first(chat, history):  # noqa: F811
    history[0] = check_in(systolic_bp=215)
    assert chat.ask("I have chest pain now, what should I do today?")["urgent"] is True


def test_the_doctors_exercise_limit_is_respected(chat, ai):  # noqa: F811
    storage._care_directives[USER] = {"patient_id": USER, "doctor_id": "doc-1", "exercise_clearance": "none"}
    assert "Your doctor asked you not to start new exercise" in chat.ask("Can I start exercising?")["reply"] and ai == []


def test_a_yes_to_a_safety_question_keeps_activity_light(chat, plan, ai):  # noqa: F811
    plan["generation_metadata"] = {"preferences": {**ActionPlanPreferences().model_dump(), "screening": {"palpitations": True}}}
    assert "talk to your doctor before you start any new exercise" in chat.ask("Can I start exercising?")["reply"] and ai == []
    chat.ask("How can I lower my risk safely?")
    assert "Suggest light activity only" in sent(ai[-1]) and "palpitations" not in sent(ai[-1])


@pytest.mark.parametrize("question", ["Can I start exercising?", "Is a short walk good for me?", "Which is better for the heart, walking or lifting weights?"])
def test_a_warning_sign_stops_exercise_advice_in_the_chat(question, chat, plan, ai):  # noqa: F811
    plan["generation_metadata"] = {"preferences": {**ActionPlanPreferences().model_dump(), "screening": {"chest_pain": True}}}
    reply = chat.ask(question)["reply"]
    assert "see a doctor before you start any exercise" in reply and "150" not in reply and ai == []


def test_ai_text_that_breaks_a_limit_is_replaced(chat, monkeypatch):
    storage._care_directives[USER] = {"patient_id": USER, "doctor_id": "doc-1", "exercise_clearance": "none", "foods_to_avoid": ["banana"]}
    for bad in ("Try a 20-minute walk every day.", "Eat a banana at breakfast."):
        monkeypatch.setattr(chatbot_ai_service, "generate_ai_reply", lambda bad=bad, **k: {"reply": bad})
        monkeypatch.setattr(chatbot_ai_service, "stream_ai_reply", lambda bad=bad, **k: iter([bad]))
        reply = chat.ask("How can I lower my risk safely?")["reply"]
        assert bad not in reply and "walk" not in reply.lower() and "Your doctor asked you not to start new exercise" in reply


@pytest.mark.parametrize("text,exercise,broken", [
    ("Go for a walk after dinner.", "off", True), ("Do not start new exercise until your doctor agrees.", "off", False), ("Use less salt.", "off", False),
    ("Try running three times a week.", "light", True), ("Try a gentle walk.", "light", False),
])
def test_the_limit_check(text, exercise, broken):
    assert bool(broken_limit(text, Limits(exercise=exercise))) is broken


def test_a_failed_safety_check_does_not_look_clear(chat, monkeypatch, ai):  # noqa: F811
    def down(_user_id):
        raise ConnectionError("database unreachable")

    monkeypatch.setattr(storage, "get_care_directive", down)
    reply = chat.ask("Can I start exercising?")["reply"]
    assert "couldn't check your saved safety limits" in reply and "database" not in reply and ai == []


# ---------------------------------------------------------------- what leaves the app

PRIVATE = ["150", "92", "82", "28.4", "240", "Smoking", "Half plate", "Check BP", "Dr Lim", "19%", "assess-1", USER, "top_factors", "suggested_questions"]
PAGE = {
    "page": "assessment_result", "assessment_status": "current", "assessment_date": "2026-12-13T10:00:00", "risk_score": 57.1, "risk_category": "High", "top_factors": ["Smoking"],
    "reminders": [{"title": "Check BP"}], "action_items": [{"title": "Half plate"}], "assigned_doctor": "Dr Lim", "latest_assessment_id": "assess-1", "explanation": ["Smoking"], "available_inputs": ["Smoking"],
}


@pytest.mark.parametrize("message", ["What is BMI?", "How do I fix a flat tyre?", "How do reminders work?", "How do I book an appointment?", "What does 140 over 90 mean?", "Is coffee bad for the heart?"])
def test_general_questions_send_nothing_about_the_patient(message, signed_in, history, fake_ml, ai, plan, reminders, visits, searches, monkeypatch):  # noqa: F811
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", REAL_RETRIEVE)
    history[0] = check_in()
    reminders.append(reminder("Check BP", patient_now() + timedelta(days=1)))
    ask(message, page_context=PAGE, what_if_levers={"smoking": {"action": "quit"}})
    text = json.dumps(outgoing(ai[0])[0]["content"].split('"trusted_knowledge"')[0]) + json.dumps(outgoing(ai[0])[1:]) + json.dumps(searches)
    assert [item for item in PRIVATE if item in text] == [] and "levers" not in text and "patient" not in text


@pytest.mark.parametrize("message,has,has_not", [
    ("How can I lower my blood pressure?", ["150/92 mmHg", "13 Dec 2026"], ["240", "28.4", "19%", "Half plate"]),
    ("How can I lower my risk safely?", ["Smoking 10 or more"], ["150", "19%", "Half plate", "Your age"]),
    ("Is 19% a bad score?", ["19%", "moderate"], ["150", "Smoking", "Half plate"]),
    ("Can I swap one of my actions?", ["Half plate of vegetables"], ["150", "19%", "Reason for", "First step for"]),
])
def test_each_question_sends_only_what_it_needs(message, has, has_not, chat, ai):  # noqa: F811
    chat.ask(message)
    text = json.dumps(ai[0]["page_context"], ensure_ascii=False)
    assert all(item in text for item in has) and [item for item in has_not if item in text] == []
    assert "suggested_questions" not in sent(ai[0]) and USER not in sent(ai[0])


def test_looked_up_answers_never_reach_the_ai(chat, ai, reminders, searches):  # noqa: F811
    reminders.append(reminder("Private clinic visit", patient_now() + timedelta(days=1)))
    chat.ask("How can I eat less salt?")
    chat.ask("What reminders do I have?")
    chat.ask("What is my BMI?")
    chat.ask("What is LDL?")
    chat.ask("tell me more about that")
    assert all("Private clinic" not in sent(call) and "28.4" not in sent(call) for call in ai) and "Private" not in json.dumps(searches)


def test_more_after_a_reminder_answer_asks_instead_of_sending_it(chat, ai):  # noqa: F811
    chat.ask("What reminders do I have?")
    assert chat.ask("tell me more")["reply"] == chatbot_fallback_service.UNCLEAR_REPLY and ai == []


def test_readings_in_a_what_if_are_not_searched_for(chat, searches):
    chat.ask("What if my BP is 130/85 and I quit smoking?")
    assert searches and "130" not in searches[-1]


# ---------------------------------------------------------------- two questions, accounts and outages


def test_two_lookups_in_one_message_are_both_answered(chat, ai):  # noqa: F811
    reply = chat.ask("What is my latest risk, and when is my next appointment?")["reply"]
    assert "19%" in reply and "no upcoming appointments" in reply and ai == []


def test_a_lookup_and_an_advice_question_are_both_answered(chat, ai):  # noqa: F811
    reply = chat.ask("What is my BMI, and how can I eat less salt?")["reply"]
    assert "28.4" in reply and "quit date" in reply.lower() and "28.4" not in sent(ai[0]) and "eat less salt" in ai[0]["message"]


def test_another_account_sees_only_its_own_records(history, plan, reminders, visits, ai, monkeypatch):  # noqa: F811
    async def other(credentials):
        return auth.Actor(OTHER, "GENERAL_USER")

    monkeypatch.setattr(auth, "optional_actor", other)
    reminders.append(reminder("Check BP", patient_now() + timedelta(days=1)))
    visits.append({"patient_id": USER, "doctor_id": "doc-1", "starts_at": patient_now().isoformat()})
    page = {**PAGE, "user_id": USER}
    replies = {message: ask(message, page_context=page)["reply"] for message in ("What is my latest risk?", "Show me my plan", "What reminders do I have?", "When is my next appointment?", "Who is my doctor?")}
    assert "don't have a risk score yet" in replies["What is my latest risk?"] and "don't have an action plan yet" in replies["Show me my plan"]
    assert "no active reminders" in replies["What reminders do I have?"] and "no upcoming" in replies["When is my next appointment?"] and "don't have a doctor" in replies["Who is my doctor?"]


@pytest.mark.parametrize("role", [None, "DOMAIN_EXPERT", "ADMIN"])
def test_signed_out_and_staff_accounts_get_no_records(role, history, plan, ai, monkeypatch):  # noqa: F811
    async def actor(credentials):
        return auth.Actor(USER, role) if role else None

    monkeypatch.setattr(auth, "optional_actor", actor)
    assert ask("What is my latest risk?", page_context=PAGE)["reply"] == chatbot_lookups.SIGN_IN
    ask("How can I lower my blood pressure?", page_context=PAGE)
    assert "150" not in sent(ai[0]) and "patient" not in ai[0]["page_context"]


@pytest.mark.parametrize("message,broken,words", [
    ("What is my latest risk?", (storage, "patient_assessment_history"), "saved results"),
    ("Show me my plan", (action_plan_service, "get_action_plan_for_assessment"), "saved action plan"),
    ("What reminders do I have?", (storage, "list_reminders"), "saved reminders"),
    ("When is my next appointment?", (appointments, "list_my_appointments"), "saved appointments"),
])
def test_an_outage_is_not_an_empty_record(message, broken, words, chat, monkeypatch):
    def down(*_args):
        raise ConnectionError("database unreachable")

    monkeypatch.setattr(*broken, down)
    reply = chat.ask(message)["reply"]
    assert "can't load your" in reply and words in reply and "don't have" not in reply and "database" not in reply


def test_links_are_not_offered_after_small_talk_or_unrelated_questions(chat):
    assert chat.ask("hello")["show_actions"] is False
    body = chat.ask("How do I fix a flat tyre?")
    assert body["show_actions"] is False and "Which action should I start with?" in body["suggested_questions"]
    assert chat.ask("Which action should I start with?")["show_actions"] is True
