"""Chatbot what-if wiring (phase 2 of docs/chatbot-what-if.md): numbers only from the simulator, one AI call,
no number when it can't be scored. Fake server-ml (8-rule card maths), fake OpenAI, fictional patient."""

import asyncio
import json
import re

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.models import PatientAssessmentRequest, PatientSimulationRequest
from app.services import auth, chatbot_ai_service, chatbot_rag_service, ml_client, score_card, simulator, storage
from app.services.chatbot_what_if_view import describe_change, percent_label, whole
from tests.conftest import USER
from tests.test_simulator import card

INTAKE = {
    "age": 62, "sex": "male", "height_cm": 170, "weight": 82,
    "bp_input_type": "exact", "systolic_bp": 150, "diastolic_bp": 92,
    "cholesterol_input_type": "exact", "total_cholesterol": 240,
    "glucose_category": "normal", "diabetes_history": "no", "smoking_status": "yes",
    "cigarettes_per_day": "10_or_more", "diagnosed_hypertension": "no",
    "activity_level": "low", "alcohol_intake": "no",
}


def history_item(**overrides) -> dict:
    return {
        "assessment_id": "assess-1", "user_id": USER, "created_at": "2026-12-13T10:00:00",
        "risk_score": 0.194, "risk_category": "moderate", "confidence_level": "high", "missing_inputs": [],
        "prediction_method": score_card.PREDICTION_METHOD,
        "explanation": {"score_card": {"card_version": score_card.CARD_VERSION, "factors": []}},
        **INTAKE, **overrides,
    }


@pytest.fixture
def fake_ml(monkeypatch):
    calls = []

    async def score(scenarios):
        calls.append(dict(scenarios))
        return {name: {"name": name, **card(inputs)} for name, inputs in scenarios.items()}

    monkeypatch.setattr(ml_client, "score_card_scenarios", score)
    return calls


@pytest.fixture
def ai(monkeypatch):
    """Records every AI call; replies with a short sentence (no numbers)."""
    calls = []

    def generate(**kwargs):
        calls.append(kwargs)
        return {"reply": "That would help. A good first step is to set a quit date."}

    def stream(**kwargs):
        calls.append(kwargs)
        return iter(["That would help. ", "Set a quit date."])

    monkeypatch.setattr(chatbot_ai_service, "generate_ai_reply", generate)
    monkeypatch.setattr(chatbot_ai_service, "stream_ai_reply", stream)
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", lambda *args, **kwargs: [])
    return calls


@pytest.fixture
def history(monkeypatch):
    items = [history_item()]
    monkeypatch.setattr(storage, "patient_assessment_history", lambda user_id: list(items) if user_id == USER else [])
    return items


@pytest.fixture
def signed_in(monkeypatch):
    async def actor(credentials):
        return auth.Actor(USER, "GENERAL_USER")

    monkeypatch.setattr(auth, "optional_actor", actor)


client = TestClient(app)


def ask(message, **extra):
    response = client.post("/api/chatbot/message", json={"message": message, **extra})
    assert response.status_code == 200, response.text
    return response.json()


def events(text):
    found = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        found.append((lines["event"], json.loads(lines["data"])))
    return found


def direct_result(scenario_overrides):
    baseline = PatientAssessmentRequest(user_id=USER, **INTAKE)
    scenario = PatientAssessmentRequest(user_id=USER, **{**INTAKE, **scenario_overrides})
    return asyncio.run(simulator.simulate(PatientSimulationRequest(baseline=baseline, scenario=scenario)))


# ---------------------------------------------------------------- the card


def test_card_numbers_come_from_the_simulator(signed_in, history, fake_ml, ai):
    body = ask("What if I quit smoking and lose 5 kg?")
    expected = direct_result({"smoking_status": "no", "cigarettes_per_day": None, "weight": 77.0})

    what_if = body["what_if"]
    assert body["what_if_turn"]["status"] == "card"
    assert what_if["assessment_id"] == "assess-1"
    assert what_if["levers"] == {"smoking": {"action": "quit"}, "weight": {"delta_kg": -5.0}}
    assert what_if["baseline_percentage"] == whole(expected.baseline.risk_percentage)
    assert what_if["scenario_percentage"] == whole(expected.scenario.risk_percentage)
    assert what_if["best_percentage"] == whole(expected.best_achievable.risk_percentage)
    assert what_if["change_text"] == describe_change(expected.baseline.risk_percentage, expected.scenario.risk_percentage)[0]
    assert what_if["natural_frequency"].startswith(f"About {whole(expected.scenario.risk_percentage)} out of 100")
    assert [c["lever"] for c in what_if["changes"]] == [c.lever for c in sorted(expected.changes, key=lambda c: c.rank)]
    # Card points are never shown, only percentage points.
    assert not re.search(r"\b\d+ points?\b", json.dumps(what_if).replace("percentage point", "percentage-point"))
    assert "total_points" not in json.dumps(what_if)


def test_one_ai_call_and_the_prompt_carries_no_risk_figure(signed_in, history, fake_ml, ai):
    body = ask("What if I quit smoking and lose 5 kg?")
    assert len(ai) == 1
    block = ai[0]["what_if_block"]
    # The app writes the numbers (test_chatbot_numbers.py) and what moved them; the AI is only asked for advice.
    assert not re.search(r"\d+%|percentage point|out of 100", block) and "Changes to advise on" in block
    assert body["what_if"]["change_text"].lower() in body["reply"]
    assert "2-3 short sentences" in block

    messages = chatbot_ai_service.build_input_messages("q", {}, [], [], block)
    assert json.loads(messages[1]["content"])["what_if"] == block
    system = messages[0]["content"]
    assert "Never write a risk number in any form" in system
    assert "Salt substitutes are not recommended" in system


def test_stream_done_payload_carries_the_card(signed_in, history, fake_ml, ai):
    response = client.post("/api/chatbot/stream", json={"message": "What if I quit smoking?"})
    assert response.status_code == 200
    found = events(response.text)
    assert [name for name, _ in found] == ["done"]  # checked as a whole before anything is shown
    done = found[-1][1]
    assert done["what_if"]["levers"] == {"smoking": {"action": "quit"}}
    assert done["what_if_turn"]["status"] == "card"
    assert len(ai) == 1 and ai[0]["what_if_block"]


def test_follow_up_chips_stack_the_patients_other_score_lines(signed_in, history, fake_ml, ai):
    turn = ask("What if I quit smoking?")["what_if_turn"]
    labels = [chip["label"] for chip in turn["chips"]]
    assert "+ Weight milestone" in labels and "+ Cholesterol below 5.2 mmol/L" in labels
    assert "+ Quit smoking" not in labels
    assert all(chip["from_chip"] for chip in turn["chips"] if chip["label"].startswith("+"))
    assert {"Which change should I start with?", "How do I get there?"} <= set(labels)


def test_chip_follow_up_merges_with_the_previous_card(signed_in, history, fake_ml, ai):
    body = ask("What if my cholesterol drops below 200?", what_if_levers={"smoking": {"action": "quit"}}, from_chip=True)
    assert body["what_if"]["levers"] == {"smoking": {"action": "quit"}, "cholesterol": {"mgdl": 199.0}}


def test_best_achievable(signed_in, history, fake_ml, ai):
    what_if = ask("What's the best I could reach?")["what_if"]
    assert what_if["best_achievable_only"] and what_if["changes"] == []
    assert what_if["scenario_percentage"] == what_if["best_percentage"] < what_if["baseline_percentage"]


def test_high_band_caveat_only_in_the_high_band(signed_in, history, fake_ml, ai):
    assert ask("What if I quit smoking?")["what_if"]["high_band_caveat"] is (
        "high" in {direct_result({"smoking_status": "no", "cigarettes_per_day": None}).baseline.risk_category,
                   direct_result({"smoking_status": "no", "cigarettes_per_day": None}).scenario.risk_category}
    )
    history[0] = history_item(age=40, smoking_status="no", cigarettes_per_day=None, total_cholesterol=180, weight=65)
    assert ask("What if I lose 2 kg?")["what_if"]["high_band_caveat"] is False


# ---------------------------------------------------------------- no number


def test_unscored_only_turn_skips_the_simulator(signed_in, history, fake_ml, ai):
    body = ask("What if I walk 30 mins and cut salt?")
    assert body["what_if"] is None and fake_ml == []
    turn = body["what_if_turn"]
    assert turn["status"] == "unscored" and set(turn["unscored"]) == {"activity", "salt"}
    labels = [chip["label"] for chip in turn["chips"]]
    assert labels[0] == "Quit smoking" and labels[-1] == "See the best I could reach"
    assert "not measured by the 8-rule score" in ai[0]["what_if_block"]
    assert not re.search(r"\d+%", ai[0]["what_if_block"])


def test_salt_substitutes_are_flagged_in_the_prompt_and_the_fallback(signed_in, history, fake_ml, monkeypatch):
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", lambda *args, **kwargs: [])
    body = ask("What if I use a salt substitute?")  # OpenAI key is empty in tests: the fallback answers
    assert body["what_if_turn"]["salt_substitute"] is True
    assert "Salt substitutes are not recommended" in body["reply"]


def test_salt_substitute_line_in_the_prompt_block(signed_in, history, fake_ml, ai):
    ask("What if I use a salt substitute instead of salt?")
    assert "Salt substitutes are not recommended in this app" in ai[0]["what_if_block"]


def test_cutting_down_asks_instead_of_scoring(signed_in, history, fake_ml, ai):
    body = ask("What if I cut down to 5 sticks?")
    assert body["what_if"] is None and fake_ml == []
    chips = body["what_if_turn"]["chips"]
    assert body["what_if_turn"]["status"] == "clarify"
    assert chips[0] == {"label": "Simulate quitting completely", "message": "What if I quit smoking completely?", "from_chip": True}
    assert any("mQuit" in chip["label"] and chip["from_chip"] is False for chip in chips)


def test_vague_weight_chips_use_the_saved_values(signed_in, history, fake_ml, ai):
    labels = [chip["label"] for chip in ask("What if I lose some weight?")["what_if_turn"]["chips"]]
    assert labels[:3] == ["Goal: BMI below 23 (66.1 kg)", "Score milestone: BMI below 25 (71.9 kg)", "Lose 5 kg (to 77 kg)"]


def test_diagnosed_diabetes_blood_sugar_is_with_the_doctor(signed_in, history, fake_ml, ai):
    history[0] = history_item(diabetes_history="yes", glucose_category="well_above_normal")
    turn = ask("What if my blood sugar is normal?")["what_if_turn"]
    assert turn["status"] == "no_change" and turn["notes"] == ["glucose_with_doctor"]
    assert fake_ml == []


def test_server_ml_down_gives_no_number(signed_in, history, monkeypatch):
    async def down(scenarios):
        raise ConnectionError("server-ml unreachable")

    monkeypatch.setattr(ml_client, "score_card_scenarios", down)
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", lambda *args, **kwargs: [])
    body = ask("What if I quit smoking?")  # fallback reply (no OpenAI key in tests)
    assert body["what_if"] is None and body["what_if_turn"]["status"] == "unavailable"
    assert body["reply"] == "Your risk estimate can't be worked out right now. Please try again in a few minutes."
    assert not re.search(r"\d", body["reply"])


def test_fallback_reply_quotes_only_the_card(signed_in, history, fake_ml, monkeypatch):
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", lambda *args, **kwargs: [])
    body = ask("What if I quit smoking?")
    what_if = body["what_if"]
    assert set(re.findall(r"<?\d+%", body["reply"])) == {what_if["baseline_label"], what_if["scenario_label"]}


def test_with_your_doctor_belongs_to_the_best_achievable_not_the_scenario(signed_in, history, fake_ml, monkeypatch):
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", lambda *args, **kwargs: [])
    history[0] = history_item(diastolic_bp=104, systolic_bp=160)  # stage 2: the best achievable needs a doctor
    quit_reply = ask("What if I quit smoking?")["reply"]
    assert "doctor" not in quit_reply
    bp_reply = ask("What if my bottom blood pressure number drops below 100?")["reply"]
    assert "lowered with your doctor" in bp_reply
    best_reply = ask("What's the best I could reach?")["reply"]
    assert "with your doctor" in best_reply


def test_no_assessment_and_older_score(signed_in, history, fake_ml, ai):
    history[0] = history_item(explanation={"score_card": {"factors": []}})  # older 6-rule card (no version)
    turn = ask("What if I quit smoking?")["what_if_turn"]
    assert turn["status"] == "no_assessment" and turn["notes"] == ["older_score"]
    history.clear()
    assert ask("What if I quit smoking?")["what_if_turn"]["status"] == "no_assessment"
    assert fake_ml == []


# ---------------------------------------------------------------- auth and tampering


def test_signed_out_chat_answers_as_before_without_a_what_if(history, fake_ml, ai):
    body = ask("What if I quit smoking?")
    assert body["what_if"] is None and body["what_if_turn"] is None and fake_ml == []
    assert ai[0]["what_if_block"] is None


def test_bad_token_is_401_and_an_auth_outage_continues_signed_out(history, fake_ml, ai, monkeypatch):
    async def expired(credentials):
        raise HTTPException(401, "Your session has expired.")

    monkeypatch.setattr(auth, "verified_actor", expired)
    response = client.post("/api/chatbot/message", json={"message": "What if I quit smoking?"}, headers={"Authorization": "Bearer bad"})
    assert response.status_code == 401

    async def outage(credentials):
        raise HTTPException(503, "Authentication is unavailable.")

    monkeypatch.setattr(auth, "verified_actor", outage)
    response = client.post("/api/chatbot/message", json={"message": "What if I quit smoking?"}, headers={"Authorization": "Bearer x"})
    assert response.status_code == 200 and response.json()["what_if_turn"] is None


def test_valid_token_resolves_the_actor(history, fake_ml, ai, monkeypatch):
    async def valid(credentials):
        return auth.Actor(USER, "GENERAL_USER")

    monkeypatch.setattr(auth, "verified_actor", valid)
    response = client.post("/api/chatbot/message", json={"message": "What if I quit smoking?"}, headers={"Authorization": "Bearer ok"})
    assert response.json()["what_if_turn"]["status"] == "card"


@pytest.mark.parametrize("levers", [{"smoking": {"action": "start"}}, {"age": {"years": 40}}, {"weight": {"kg": 5000}}])
def test_tampered_follow_up_levers_are_rejected(signed_in, history, fake_ml, ai, levers):
    for path in ("/api/chatbot/message", "/api/chatbot/stream"):  # signed in: levers are checked
        response = client.post(path, json={"message": "And what if I also lose 5 kg?", "what_if_levers": levers})
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "INVALID_WHAT_IF"
    assert fake_ml == [] and ai == []


# ---------------------------------------------------------------- unchanged chatbot


def test_ordinary_questions_have_no_what_if(signed_in, history, fake_ml, ai):
    body = ask("Is a blood pressure of 140/90 high?")
    assert body["what_if"] is None and body["what_if_turn"] is None
    assert ai[0]["what_if_block"] is None and fake_ml == []


def test_rounding_matches_the_frontend():
    assert whole(84.5) == 85 and whole(2.5) == 3  # half up, as Math.round (Python's round gives 84 and 2)
    assert percent_label(0.4) == "<1%" and percent_label(0.5) == "1%"
    assert describe_change(84.7, 29.8) == ("55 percentage points lower", -1)
    assert describe_change(10.2, 10.4) == ("Less than 1 percentage point higher", 1)
    assert describe_change(12.0, 12.0) == ("No change on this score", 0)


# ---------------------------------------------------------------- the blood pressure target without a bottom number

TARGET = "What if I reach my blood pressure target?"


@pytest.mark.parametrize("systolic,expected", [(150, 139.0), (120, 120.0), (85, 85.0)])
def test_the_target_without_a_bottom_number_is_scored_as_it_is(signed_in, history, fake_ml, ai, systolic, expected):
    history[0] = history_item(systolic_bp=systolic, diastolic_bp=None)
    sent = []
    real = simulator.simulate

    async def simulate(request):
        sent.append(request.scenario)
        return await real(request)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(simulator, "simulate", simulate)
        first = ask(TARGET)
        second = ask("What if I also quit smoking?", what_if_levers=first["what_if"]["levers"], from_chip=False)

    assert first["what_if_turn"]["status"] == second["what_if_turn"]["status"] == "card"
    assert [(s.systolic_bp, s.diastolic_bp) for s in sent] == [(expected, None)] * 2
    assert sent[1].smoking_status == "no"
    # The top number alone never moves this score: no change is claimed, and the reason is given.
    assert first["what_if"]["change_direction"] == 0 and first["what_if"]["unchanged"]
    assert second["what_if"]["change_direction"] == -1
    # Nor is a bottom number shown: a reading with one reads "139/89 mmHg".
    readings = [change[side] for card in (first["what_if"], second["what_if"]) for change in card["changes"] if change["lever"] == "blood_pressure" for side in ("from_value", "to_value")]
    assert not [text for text in [*readings, first["reply"], second["reply"]] if re.search(r"\d+/\d+", text)]
    assert readings == ([] if systolic == expected else ["150 mmHg", "139 mmHg"] * 2)


def test_a_target_already_reached_says_nothing_changes(signed_in, history, fake_ml, ai):
    history[0] = history_item(systolic_bp=120, diastolic_bp=None)
    body = ask(TARGET)
    assert body["what_if"]["changes"] == [] and "nothing changes" in body["what_if"]["unchanged"][0]
