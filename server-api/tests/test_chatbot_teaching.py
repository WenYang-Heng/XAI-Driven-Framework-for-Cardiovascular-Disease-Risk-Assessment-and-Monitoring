"""Teaching (stage 8, commit 14a): a general question gets no personal values, a personal one gets the right value, total
cholesterol never passes for LDL, and "simpler" or "tell me more" stays on the subject. Fictional patient, fake AI."""

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import chatbot_ai_service, chatbot_rag_service, chatbot_service, chatbot_teaching
from app.services.chatbot_router import asks_to_simplify
from tests.test_chatbot_what_if_endpoint import ai, events, fake_ml, history, history_item, signed_in  # noqa: F401 (fixtures)
from tests.test_chatbot_what_if_sequence import Chat, client, outgoing, show_in_chat

ARTERIES = "What does high cholesterol do to my arteries?"


@pytest.fixture(params=["message", "stream"])
def chat(request, signed_in, history, fake_ml, ai, monkeypatch):  # noqa: F811
    history[0] = history_item(systolic_bp=150, diastolic_bp=92, total_cholesterol=236)
    chat = Chat(request.param)
    chat.searches = []
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", lambda *a, **k: chat.searches.append((a[0], k)) or [])
    return chat


def context(call):
    return json.loads(outgoing(call)[0]["content"])["page_context"]


GENERAL = [
    "What is cholesterol?", ARTERIES, "How does high cholesterol affect my arteries?", "What is the difference between LDL and HDL?", "What is LDL?",
    "Why does cholesterol cause heart disease?", "How does smoking damage my heart?", "How does extra weight affect my heart?", "How does blood sugar affect my heart?",
    "Why is high blood pressure dangerous?", "What happens in my body when my blood pressure is high?", "Can you explain what a stroke is?", "How does plaque form?", "Can plaque be reversed?",
]
PERSONAL = {"How does my cholesterol affect my heart?": "6.1 mmol/L", "What does my cholesterol result mean?": "6.1 mmol/L", "Should I worry about my blood pressure?": "150/92", "How can I lower my cholesterol?": "6.1 mmol/L"}


@pytest.mark.parametrize("question", GENERAL)
@pytest.mark.parametrize("before", [None, "Why is my risk at this level?"])
def test_a_general_question_gets_nothing_personal(question, before, chat, ai):  # noqa: F811
    if before:
        chat.ask(before)
    chat.ask(question)
    known = context(ai[-1])
    assert "patient" not in known and "general question" in known["how_to_explain"]
    assert chat.searches[-1][1]["guidelines"] is True


@pytest.mark.parametrize("question,value", PERSONAL.items())
def test_a_personal_question_gets_that_value(question, value, chat, ai):  # noqa: F811
    chat.ask(question)
    known = context(ai[-1])
    assert value in json.dumps(known["patient"]) and "general question" not in known.get("how_to_explain", "")
    assert ("their LDL and HDL are not known" in json.dumps(known)) == ("cholesterol" in question)


def test_how_a_value_affects_their_risk_uses_the_saved_result(chat, ai):  # noqa: F811
    chat.ask("How does my cholesterol affect my risk?")
    assert "raising_it_biggest_first" in context(ai[-1])["patient"]


@pytest.mark.parametrize("saved,expected", [
    ({"total_cholesterol": 236}, "above normal (5.2 to 6.1 mmol/L)"), ({"total_cholesterol": 240}, "well above normal (6.2 mmol/L or more)"), ({"total_cholesterol": 199}, "in the normal range"),
    ({"total_cholesterol": None, "cholesterol_input_type": "category", "cholesterol_category": "normal"}, "normal (under 5.2 mmol/L)"),
])
def test_is_my_cholesterol_high_is_answered_by_the_app(saved, expected, chat, history, ai):  # noqa: F811
    history[0] = history_item(**saved)
    reply = chat.ask("Is my cholesterol high?")["reply"]
    assert expected in reply and "does not show whether your LDL" in reply and ai == []


@pytest.mark.parametrize("question", ["Is my LDL high?", "What is my LDL level?", "what's my HDL", "Do I have high LDL?"])
def test_ldl_is_never_made_from_total_cholesterol(question, chat, ai):  # noqa: F811
    reply = chat.ask(question)["reply"]
    assert "I don't have that number" in reply and "6.1 mmol/L" in reply and "not the same thing" in reply and ai == []


CLAIMS = [
    "Your LDL is normal.", "Your LDL is high and can damage arteries.", "Your HDL is not high.", "Your HDL isn't low, so that helps.", "Your triglycerides were fine.", "That means your bad cholesterol level was fine.",
    "Good news: your LDL cholesterol looks healthy.", "Your **LDL** is probably high.", "Your LDL (\"bad\") cholesterol is within the normal range.", "Your LDL’s high.", "Your LDL of 130 needs attention.", "Your LDL: normal.",
    "Your LDL and HDL are both normal.", "Your total cholesterol and LDL are normal.", "Your cholesterol, including LDL, is normal.", "You have high LDL.", "You have too much bad cholesterol.", "You need to work on your high LDL.",
    "Even if your total is normal, your LDL is high.", "When plaque builds up, it narrows arteries, and your LDL is high.", "The LDL in your blood is high.", "LDL is high in your case.", "Your LDL-C is raised.", "Your LDL is raising your risk.",
    "LDL is the kind that builds up. Yours is normal.", "You can't feel it, but your LDL is high.",
    "You already have a healthy LDL level.", "Your results show high LDL.", "Your LDL and total cholesterol are normal.", "With your LDL being high, plaque can form.", "There is no problem with your LDL.",
    "Your LDL is not known, but it is probably normal.", "Your LDL matters too. It is high.", "Your LDL cholesterol is not a concern.", "Your check-in shows a normal LDL.", "So your LDL must be high.", "Your cholesterol is normal, so your LDL is too.", "Your LDL probably isn't high.",
    "Your LDL is outside the recommended range.", "Your LDL is not where it should be.", "Your HDL seems lacking.", "Your LDL has gone up.", "Your LDL exceeds the target.", "Your triglycerides are concerning.", "Your LDL is well within what doctors want.", "Your LDL matters. I think it is high.",
    "Your LDL matters too. It is outside the recommended range.", "Your results show LDL outside the target range.", "Yours is worrying for LDL, and your LDL is alarming.",
]
FINE = [
    "The app cannot tell whether your LDL is high.", "If your LDL is high, plaque can build up.", "When your LDL is high, it can enter the artery wall.", "Your LDL may be high even when the total is normal.", "Your LDL is not known.", "Your LDL isn't measured in the check-in.",
    "A normal total does not mean your LDL is normal.", "Ask the clinic what your LDL is and what it means.", "Eating less fried food can lower your LDL.", "A blood test can show your LDL and HDL.", "LDL is often called bad cholesterol.", "High LDL can damage your arteries.",
    "Too much LDL in your blood can build up in the walls.", "Your total cholesterol was 6.1 mmol/L.", "Your total cholesterol is above normal. It does not show your LDL.", "LDL is bad for your arteries.", "Inside your arteries, LDL is more likely to stick when there is a lot of it.",
    "If you have high LDL, a doctor can help.", "HDL carries cholesterol away. LDL is the opposite.", "It counts everything together, so it does not show whether your LDL is high.", "Your total cholesterol counts LDL and HDL together. Yours is normal.",
    "Lowering your LDL is good for your heart.", "Your LDL is measured with a blood test.", "Your LDL has not been measured.", "Your LDL is worth asking about at your next blood test.", "Your LDL is not included in the check-in.", "Your LDL is only one part of your total cholesterol.", "Your HDL is your good cholesterol.", "Your LDL's job is to carry cholesterol.",
    "If your LDL is outside the recommended range, a doctor can help.", "Your doctor may want to know your LDL. That is a good question for your next visit.", "To find out whether your LDL is high or low, you need a blood test.", "Ask the clinic about your LDL. It is good to know.", "If your doctor says your LDL is high, ask what to do.", "Your liver makes HDL, which is good for clearing cholesterol.",
]


@pytest.mark.parametrize("text", CLAIMS)
def test_a_claim_about_their_ldl_is_found(text):
    assert chatbot_teaching.invents_ldl(text)


@pytest.mark.parametrize("text", FINE)
def test_general_conditional_and_uncertain_statements_are_kept(text):
    assert not chatbot_teaching.invents_ldl(text)


BEGINNING = "Cholesterol travels in the blood. "


@pytest.fixture
def says(monkeypatch):
    """The fake AI writes this, in pieces of a few letters as the real one does."""
    def _says(text, size=4):
        monkeypatch.setattr(chatbot_ai_service, "stream_ai_reply", lambda **_kwargs: iter([text[i : i + size] for i in range(0, len(text), size)]))
        monkeypatch.setattr(chatbot_ai_service, "generate_ai_reply", lambda **_kwargs: {"reply": text})
    return _says


def on_screen(question):
    """Every state of the reply a patient sees while it streams, then the final one."""
    found = events(client.post("/api/chatbot/stream", json={"message": question}).text)
    shown, states = "", []
    for name, data in found:
        shown = shown + data["text"] if name == "delta" else data["reply"]
        states.append(shown)
    return states


@pytest.mark.parametrize("size", [1, 4, 500])
@pytest.mark.parametrize("claim", CLAIMS)
def test_a_claim_is_never_on_screen(claim, size, chat, says):
    says(f"{BEGINNING}{claim} Eat well.", size)
    if chat.path == "message":
        reply = chat.ask("What is cholesterol?")["reply"]
        assert reply and claim not in reply and not chatbot_teaching.invents_ldl(reply)
        return
    states = on_screen("What is cholesterol?")
    assert not any(chatbot_teaching.invents_ldl(state) for state in states)
    # Not even its beginning, once it names LDL.
    last_words = claim.split(". ")[-1]
    assert not any(last_words.rstrip(".") in state for state in states) and states[-1] and BEGINNING.strip() not in states[-1]


def pieces(text, cuts, limits=None):
    """What `_safe_pieces` gives out for this reply cut at these places, and whether it was refused."""
    edges = [0, *cuts, len(text)]
    turn = SimpleNamespace(record_text=None, limits=limits)
    given = []
    try:
        for piece in chatbot_service._safe_pieces(turn, [text[a:b] for a, b in zip(edges, edges[1:])], ""):
            given.append(piece)
    except (chatbot_service.UnsupportedClaim, chatbot_service.BreaksALimit):
        return given, True
    return given, False


@pytest.mark.parametrize("claim", CLAIMS)
def test_where_the_reply_is_cut_makes_no_difference(claim):
    """Cut at every place there is, and into single letters: refused each time, with nothing of the claim given out."""
    text = f"{BEGINNING}{claim} Eat well."
    last = claim.split(". ")[-1].rstrip(".")
    for cuts in [[], range(1, len(text)), *([cut] for cut in range(1, len(text)))]:
        given, refused = pieces(text, cuts)
        shown = "".join(given)
        assert refused and last not in shown and not chatbot_teaching.invents_ldl(shown), (cuts, shown)


@pytest.mark.parametrize("text", FINE)
def test_a_fine_reply_is_given_out_whole_wherever_it_is_cut(text):
    text = f"{BEGINNING}{text}"
    for cuts in [[], range(1, len(text)), *([cut] for cut in range(1, len(text)))]:
        given, refused = pieces(text, cuts)
        assert "".join(given) == text and not refused


@pytest.mark.parametrize("parts", [
    ["Your LDL matters too. It is high."], ["Your LDL matters too.", " It is high"], ["Your LDL matters too. ", "It is high."], ["Your LDL matters too", ". It", " is high."],
    ["Your LDL is outside the recommended range."], ["Your LDL is outside", " the recommended range."],
])
def test_the_reviewed_cases_on_both_endpoints(parts, chat, monkeypatch):
    monkeypatch.setattr(chatbot_ai_service, "stream_ai_reply", lambda **_kwargs: iter(parts))
    monkeypatch.setattr(chatbot_ai_service, "generate_ai_reply", lambda **_kwargs: {"reply": "".join(parts)})
    states = on_screen("What is cholesterol?") if chat.path == "stream" else [chat.ask("What is cholesterol?")["reply"]]
    assert states[-1] and not any("is high" in state or "is outside" in state for state in states)


def test_advice_against_a_limit_is_not_given_out_either():
    text = f"{BEGINNING}Go for a run every day. Eat well."
    for cuts in [[], range(1, len(text)), *([cut] for cut in range(1, len(text)))]:
        given, refused = pieces(text, cuts, SimpleNamespace(exercise="light", foods_to_avoid=[], blocked_food=None))
        assert refused and "run" not in "".join(given)


@pytest.mark.parametrize("text", FINE)
def test_what_is_fine_reaches_the_patient_whole(text, chat, says):
    says(f"{BEGINNING}{text}")
    assert chat.ask("What is cholesterol?")["reply"].startswith(f"{BEGINNING}{text}")
    if chat.path == "stream":
        assert len(on_screen("What is cholesterol?")) > 2  # still arrives in pieces


def test_a_claim_at_the_very_end_without_a_full_stop(chat, says):
    says(f"{BEGINNING}Your LDL is normal")
    assert not any("Your LDL is" in state for state in on_screen("What is cholesterol?"))


# ---------- the conversation goes on ----------

SIMPLER = ["Can you explain that more simply?", "I still don't get it", "I don't understand", "Explain it in simple words please", "Sorry, could you say that again in easier words for me?", "explain like I'm 12", "that's confusing"]


@pytest.mark.parametrize("question", SIMPLER)
def test_simpler_explains_the_same_thing_again(question, chat, ai):  # noqa: F811
    chat.ask("Why is my risk at this level?")
    chat.ask(ARTERIES)
    chat.ask(question)
    known = context(ai[-1])
    assert "different way" in known["how_to_explain"] and "patient" not in known
    # Searched with the subject, not with "simpler words".
    assert chat.searches[-1][0] == ARTERIES and chat.searches[-1][1]["previous_user_message"] is None
    assert any(item["content"] == ARTERIES for item in outgoing(ai[-1]))


def test_the_subject_survives_several_follow_ups(chat, ai):  # noqa: F811
    for question in (ARTERIES, "Can you explain that more simply?", "Tell me more"):
        chat.ask(question)
    known = context(ai[-1])
    assert "next part" in known["how_to_explain"] and "patient" not in known and chat.searches[-1][1]["previous_user_message"] == ARTERIES


def test_is_mine_high_takes_the_measurement_from_the_conversation(chat, ai):  # noqa: F811
    chat.ask(ARTERIES)
    calls = len(ai)
    assert "6.1 mmol/L" in chat.ask("Is mine high?")["reply"] and len(ai) == calls
    # What it means is personal; the next general question is general again, with the value out of the history too.
    chat.ask("What does that mean?")
    assert "6.1 mmol/L" in json.dumps(context(ai[-1])["patient"])
    chat.ask("How does plaque form?")
    assert "6.1 mmol/L" not in json.dumps(outgoing(ai[-1]))


def test_is_mine_high_after_ldl_is_about_ldl(chat):
    chat.ask("What is LDL?")
    assert "I don't have that number" in chat.ask("Is mine high?")["reply"]


@pytest.mark.parametrize("question", ["What about LDL?", "What about smoking?", "how about blood pressure"])
def test_what_about_after_an_explanation_explains_the_next_thing(question, chat, ai):  # noqa: F811
    chat.ask(ARTERIES)
    assert chat.ask(question)["what_if_turn"] is None and "patient" not in context(ai[-1])


def test_simpler_after_a_what_if_card_explains_the_score(chat, ai):  # noqa: F811
    show_in_chat(chat)
    assert "each with a fixed cut-off" in chat.ask("I don't understand")["reply"] and ai == []


@pytest.mark.parametrize("question", ["I don't understand my plan", "Explain cholesterol simply", "What is a simpler action in my plan?", "Is there a simple exercise?"])
def test_a_question_with_its_own_subject_is_not_a_request_to_simplify(question):
    assert not asks_to_simplify(question)


def test_a_question_about_an_action_is_not_a_general_lesson():
    assert not any(chatbot_teaching.is_concept(question) for question in ("What's an easier version?", "Why is that one first?", "What is the next step?", "Is it far?", "How do I lower my cholesterol?"))
    assert chatbot_teaching.is_concept("What is an arrhythmia?")


def test_limits_still_apply_to_a_general_question(chat, history, ai):  # noqa: F811
    history[0] = history_item(systolic_bp=190, diastolic_bp=125, total_cholesterol=236)
    chat.ask("Is exercise good for me?")
    assert ai == []


def test_the_guidance_holds_no_figures():
    """The number check takes any figure in the context for one the reply may use."""
    for question, concept, follow_up in ((ARTERIES, True, False), ("Tell me more", True, True), ("I don't understand", True, True)):
        assert not any(character.isdigit() for character in chatbot_teaching.guidance(question, concept, follow_up))


# ---------- finding the evidence ----------


def test_the_patients_words_find_the_clinical_passages(monkeypatch):
    """Keyword search only (no key, no request): "arteries" is "atherosclerosis" in the guidelines."""
    if chatbot_rag_service._load_guideline_index() is None:
        pytest.skip("the guideline index is not built here")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert chatbot_rag_service.retrieve_guidelines(ARTERIES) == []
    found = chatbot_rag_service.retrieve_guidelines(ARTERIES, keywords=chatbot_teaching.clinical_words(ARTERIES))
    assert found and any("atheroscl" in item["content"].lower() for item in found)


# ---------- the lists on an empty chat (14c) ----------


def start_lists():
    source = (Path(__file__).resolve().parents[2] / "frontend/src/pages/patient/chatbot/guidedQuestions.ts").read_text(encoding="utf-8")
    learn = re.findall(r'question: "([^"]+)"', source)
    with_result = re.search(r'\? \["What is my latest risk\?"[^\]]*\]', source).group()
    return learn, re.findall(r'"([^"]+)"', with_result)


def test_the_start_lists_are_answered_as_meant(chat, ai):  # noqa: F811
    learn, results = start_lists()
    assert len(learn) == 7 and len(results) == 4
    for question in learn:
        calls = len(ai)
        reply = chat.ask(question)
        assert len(ai) == calls + 1 and "patient" not in context(ai[-1]) and not reply["urgent"], question
    for question in results:
        calls = len(ai)
        reply = chat.ask(question)["reply"]
        assert (len(ai) > calls and "patient" in context(ai[-1])) or "13 Dec 2026" in reply or "check-in" in reply, (question, reply)
