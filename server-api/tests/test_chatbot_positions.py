"""A question that asks for a decision gets one (UAT with a GP, January 2027). Fictional patient, fake AI."""

import json
import re
from pathlib import Path

import pytest

from app.services import chatbot_ai_service, chatbot_lookups, chatbot_positions, chatbot_rag_service, chatbot_service, chatbot_suggestions, chatbot_teaching
from app.services.chatbot_citations import check_citations, support_citations
from app.services.chatbot_numbers import first_unsupported_figure
from app.services.chatbot_records import Limits
from tests.test_chatbot_records import AGE, SMOKING, check_in
from tests.test_chatbot_teaching import chat, context, says  # noqa: F401 (fixtures)
from tests.test_chatbot_what_if_endpoint import ai, fake_ml, history, signed_in  # noqa: F401 (fixtures)
from tests.test_chatbot_what_if_sequence import outgoing

DATA = json.loads(chatbot_positions.PATH.read_text(encoding="utf-8"))
SETTLED = {
    "ldl_or_hdl": ["Which is more important, HDL or LDL?", "HDL or LDL, which one matters more?", "Is LDL more important than HDL?", "Should I worry more about my LDL or my HDL?", "which is worse, good cholesterol being low or bad cholesterol being high"],
    "top_or_bottom_number": ["Which blood pressure number matters more, the top or the bottom?", "Is systolic more important than diastolic?"],
    "eggs": ["Are eggs bad for my cholesterol?", "Is it ok?|Are eggs safe to eat every day?"],
    "coconut_or_olive_oil": ["Is coconut oil healthier than olive oil?", "Is coconut oil good for the heart?"],
    "vaping": ["Is vaping safer for my heart than smoking?", "Is vaping bad for the heart?"],
    "red_wine": ["Is red wine good for the heart?", "Is alcohol bad for your heart?"],
    "waist_or_bmi": ["Which matters more, waist size or BMI?"],
    "smoking_or_pressure": ["Which is worse for the heart, smoking or high blood pressure?", "Is smoking more dangerous than high blood pressure?"],
    "walking_or_weights": ["Which is better for the heart, walking or lifting weights?", "Is cardio better than strength training for the heart?"],
    "short_activity": ["Is a 10 minute walk worth it?", "Does a little exercise help the heart?"],
    "supplements_for_pressure": ["Does garlic lower blood pressure?"],
    "quit_or_cut_down": ["Is it better to quit smoking or cut down?", "Is smoking a few cigarettes a day ok?"],
}
PAIRS = [(name, question.split("|")[-1]) for name, questions in SETTLED.items() for question in questions]


@pytest.mark.parametrize("name,question", PAIRS)
def test_a_settled_question_is_found(name, question):
    assert chatbot_positions.find(question)["id"] == name


OPEN = ["Is butter or margarine better for the heart?", "Is brown rice better than white rice?", "Is stress or poor diet worse for your heart?", "Are eggs or chicken better for protein?", "Is alcohol worse than smoking?"]


@pytest.mark.parametrize("question", OPEN)
def test_an_open_question_is_still_decided_but_has_no_ready_answer(question):
    assert chatbot_positions.wants_a_decision(question) and chatbot_positions.find(question) is None


NO_DECISION = [
    "What is LDL?", "What is the difference between LDL and HDL?", "How does smoking damage my heart?", "Why is high blood pressure dangerous?", "What does my cholesterol result mean?", "Is my LDL high?", "Why?", "Tell me more",
    "What time is my appointment?", "How can I lower my cholesterol?",
    # Never ours to decide.
    "Which is better, amlodipine or losartan?", "Are statins bad for you?", "Is aspirin good for the heart?", "Is surgery better than medicine?", "Which tablet is best for blood pressure?",
]


@pytest.mark.parametrize("question", NO_DECISION)
def test_other_questions_and_medicines_are_left_alone(question):
    assert not chatbot_positions.wants_a_decision(question) and chatbot_positions.find(question) is None


def test_the_gps_question(chat, ai):  # noqa: F811
    body = chat.ask("Which is more important, HDL or LDL?")
    assert body["reply"] == chatbot_positions.reply(chatbot_positions.positions()["ldl_or_hdl"]) and ai == [] and chat.searches == []
    assert {source["name"] for source in body["sources"]} == {"Malaysian Dyslipidaemia CPG 2023", "US NHLBI Blood Cholesterol Causes"}
    assert body["suggested_questions"] and "Which is more important, HDL or LDL?" not in body["suggested_questions"]


@pytest.mark.parametrize("name,question", PAIRS)
def test_a_prepared_answer_is_shown_word_for_word_without_ai(name, question, chat, ai):  # noqa: F811
    assert chat.ask(question)["reply"] == chatbot_positions.reply(chatbot_positions.positions()[name]) and ai == []


def test_the_next_question_goes_on_with_the_ai(chat, ai):  # noqa: F811
    chat.ask("Which is more important, HDL or LDL?")
    chat.ask("Why?")
    assert len(ai) == 1 and "LDL matters more" in json.dumps(outgoing(ai[-1]))


@pytest.mark.parametrize("limits,question,says_light,gone", [
    (Limits(exercise="light", reason="high_estimated_risk"), "Which is better for the heart, walking or lifting weights?", True, None),
    (Limits(exercise="light", reason="high_estimated_risk"), "Are eggs bad for the heart?", False, None),
    (Limits(exercise="off", reason="doctor_instruction"), "Which is more important, HDL or LDL?", False, "Exercise and losing weight"),
])
def test_a_prepared_answer_keeps_to_the_patients_limits(limits, question, says_light, gone, chat, ai, monkeypatch):  # noqa: F811
    async def found(_turn):
        return limits
    monkeypatch.setattr(chatbot_service, "_limits", found)
    reply = chat.ask(question)["reply"]
    assert (chatbot_lookups.safety_text(limits) in reply) == says_light and ai == [] and (gone is None or gone not in reply)


@pytest.mark.parametrize("question", [question for question in OPEN if "protein" not in question])
def test_an_open_question_is_searched_and_told_to_choose(question, chat, ai):  # noqa: F811
    chat.ask(question)
    known = context(ai[-1])
    assert "decide" in known["how_to_explain"] and "settled_answer" not in known and "patient" not in known and chat.searches[-1][1]["guidelines"] is True


@pytest.mark.parametrize("question", ["Should I worry more about my cholesterol or my blood pressure?", "What is the one thing I should change first?", "Which matters more for me, my smoking or my cholesterol?", "Which matters more for me, my smoking or my blood pressure?"])
def test_a_personal_choice_gets_their_factors_in_order(question, chat, ai):  # noqa: F811
    chat.ask(question)
    known = context(ai[-1])
    assert "raising_it_biggest_first" in known["patient"] and "biggest first" in known["how_to_explain"]


def test_one_thing_to_change_is_named_when_the_ai_fails(chat, says, history):  # noqa: F811
    history[0] = check_in(factors=[AGE, SMOKING])
    says("Your risk would be 3% then.")
    reply = chat.ask("What is the one thing I should change first?")["reply"]
    assert reply.startswith("**Start with ") and "3%" not in reply


def test_the_year_of_a_cited_guideline_is_not_a_made_up_figure(chat, says, monkeypatch):  # noqa: F811
    hit = {"kind": "guideline", "source_id": "cvd_prevention_2017", "source_name": "Malaysian CVD Prevention CPG 2017", "region": "Malaysia", "section": "Smoking", "content": "Smoking is a cause of CVD."}
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", lambda *a, **k: [hit])
    says("Quit smoking first: smoking is the biggest factor (Malaysian CVD Prevention CPG 2017).")
    assert chat.ask("What is the one thing I should change first?")["reply"].startswith("Quit smoking first")


def test_which_is_better_after_naming_them(chat, ai):  # noqa: F811
    chat.ask("What is the difference between LDL and HDL?")
    assert chat.ask("So is LDL worse than HDL?")["reply"].startswith("**LDL matters more.**")


def test_the_settled_answer_is_shown_when_the_ai_fails(chat, monkeypatch):  # noqa: F811
    def down(**_kwargs):
        raise RuntimeError("down")
    monkeypatch.setattr(chatbot_ai_service, "generate_ai_reply", down)
    monkeypatch.setattr(chatbot_ai_service, "stream_ai_reply", down)
    body = chat.ask("Which is more important, HDL or LDL?")
    assert body["reply"].startswith("**LDL matters more.**") and {source["name"] for source in body["sources"]} == {"Malaysian Dyslipidaemia CPG 2023", "US NHLBI Blood Cholesterol Causes"}


@pytest.mark.parametrize("item", DATA["positions"], ids=lambda item: item["id"])
def test_no_prepared_answer_suggests_exercise_to_someone_told_not_to(item):
    text = chatbot_service._within_limits(chatbot_positions.reply(item), Limits(exercise="off", reason="doctor_instruction"))
    assert text and not re.search(r"\b(?:exercis\w*|walk\w*|activity|active)\b", text, re.IGNORECASE)


def test_why_the_app_asks_for_hdl_needs_no_ai(chat, ai, monkeypatch):  # noqa: F811
    monkeypatch.setenv("PATIENT_RISK_MODEL", "tehran_network")
    assert "built with total cholesterol and HDL" in chat.ask("Why does the app ask for HDL and not LDL?")["reply"] and ai == []


@pytest.mark.parametrize("item", DATA["positions"], ids=lambda item: item["id"])
def test_every_position_passes_the_checks_an_ai_reply_has_to_pass(item):
    text, hits = chatbot_positions.reply(item), chatbot_positions.excerpts(item)
    assert not chatbot_teaching.invents_ldl(text) and first_unsupported_figure(text, "") is None
    kept, count = support_citations(text, hits)
    assert count["removed"] == count["trimmed"] == 0 and check_citations(kept, hits)[0] == text
    assert len(text.split()) <= 90


@pytest.mark.parametrize("item", DATA["positions"], ids=lambda item: item["id"])
def test_every_health_statement_names_its_source(item):
    """Owner's rule (2027-01-01): what is not in a source is not said. A sentence without one only draws the conclusion ("So ...")."""
    if item["id"] == "why_hdl_not_ldl":
        assert item["evidence"]  # about the app's own model; the quotes are kept for checking
        return
    for sentence in re.split(r"(?<=[.!?])\s+", f"{item['why']} {item['exception']} {item['so']}".strip()):
        assert re.search(r"\((?:Malaysian|US|WHO) [^)]+\)", sentence) or sentence.startswith("So "), sentence


def test_the_ai_is_told_to_add_nothing_of_its_own():
    position = chatbot_positions.find("Does garlic lower blood pressure?")
    assert "no health claim, food or tip of your own" in chatbot_positions.guidance("Does garlic lower blood pressure?", position)
    assert "one_exception" not in chatbot_positions.for_ai(position) and "  " not in chatbot_positions.reply(position)


def test_the_quotes_are_word_for_word():
    index = chatbot_rag_service.INDEX_DIR / "guideline_chunks.json"
    education = " ".join(item["text"] for item in json.loads((Path(chatbot_positions.PATH).parent / "patient_education.json").read_text(encoding="utf-8"))["passages"])
    if not index.exists():
        pytest.skip("the guideline index is built locally and not in Git")
    corpus = index.read_text(encoding="utf-8")
    chunks = json.loads(corpus)
    chunks = chunks if isinstance(chunks, list) else chunks["chunks"]
    for item in DATA["positions"]:
        for quote in item["evidence"]:
            assert quote["text"] in education or any(quote["text"] in chunk["text"] and chunk["source_id"] == quote["source_id"] and chunk["page"] == quote["page"] for chunk in chunks)
    assert DATA["clinician_review"] == "not reviewed"  # change it when a clinician has read them


@pytest.mark.parametrize("line", ["What is fat? | What is trans fat?", "[[What is fat? | What is trans fat?]]", "What is fat? | What is trans fat? [[What is fat? | What is trans fat?]]"])
def test_next_questions_without_brackets_are_not_part_of_the_reply(line, chat, says):  # noqa: F811
    assert chatbot_suggestions.split(f"Butter is worse.\n\n{line}") == ("Butter is worse.", ["What is fat?", "What is trans fat?"])
    says(f"Smoke harms the lining.\n\n{line}")
    assert chat.ask("How does smoking damage my heart?")["reply"] == "Smoke harms the lining."


def test_an_ordinary_question_at_the_end_stays():
    assert chatbot_suggestions.split("Eat less salt.\n\nDoes that help?") == ("Eat less salt.\n\nDoes that help?", [])


def test_a_source_with_and_in_its_name_is_kept_whole():
    hits = [{"kind": "patient_education", "source_id": "niddk_diabetes_heart", "section": "", "content": "High blood sugar can damage vessels."}]
    text, sources = check_citations("Sugar harms vessels (US NIDDK Diabetes and Heart Disease; Malaysian T2DM CPG 2020).", hits)
    assert text == "Sugar harms vessels (US NIDDK Diabetes and Heart Disease)." and [source["name"] for source in sources] == ["US NIDDK Diabetes and Heart Disease"]


@pytest.mark.parametrize("question,told", [("Is frozen fruit as good as fresh fruit?", False), ("Is swimming better than cycling for the heart?", True)])
def test_the_exercise_limit_is_only_mentioned_when_it_matters(question, told, chat, ai, monkeypatch):  # noqa: F811
    monkeypatch.setattr(chatbot_service, "_limits", light_only)
    chat.ask(question)
    assert ("exercise" in json.dumps(context(ai[-1]).get("limits", []))) == told


async def light_only(_turn):
    return Limits(exercise="light")
