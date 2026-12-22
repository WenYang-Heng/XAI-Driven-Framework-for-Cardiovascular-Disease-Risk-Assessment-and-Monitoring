"""A citation is kept only where the source says what the sentence says, and explanations have sources that explain (stage 8,
commit 15). The wrong citations are the ones the real AI wrote in the live check of 2026-12-23. Fake AI, no requests."""

import json
import re

import pytest

from app.services import chatbot_education, chatbot_rag_service, chatbot_suggestions
from app.services.chatbot_citations import check_citations, support_citations
from app.services.chatbot_what_if_meaning import mentions_medicine
from app.services.guideline_sources import GUIDELINE_SOURCES
from tests.test_chatbot_conversation import says
from tests.test_chatbot_records import AGE, SMOKING, ai_down, chat, check_in, plan, reminders, searches, visits  # noqa: F401 (fixtures)
from tests.test_chatbot_what_if_endpoint import ai, fake_ml, history, signed_in  # noqa: F401 (fixtures)
from tests.test_chatbot_what_if_sequence import outgoing

CPG, NICE, PREVENTION = "Malaysian Dyslipidaemia CPG 2023", "UK NICE Hypertension Guideline NG136", "Malaysian CVD Prevention CPG 2017"
SMOKING_TEXT = {"kind": "guideline", "source_id": "dyslipidaemia_2023", "section": "Smoking", "content": "Smoking is a strong risk factor for CVD. It accelerates coronary plaque development and may lead to plaque rupture."}
DIET_TEXT = {"kind": "guideline", "source_id": "dyslipidaemia_2023", "section": "Diet", "content": "LDL-C has a role in atherosclerosis. Eat less saturated fat."}
NICE_TEXT = {"kind": "guideline", "source_id": "nice_ng136", "section": "", "content": "High blood pressure raises the risk of stroke. Reduce salt to less than 6 g a day."}
HARM = {"kind": "patient_education", "source_id": "nhlbi_smoking", "section": "How smoking affects the heart", "url": "https://www.nhlbi.nih.gov/health/heart/smoking", "content": "The chemicals cause damage to your blood vessels that makes plaque buildup more likely, from smoking."}


@pytest.mark.parametrize("sentence,cited,hits,result,how", [
    # Says it: kept, also when the bracket follows the full stop.
    ("Smoking speeds up plaque.", CPG, [SMOKING_TEXT], CPG, "kept"),
    # The live check: right name, but the lining is in none of its excerpts.
    ("Smoking damages the lining of your arteries and builds up plaque.", CPG, [SMOKING_TEXT], None, "removed"),
    ("Smoking damages the lining of your arteries and builds up plaque.", CPG, [SMOKING_TEXT, HARM], None, "removed"),  # another one that says it is not put in
    ("Plaque can crack and a blood clot may form.", CPG, [DIET_TEXT], None, "removed"),
    # One of two says nothing of it.
    ("Smoking speeds up plaque.", f"{CPG}; {NICE}", [SMOKING_TEXT, NICE_TEXT], CPG, "trimmed"),
    # Numbers have to be there too.
    ("Keep salt under 6 g a day.", NICE, [NICE_TEXT], NICE, "kept"), ("Keep salt under 5 g a day.", NICE, [NICE_TEXT], None, "removed"),
])
@pytest.mark.parametrize("inside", [True, False])
def test_a_citation_has_to_be_borne_out(sentence, cited, hits, result, how, inside):
    reply = f"First this. {sentence[:-1]} ({cited})." if inside else f"First this. {sentence} ({cited})"
    text, count = support_citations(reply, hits)
    assert count == {how: 1} and sentence[:-1] in text
    assert (f"({result})" in text) if result else "(" not in text


CLOT = {"kind": "patient_education", "source_id": "nhlbi_atherosclerosis", "section": "What is atherosclerosis?", "content": "As plaque builds up, your arteries narrow. If a plaque bursts, blood clots may form and block the artery."}
OUTCOMES = {**NICE_TEXT, "content": "Cardiovascular disease such as heart attack and stroke. Blood clots. Damage to arteries in the brain."}


@pytest.mark.parametrize("reply", [
    # The second live check: these were right, and commit 15 put a worse source in their place.
    "If plaque breaks open, a blood clot can form and block an artery. If that blocks blood flow to the heart or brain, it can cause a heart attack or stroke. (US NHLBI Atherosclerosis)",
    "Plaque can also become unstable and break open. A clot may then form at that spot, cutting off blood to part of the heart or brain and causing a heart attack or stroke. (US NHLBI Atherosclerosis)",
    "If a plaque breaks open, a blood clot may form and block an artery. That can lead to a heart attack or stroke (US NHLBI Atherosclerosis).",
])
def test_a_right_citation_is_not_exchanged(reply):
    assert support_citations(reply, [OUTCOMES, CLOT, SMOKING_TEXT]) == (reply, {"kept": 1})


def test_two_half_matches_are_not_support():
    text, count = support_citations(f"LDL makes arteries narrow and stiff, and a clot can cause a stroke ({CPG}).", [DIET_TEXT, NICE_TEXT])
    assert count == {"removed": 1} and "(" not in text


def test_what_cannot_be_checked_is_left_alone():
    for reply in (f"This is general advice ({CPG}).", "Your BMI (body mass index) matters. Quit (slowly) if you smoke."):
        assert support_citations(reply, [SMOKING_TEXT]) == (reply, {})


def test_the_chip_names_the_section_that_says_it_and_links_public_pages():
    _, sources = check_citations(f"Smoking speeds up plaque ({CPG}).", [DIET_TEXT, SMOKING_TEXT])
    assert sources == [{"name": CPG, "section": "Smoking", "region": "Malaysia"}]
    _, sources = check_citations("Smoke causes damage (US NHLBI Smoking and Your Heart).", [HARM])
    assert sources[0]["url"].startswith("https://www.nhlbi.nih.gov/")


def test_a_public_source_that_was_not_given_is_taken_out():
    assert "NHLBI" not in check_citations("Smoke causes damage (US NHLBI Smoking and Your Heart).", [SMOKING_TEXT])[0]


# ---------- the excerpts ----------

DATA = json.loads(chatbot_education.PATH.read_text(encoding="utf-8"))


def test_the_excerpts_only_explain():
    names = {source["id"] for source in DATA["sources"]}
    for item in DATA["passages"]:
        assert item["source_id"] in names and not re.search(r"\d", item["text"]) and not mentions_medicine(item["text"]), item["id"]
        assert set(item["subjects"]) <= {*chatbot_suggestions._SUBJECTS, "heart attack"}
    assert all(source["url"].startswith("https://www.n") and source["updated"] for source in DATA["sources"])
    assert DATA["clinician_review"] == "not reviewed"  # change it when a clinician has read them


def test_action_plans_and_the_guideline_index_do_not_know_them():
    assert not {source.id for source in GUIDELINE_SOURCES} & {source["id"] for source in DATA["sources"]}
    assert not any("chemicals you inhale" in text for text in chatbot_rag_service.corpus_texts())


@pytest.mark.parametrize("question,words", [
    ("What does high cholesterol do to my arteries?", ["damage to the arteries", "arteries narrow"]), ("How does smoking damage my heart?", ["chemicals you inhale", "blood clots may form"]),
    ("How does diabetes affect my blood vessels?", ["inner layers", "High blood glucose"]), ("Why is high blood pressure dangerous?", ["damage artery walls", "strain your heart"]),
    ("What causes a heart attack?", ["break open inside your artery"]), ("What is the difference between LDL and HDL?", ["two kinds of cholesterol"]), ("How does extra weight affect my heart?", ["Excess belly fat"]),
])
def test_an_explanation_gets_the_excerpts_that_explain_it(question, words, chat, ai):  # noqa: F811
    chat.ask(question)
    knowledge = json.loads(outgoing(ai[-1])[0]["content"])["trusted_knowledge"]
    given = [item for item in knowledge if item["kind"] == "patient_education"]
    assert 1 <= len(given) <= 3 and all(item["cite_as"].startswith("US N") and item["region"] for item in given)
    assert all(word in " ".join(item["content"] for item in given) for word in words)


def test_a_follow_up_keeps_them(chat, ai):  # noqa: F811
    chat.ask("How does smoking damage my heart?")
    chat.ask("Why does that happen?")
    assert "chemicals you inhale" in outgoing(ai[-1])[0]["content"]


@pytest.mark.parametrize("question", ["How can I lower my cholesterol?", "Why is my risk at this level?", "What foods help with cholesterol?", "What does my cholesterol result mean?"])
def test_advice_and_personal_questions_stay_with_the_guidelines(question, chat, history, ai):  # noqa: F811
    history[0] = check_in(factors=[AGE, SMOKING])
    chat.ask(question)
    assert "patient_education" not in {item["kind"] for item in json.loads(outgoing(ai[-1])[0]["content"])["trusted_knowledge"]}


def test_the_reply_and_its_chips_agree(chat, monkeypatch):  # noqa: F811
    says(monkeypatch, "Smoke irritates the artery lining, so plaque builds up (US NHLBI Smoking and Your Heart). It also lowers fibre in food (US NHLBI Smoking and Your Heart).")
    body = chat.ask("How does smoking damage my heart?")
    assert body["reply"].startswith("Smoke irritates the artery lining, so plaque builds up (US NHLBI Smoking and Your Heart). It also lowers fibre in food.")
    assert body["sources"][0]["section"] == "How smoking affects the heart"
    assert [source["name"] for source in body["sources"]] == ["US NHLBI Smoking and Your Heart"] and body["sources"][0]["url"]
