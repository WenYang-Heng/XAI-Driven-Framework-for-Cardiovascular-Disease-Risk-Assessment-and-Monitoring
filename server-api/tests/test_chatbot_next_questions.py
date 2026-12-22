"""The next questions stay on the subject (stage 8, commit 14b): at most three, nothing asked before, nothing that assumes a value,
none when nothing fits, and every count adds up. Fictional patient, fake AI."""

import json

import pytest

from app.services import chatbot_fallback_service, chatbot_service, chatbot_suggestions
from tests.test_chatbot_conversation import says
from tests.test_chatbot_records import AGE, SMOKING, factor, ai_down, chat, check_in, plan, reminders, searches, visits  # noqa: F401 (fixtures)
from tests.test_chatbot_teaching import ARTERIES
from tests.test_chatbot_what_if_endpoint import ai, fake_ml, history, signed_in  # noqa: F401 (fixtures)
from tests.test_chatbot_what_if_sequence import outgoing, show_in_chat

CHOLESTEROL = factor("cholesterol", "Total cholesterol 200 mg/dL or higher", 2)
PAGE = {"page": "assessment_result", "assessment_status": "current", "confidence_level": "high"}
OFF_SUBJECT = ("confidence", "risk score mean", "category", "focus on first", "reminder", "use this app")


def about_cholesterol(questions):
    return all(any(word in question.lower() for word in ("cholesterol", "ldl", "hdl", "arter", "plaque", "atheroscl")) for question in questions)


@pytest.fixture
def counted(monkeypatch):
    """What was recorded about the choice of questions, one per reply."""
    lines = []
    monkeypatch.setattr(chatbot_service, "_log", lambda text: lines.append(dict(part.split("=") for part in text.split()[1:])) if text.startswith("suggestions ") else None)
    return lines


# ---------- on the subject ----------


@pytest.mark.parametrize("theirs", [True, False])
@pytest.mark.parametrize("questions", [
    ["What is cholesterol?"], [ARTERIES], [ARTERIES, "I still don't get it"], [ARTERIES, "Tell me more"], [ARTERIES, "Is mine high?"], ["What is LDL?", "Is mine high?"], ["Is my cholesterol high?"],
    ["Is my LDL high?"], [ARTERIES, "Is mine high?", "What does that mean?"], [ARTERIES, "How can I lower it?"], ["How does plaque form?"],
])
def test_they_stay_on_cholesterol(questions, theirs, chat, history, ai_down):  # noqa: F811
    history[0] = check_in(factors=[AGE, CHOLESTEROL if theirs else SMOKING], total_cholesterol=236)
    for question in questions:
        offered = chat.ask(question, page_context=PAGE)["suggested_questions"]
    assert 1 <= len(offered) <= 3 and about_cholesterol(offered), offered
    assert not any(word in " ".join(offered).lower() for word in OFF_SUBJECT)
    assert not any(chatbot_suggestions.already_asked(question, questions) for question in offered)
    # A try-out is only offered for something that raises their own estimate.
    assert theirs or not any(question.startswith("What if") for question in offered)


def test_after_a_saved_value_they_explain_it(chat, history, ai_down):  # noqa: F811
    history[0] = check_in(factors=[AGE, CHOLESTEROL], total_cholesterol=236)
    chat.ask(ARTERIES)
    assert chat.ask("Is mine high?")["suggested_questions"][0] == "What is the difference between total cholesterol and LDL?"


def test_asking_what_to_do_leads_to_what_to_do(chat, history, ai_down):  # noqa: F811
    history[0] = check_in(factors=[AGE, CHOLESTEROL], total_cholesterol=236)
    assert chat.ask("How can I lower my cholesterol?")["suggested_questions"][:2] == ["What foods help with cholesterol?", "What if my cholesterol was normal?"]


def test_why_after_a_what_if_stays_with_the_scenario(chat, history, ai):  # noqa: F811
    history[0] = check_in(factors=[AGE, SMOKING])
    show_in_chat(chat, {"smoking": {"action": "quit"}, "weight": {"kg": 80}})
    offered = chat.ask("why?", page_context=PAGE)["suggested_questions"]
    assert offered == ["Which change should I start with?", "How do I get there?", "What's the best I could reach?"]
    for question in offered[:2]:
        assert chat.ask(question)["reply"]


@pytest.mark.parametrize("level,offered", [("high", False), ("unknown", False), (None, False), ("low", True), ("medium", True)])
def test_low_confidence_is_only_asked_about_when_it_is_low(level, offered):
    context = {"page": "assessment_result", "assessment_status": "current", **({"confidence_level": level} if level else {})}
    assert any("confidence" in question for question in chatbot_fallback_service.guided_questions_for_context(context)) is offered


# ---------- the AI's own ----------


def test_five_proposals_give_at_most_three(chat, monkeypatch, counted):  # noqa: F811
    says(monkeypatch, "It builds up.\n[[What is LDL? | What is HDL? | What is plaque? | Can plaque be reversed? | How do blood clots form?]]")
    offered = chat.ask("What is cholesterol?")["suggested_questions"]
    assert offered == ["What is LDL?", "What is HDL?", "What is plaque?"]
    assert counted[-1] | {"proposed": "5", "parsed": "5", "accepted": "5", "not_shown": "2", "shown_ai": "3", "shown_fixed": "0", "shown": "3"} == counted[-1]


@pytest.mark.parametrize("line,reason", [
    ("[[Why is my LDL high? | What is HDL?]]", "assumes_a_value"), ("[[How do I lower my high blood sugar? | What is HDL?]]", "assumes_a_value"), ("[[What is HDL? | what is hdl?]]", "repeated"),
    ("[[What is cholesterol? | What is HDL?]]", "asked_before"), ("[[Should I stop my tablets? | What is HDL?]]", "medicine"), ("[[Which cholesterol does the app measure? | What is HDL?]]", "off_subject"),
    ("[[How do I set a reminder? | What is HDL?]]", "off_subject"), ("[[Who won the football? | What is HDL?]]", "not_for_this_chat"), ("[[Is 45 minutes enough? | What is HDL?]]", "unknown_number"),
])
def test_why_a_proposal_was_dropped_is_recorded(line, reason, chat, monkeypatch, counted):  # noqa: F811
    says(monkeypatch, f"It is a kind of fat.\n{line}")
    offered = chat.ask("What is cholesterol?")["suggested_questions"]
    assert offered[0].lower() == "what is hdl?" and len(offered) == len({item.lower() for item in offered}) == 3
    assert counted[-1]["rejected"] == "1" and counted[-1]["reasons"] == f"{reason}:1"


def test_a_broken_line_is_counted_apart(chat, monkeypatch, counted):  # noqa: F811
    says(monkeypatch, "It is a kind of fat.\n[[What is HDL? | How does it | plaque]]")
    chat.ask("What is cholesterol?")
    assert counted[-1]["proposed"] == "3" and counted[-1]["parsed"] == "1" and counted[-1]["shown_ai"] == "1"


def test_without_proposals_the_fixed_ones_are_used(chat, monkeypatch, counted):  # noqa: F811
    says(monkeypatch, "It is a kind of fat.")
    offered = chat.ask("What is cholesterol?")["suggested_questions"]
    assert about_cholesterol(offered) and counted[-1]["proposed"] == "0" and counted[-1]["shown_fixed"] == counted[-1]["shown"] == str(len(offered))


@pytest.mark.parametrize("message", ["What is cholesterol?", "Is my cholesterol high?", "why is my risk high?", "hello", "What reminders do I have?", "How do reminders work?", "What if I quit smoking?", "Who won the football?", "Can the moon do that thing?"])
def test_the_counts_always_add_up(message, chat, monkeypatch, counted):  # noqa: F811
    says(monkeypatch, "Fine.\n[[What is HDL? | What is HDL? | Should I stop my tablets? | cut off | How much salt is too much? | What causes a stroke? | What is LDL?]]")
    offered = chat.ask(message)["suggested_questions"]
    assert len(counted) == 1
    seen = {key: int(value) for key, value in counted[0].items() if value.isdigit()}
    assert seen["shown"] == len(offered) <= 3 and seen["shown"] == seen["shown_ai"] + seen["shown_fixed"]
    assert seen["proposed"] >= seen["parsed"] == seen["accepted"] + seen["rejected"] and seen["accepted"] == seen["shown_ai"] + seen["not_shown"]
    reasons = counted[0]["reasons"]
    assert sum(int(item.split(":")[1]) for item in reasons.split(",") if ":" in item) == seen["rejected"]
    assert not any(word in str(counted[0]).lower() for word in ("salt", "hdl", "tablets"))  # counts only, never the text


# ---------- a refused statement about LDL ----------


@pytest.mark.parametrize("questions", [["What is cholesterol?"], [ARTERIES, "Tell me more"]])
def test_a_refused_ldl_claim_is_answered_on_the_subject(questions, chat, history, monkeypatch, counted):  # noqa: F811
    history[0] = check_in(factors=[AGE, SMOKING], total_cholesterol=236)
    says(monkeypatch, "Cholesterol is a fat. Your LDL is normal.\n[[Is my LDL normal? | What is HDL?]]")
    for question in questions:
        body = chat.ask(question, page_context=PAGE)
    assert body["reply"] == chatbot_fallback_service.LDL_NOT_KNOWN_REPLY and "236" not in body["reply"]
    assert about_cholesterol(body["suggested_questions"]) and counted[-1]["shown_ai"] == "0" and counted[-1]["accepted"] == "0"


def test_a_refused_ldl_claim_about_the_result_still_shows_the_result(chat, history, monkeypatch):  # noqa: F811
    history[0] = check_in(factors=[AGE, SMOKING])
    says(monkeypatch, "Your LDL is high.")
    assert "Smoking" in chat.ask("Why is my risk at this level?")["reply"]


# ---------- what the AI is asked for ----------


def test_a_general_question_asks_for_general_next_questions(chat, history, ai):  # noqa: F811
    history[0] = check_in(factors=[AGE, SMOKING])
    chat.ask("What is cholesterol?")
    general = json.loads(outgoing(ai[-1])[0]["content"])
    assert "same subject" in general["last_line"] and "Name their own factor" not in general["last_line"]
    how = general["page_context"]["how_to_explain"]
    assert "medical name" in how and "what it measures" in how
    chat.ask("Why is my risk at this level?")
    assert "Name their own factor" in json.loads(outgoing(ai[-1])[0]["content"])["last_line"]


# ---------- nothing that takes an unknown value for granted, nothing beside the subject (14b.1) ----------

HOW_IT_STANDS = ["cholesterol", "smoking"]
PRESUMES = [
    "Why is my LDL outside the recommended range?", "How can I bring my LDL back to normal?", "Why is my LDL above target?", "What made my LDL go up?", "How dangerous is my LDL?", "How fast can my LDL come down?", "Will my HDL recover?",
    "Why do I have high LDL?", "What if my LDL was normal?", "What should I do about my triglycerides?", "Is my bad cholesterol harming me?",
    # Known to the app, but not something that raises this patient's estimate.
    "Why is my blood pressure above target?", "How can I bring my blood sugar down again?", "What if my blood sugar was normal?", "Why do I have high blood pressure?", "How do I fix my weight?",
]
NEUTRAL = [
    "What is LDL cholesterol?", "How is LDL measured?", "Do I have an LDL result?", "How can I find out my LDL?", "Is my LDL measured in the check-in?", "What does a high LDL mean?", "Does my result include LDL?",
    "Is my blood pressure normal?", "What does my blood sugar result mean?", "How does my weight affect my heart?", "How can I check my blood pressure at home?", "Should I worry about my blood sugar?",
    "Why is my cholesterol high?", "How can I lower my cholesterol?", "What if my cholesterol was normal?", "What if I quit smoking?",  # these two raise it
]


@pytest.mark.parametrize("question", PRESUMES)
def test_a_question_that_takes_a_value_for_granted_is_dropped(question):
    assert chatbot_suggestions.problem(question, "", [], True, True, factors=HOW_IT_STANDS) == "assumes_a_value"


@pytest.mark.parametrize("question", NEUTRAL)
def test_a_neutral_question_is_kept(question):
    assert chatbot_suggestions.problem(question, "", [], True, True, factors=HOW_IT_STANDS) is None


def test_a_non_smoker_is_not_offered_quitting():
    assert chatbot_suggestions.problem("What if I quit smoking?", "", [], True, True, factors=["cholesterol"]) == "assumes_a_value"


@pytest.mark.parametrize("asked", [[ARTERIES], [ARTERIES, "Tell me more"], [ARTERIES, "I still don't get it"]])
def test_the_reviewed_presumptions_on_both_endpoints(asked, chat, monkeypatch, counted):  # noqa: F811
    says(monkeypatch, "It builds up.\n[[" + " | ".join(PRESUMES[:3]) + "]]")
    for question in asked:
        offered = chat.ask(question)["suggested_questions"]
    assert not set(offered) & set(PRESUMES) and about_cholesterol(offered)
    assert counted[-1]["reasons"] == "assumes_a_value:3" and counted[-1]["shown_fixed"] == "3"


@pytest.mark.parametrize("asked", [[ARTERIES], [ARTERIES, "Tell me more"]])
def test_other_health_subjects_do_not_interrupt(asked, chat, history, monkeypatch, counted):  # noqa: F811
    history[0] = check_in(factors=[AGE, SMOKING])
    says(monkeypatch, "It builds up.\n[[What is blood pressure? | How can I sleep better? | What if I quit smoking?]]")
    for question in asked:
        offered = chat.ask(question)["suggested_questions"]
    assert about_cholesterol(offered) and counted[-1]["reasons"] == "off_subject:3" and counted[-1]["shown_ai"] == "0"


ON, OFF = None, "off_subject"


@pytest.mark.parametrize("subject,question,expected", [
    # The six the real AI wrote in the live check.
    *((ARTERIES, question, ON) for question in ("How can plaque block an artery?", "What is LDL cholesterol?", "What can help protect my arteries?", "What can make plaque break open?", "How does a blood clot form?", "Can arteries recover from plaque?")),
    # Related, in other words.
    (ARTERIES, "Which foods raise it?", ON), (ARTERIES, "How does it cause a stroke?", ON), (ARTERIES, "Does exercise raise good cholesterol?", ON), (ARTERIES, "Does smoking make plaque worse?", ON), (ARTERIES, "Can young people get it too?", ON), (ARTERIES, "What does blood flow have to do with it?", ON),
    ("How does high blood pressure damage my heart?", "How much salt is too much?", ON), ("How does high blood pressure damage my heart?", "Can stress raise blood pressure?", ON), ("How does smoking damage my heart?", "How do I handle cravings?", ON), ("How does extra weight affect my heart?", "How much exercise do I need?", ON),
    ("How does diabetes affect my blood vessels?", "Which foods raise blood sugar?", ON), ("What is cardiovascular disease?", "How does smoking damage my heart?", ON), ("What is cardiovascular disease?", "Why is high blood pressure dangerous?", ON),
    # Something else.
    (ARTERIES, "How can I sleep better for my heart?", OFF), (ARTERIES, "Why is my risk at this level?", OFF), (ARTERIES, "What is a normal blood sugar?", OFF), (ARTERIES, "Which action should I start with?", OFF), (ARTERIES, "What's the best I could reach?", OFF), (ARTERIES, "What if I lose 5 kg?", ON),
    ("How does smoking damage my heart?", "What is LDL?", OFF), ("How does smoking damage my heart?", "What if I lose 5 kg?", OFF), ("How does sleep affect my heart?", "What is a healthy plate?", OFF),
])
def test_what_belongs_to_the_subject(subject, question, expected):
    assert chatbot_suggestions.problem(question, "", [], False, True, on_subject=True, factors=HOW_IT_STANDS, subject=subject) == expected


def test_a_talk_about_the_result_may_go_to_any_factor(chat, history, monkeypatch, counted):  # noqa: F811
    history[0] = check_in(factors=[AGE, SMOKING])
    says(monkeypatch, "Smoking counts most.\n[[How does smoking damage my heart? | What is cholesterol? | What if I quit smoking?]]")
    chat.ask("Why is my risk at this level?")
    assert counted[-1]["shown_ai"] == "3"
