"""Who owns the numbers (stage 8, commit 4). The app writes every risk figure; the AI only explains, and its text is
checked before the patient sees it. Also: which assessment a figure came from, and why a change may not move it."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import PatientSimulationResponse
from app.services import chatbot_ai_service, chatbot_rag_service, chatbot_service, ml_client, simulator, storage
from app.services.chatbot_numbers import explanation_problem, first_unsupported_figure
from app.services.chatbot_what_if_view import build_card
from tests.test_chatbot_what_if_endpoint import ai, ask, events, fake_ml, history, history_item, signed_in  # noqa: F401 (fixtures)

client = TestClient(app)


def stream(message, **extra):
    response = client.post("/api/chatbot/stream", json={"message": message, **extra})
    assert response.status_code == 200, response.text
    return events(response.text)


def reply_with(monkeypatch, text):
    """The AI answers `text` on both endpoints (streamed in small pieces)."""
    calls = []
    pieces = [text[i : i + 7] for i in range(0, len(text), 7)]
    monkeypatch.setattr(chatbot_ai_service, "generate_ai_reply", lambda **k: (calls.append(k), {"reply": text})[1])
    monkeypatch.setattr(chatbot_ai_service, "stream_ai_reply", lambda **k: (calls.append(k), iter(pieces))[1])
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", lambda *a, **k: [])
    return calls


# ---------------------------------------------------------------- the check itself


@pytest.mark.parametrize("text", [
    "Your risk would fall to 3%.", "That is 13 percentage points lower.", "About 57 out of 100 people.", "Roughly 1 in 4 people like you.",
    "This halves your risk.", "You would be twice as likely to stay well.", "Your chance drops to twelve percent.", "It cuts your risk by a third.",
])
def test_an_explanation_may_not_contain_a_risk_figure(text):
    assert explanation_problem(text, direction=-1)


@pytest.mark.parametrize("text,direction", [
    ("These changes would raise your estimate.", -1), ("Your risk would go up with this.", -1), ("This won't lower your estimate.", -1),
    ("These changes would lower your risk.", 1), ("With this, your estimate comes down.", 1),
    ("This would lower your estimate.", 0), ("Your score would go up.", 0),
])
def test_an_explanation_may_not_contradict_the_result(text, direction):
    assert explanation_problem(text, direction=direction)


@pytest.mark.parametrize("text,direction", [
    ("Stopping smoking is one of the best things for your heart. Try setting a quit date.", -1),
    ("These changes would lower your estimate. Start with a 10-minute walk after dinner.", -1),
    ("High blood pressure strains your heart, so lowering it matters.", -1),
    ("Aim for 150 minutes of activity a week and less than 5 g of salt a day (Malaysian Hypertension CPG 2018).", None),
    ("This doesn't move your estimate, but quitting still lowers your real risk of heart disease.", 0),
    ("Gaining weight would raise your estimate.", 1),
])
def test_ordinary_explanations_pass(text, direction):
    assert explanation_problem(text, direction=direction) is None


def test_the_evaluated_sentences_stay_right():
    data = json.loads((Path(__file__).parent / "explanation_sentences.json").read_text(encoding="utf-8"))
    for group in data["sets"]:
        assert [text for text, direction in group["bad"] if not explanation_problem(text, direction)] == []
        assert [text for text, direction in group["good"] if explanation_problem(text, direction)] == []


def test_general_answers_may_only_quote_known_figures():
    known = '{"risk_score": 57.3, "text": "Quitting cuts the excess risk by 50% in a year"}'
    assert first_unsupported_figure("Your estimated risk is 57%, which is high.", known) is None
    assert first_unsupported_figure("Your risk can fall by 50% in a year.", known) is None
    assert first_unsupported_figure("High means 20% or more on your score.", known) is None  # the band cut-offs
    assert first_unsupported_figure("About 10% body weight loss helps blood pressure.", "{}") is None  # not a risk figure
    assert first_unsupported_figure("Your risk is about 35%.", known) == "35%"


# ---------------------------------------------------------------- what-if replies


@pytest.mark.parametrize("bad", [
    "Your risk would fall to 3%, which is 60% lower risk.",
    "Your estimate goes from 30% to 57%.",  # two real-looking values, reversed
    "These changes would raise your estimate.",
])
def test_a_bad_explanation_never_reaches_the_patient(bad, signed_in, history, fake_ml, monkeypatch):  # noqa: F811
    calls = reply_with(monkeypatch, bad)
    body = ask("What if I quit smoking?")
    found = stream("What if I quit smoking?")
    assert [name for name, _ in found] == ["done"] and found[0][1] == body
    assert bad not in body["reply"] and len(calls) == 2
    card = body["what_if"]
    assert card["scenario_label"] in body["reply"] and card["baseline_label"] in body["reply"] and card["change_text"].lower() in body["reply"]


def test_the_app_writes_the_numbers_and_the_ai_only_explains(signed_in, history, fake_ml, monkeypatch):  # noqa: F811
    text = "Stopping smoking helps your heart. A good first step is to set a quit date."
    calls = reply_with(monkeypatch, text)
    body = ask("What if I quit smoking?")
    summary, explanation = body["reply"].split("\n\n", 1)
    assert explanation == text and body["what_if"]["scenario_label"] in summary
    sent = json.dumps(chatbot_ai_service.build_input_messages("q", calls[0]["page_context"], [], [], calls[0]["what_if_block"])[1])
    for figure in (body["what_if"]["baseline_label"], body["what_if"]["scenario_label"], body["what_if"]["best_label"], "percentage point"):
        assert figure not in sent


def test_the_page_score_is_not_sent_with_a_what_if(signed_in, history, fake_ml, monkeypatch):  # noqa: F811
    calls = reply_with(monkeypatch, "Fine.")
    ask("What if I quit smoking?", page_context={"page": "assessment_result", "assessment_status": "current", "risk_score": 57.1, "risk_category": "High"})
    assert "risk_score" not in calls[0]["page_context"]


@pytest.mark.parametrize("message", [
    "What if I lose some weight?", "What if my dad quit smoking?", "What if I don't quit smoking?", "What if I stop my medication?", "What if my HDL increases?",
])
def test_questions_and_refusals_answer_at_once_without_the_ai(message, signed_in, history, fake_ml, ai):  # noqa: F811
    found = stream(message)
    assert [name for name, _ in found] == ["done"] and ai == [] and found[0][1]["reply"]


def test_an_unsafe_scenario_is_never_explained_by_the_ai(signed_in, history, fake_ml, ai):  # noqa: F811
    body = ask("What if my BP is 200/125?")
    assert ai == [] and any(w["severity"] == "danger" for w in body["what_if"]["warnings"]) and "not a target to aim for" in body["reply"]


def test_a_broken_stream_ends_with_one_complete_reply(signed_in, history, fake_ml, monkeypatch):  # noqa: F811
    def broken(**_kwargs):
        yield "Stopping smoking "
        raise TimeoutError("cut off")

    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", lambda *a, **k: [])
    monkeypatch.setattr(chatbot_ai_service, "stream_ai_reply", broken)
    found = stream("What if I quit smoking?")
    assert [name for name, _ in found] == ["done"] and found[0][1]["reply"] == ask("What if I quit smoking?")["reply"]


# ---------------------------------------------------------------- general answers


PAGE = {"page": "assessment_result", "assessment_status": "current", "risk_score": 57.1, "risk_category": "High"}


def test_a_general_answer_streams_when_its_figures_are_known(signed_in, history, monkeypatch):  # noqa: F811
    history[0] = history_item(risk_score=0.571, risk_category="high")
    text = "Your estimated risk is 57%. That is in the high group. A doctor can help you plan."
    reply_with(monkeypatch, text)
    found = stream("Is 57% a lot?")
    assert len(found) > 3 and "".join(data["text"] for name, data in found if name == "delta") == text
    assert found[-1][1]["reply"] == text


def test_an_invented_risk_figure_is_never_streamed(signed_in, history, monkeypatch):  # noqa: F811
    history[0] = history_item(risk_score=0.571, risk_category="high")
    reply_with(monkeypatch, "Here is what it means. Your risk is about 35% right now. Do not worry.")
    found = stream("Is 57% a lot?")
    shown = "".join(data["text"] for name, data in found if name == "delta")
    assert "35" not in shown and "35%" not in found[-1][1]["reply"] and found[-1][1]["reply"]
    assert ask("Is 57% a lot?")["reply"] == found[-1][1]["reply"]


def test_one_message_never_retries_inside_the_client(monkeypatch):
    import openai

    options = []
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setattr(openai, "OpenAI", lambda **kwargs: options.append(kwargs) or (_ for _ in ()).throw(RuntimeError("stop")))
    for call in (lambda: chatbot_ai_service._client(1.0), lambda: chatbot_rag_service._embed_queries(["q"])):
        with pytest.raises(RuntimeError):
            call()
    assert [kwargs["max_retries"] for kwargs in options] == [0, 0]


# ---------------------------------------------------------------- a change that doesn't move the score


@pytest.mark.parametrize("message,saved,words", [
    ("What if I quit smoking?", {"cigarettes_per_day": "under_10"}, ["10 or more cigarettes", "still"]),
    ("What if I lose 2 kg?", {}, ["BMI", "25", "still"]),
    ("What if I lose 5 kg?", {"weight": 66}, ["already"]),
    ("What if my systolic drops to 130?", {}, ["bottom number", "still"]),
    ("What if my bottom number is 85?", {}, ["100"]),
    ("What if my cholesterol is 5.4?", {}, ["5.2 mmol/L", "still"]),
    ("What if my blood sugar is normal?", {"glucose_category": "above_normal"}, ["blood sugar", "7.0 mmol/L"]),
])
def test_no_change_is_explained(message, saved, words, signed_in, history, fake_ml, ai):  # noqa: F811
    history[0] = history_item(**saved)
    body = ask(message)
    card = body["what_if"]
    assert card["change_direction"] == 0 and len(card["unchanged"]) == 1
    assert all(word in card["unchanged"][0] for word in words) and card["unchanged"][0] in body["reply"]


def test_a_change_hidden_by_rounding_is_not_called_no_change(signed_in, history, fake_ml, ai):  # noqa: F811
    history[0] = history_item(age=30, sex="female", smoking_status="no", cigarettes_per_day=None, weight=60, total_cholesterol=210, diastolic_bp=80, systolic_bp=120)
    card = ask("What if my cholesterol is 190?")["what_if"]
    assert card["change_text"].startswith("Less than 1 percentage point") and "rounding" in card["unchanged"][0]


def test_only_the_part_that_did_nothing_is_explained(signed_in, history, fake_ml, ai):  # noqa: F811
    card = ask("What if I quit smoking and lose 2 kg?")["what_if"]
    assert card["change_direction"] == -1 and len(card["unchanged"]) == 1 and "BMI" in card["unchanged"][0]


# ---------------------------------------------------------------- which assessment


def test_the_card_says_which_check_in_it_used(signed_in, history, fake_ml, ai):  # noqa: F811
    body = ask("What if I quit smoking?")
    assert body["what_if"]["assessed_at"] == "2026-12-13T10:00:00" and "13 Dec 2026" in body["reply"]


def test_values_that_were_not_entered_are_named(signed_in, history, fake_ml, ai):  # noqa: F811
    history[0] = history_item(cholesterol_input_type="unknown", total_cholesterol=None)
    lines = ask("What if I quit smoking?")["what_if_turn"]["explanations"]
    assert any("cholesterol" in line and "not entered" in line for line in lines)


def test_an_older_score_is_not_mixed_with_the_current_one(signed_in, history, fake_ml, ai):  # noqa: F811
    history[0] = history_item(explanation={"score_card": {"factors": []}})
    reply = ask("What if I quit smoking?")["reply"]
    assert "older" in reply and "13 Dec 2026" in reply and "%" not in reply


def test_a_database_outage_is_not_reported_as_no_assessment(signed_in, history, fake_ml, ai, monkeypatch):  # noqa: F811
    def down(_user_id):
        raise ConnectionError("database unreachable")

    monkeypatch.setattr(storage, "patient_assessment_history", down)
    body = ask("What if I quit smoking?")
    turn = body["what_if_turn"]
    assert turn["status"] == "unavailable" and turn["notes"] == ["storage_unavailable"]
    assert "load your saved results" in body["reply"] and "database" not in body["reply"] and ai == []


def test_a_score_from_the_page_is_never_used(signed_in, history, monkeypatch):  # noqa: F811
    calls = reply_with(monkeypatch, "Fine.")
    ask("What does my risk score mean?", page_context=PAGE)
    assert "57.1" not in json.dumps(calls[-1]["page_context"]) and "19%" in calls[-1]["page_context"]["patient"]["estimated_risk"]  # the saved result, not the page's
    ask("Is that a lot, 57%?", page_context=PAGE)
    assert "57.1" not in json.dumps(calls[-1]["page_context"]) and calls[-1]["page_context"]["patient"]["estimated_risk"].startswith("19%")


def scored_card(now: float, alone: float, points_removed: int):
    """The card for one change, from the scores the simulator would return."""
    point = {"risk_score": now, "risk_percentage": simulator._percent(now), "risk_category": "high", "total_points": 14}
    after = {**point, "risk_score": alone, "risk_percentage": simulator._percent(alone)}
    change = {"lever": "weight", "label": "Body weight", "from_value": "82 kg", "to_value": "80 kg", "risk_score_alone": alone,
              "risk_change_alone": round(alone - now, 4), "points_removed": points_removed}
    result = PatientSimulationResponse(
        baseline=point, scenario=after, risk_change=round(alone - now, 4), baseline_risk=now, scenario_risk=alone, best_achievable_risk=now,
        best_achievable=point, delta_pp=0, changes=[change], confidence_level="high", missing_inputs=[], disclaimer="Estimate only.",
    )
    return build_card(result, [], {"weight": {"kg": 80}}, "a-1", [], False)


def test_a_change_that_leaves_the_score_alone_is_never_called_higher_or_lower():
    """Now is rounded to one decimal (24.25% is 24.2); the same score for the change alone must not look like a rise."""
    wrong = [score / 10000 for score in range(10001) if scored_card(score / 10000, score / 10000, 0).changes[0].change_text != "No change on this score"]
    assert wrong == []


def test_a_single_change_reads_the_same_on_its_own_as_in_the_result():
    card = scored_card(0.3613, 0.2425, 2)
    assert card.changes[0].change_text == card.change_text == "12 percentage points lower"
