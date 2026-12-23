"""Chatbot retrieval (hybrid search, context-aware queries), citation checks and the streaming endpoint.

Uses a tiny fake guideline index with hand-made embeddings, so no OpenAI call and no copyrighted text.
"""

import json

import numpy as np
import pytest

from app.services import chatbot_ai_service, chatbot_rag_service
from app.services.chatbot_citations import check_citations
from app.services.chatbot_rag_service import BM25, GuidelineIndex

# Axes of the fake embedding space: 0 salt, 1 exercise, 2 smoking, 3 cholesterol, 4 diabetes, 5 anything else
CHUNKS = [
    ("msh_hypertension_2018", 40, "4.7 Sodium Restriction", "Reduce salt intake to less than 5 g a day to lower blood pressure.", [1, 0, 0, 0, 0, 0]),
    ("msh_hypertension_2018", 40, "4.7 Sodium Restriction", "Reduce salt intake to less than 5 g a day to lower blood pressure readings.", [0.98, 0, 0, 0, 0.05, 0]),
    ("who_pa_2020", 14, "", "Adults should do at least 150 minutes of moderate-intensity physical activity a week.", [0, 1, 0, 0, 0, 0]),
    ("cvd_prevention_2017", 75, "8.3 Smoking Intervention", "Stopping smoking at any age lowers cardiovascular risk.", [0, 0, 1, 0, 0, 0]),
    ("dyslipidaemia_2023", 46, "7.1 Dietary Fibre", "Oats and legumes contain soluble fibre which lowers LDL cholesterol.", [0, 0, 0, 1, 0, 0]),
    ("t2dm_2020", 26, "2.4 Diagnostic tests", "An HbA1c of 6.3% or more is used to diagnose diabetes.", [0, 0, 0, 0.2, 0.3, 0]),
    ("who_salt_2025", 24, "", "Lower-sodium salt substitutes that contain potassium can replace regular table salt.", [0.8, 0.6, 0, 0, 0, 0]),
]


def _unit(vector):
    array = np.asarray(vector, dtype=np.float32)
    return array / np.linalg.norm(array)


@pytest.fixture
def fake_index(monkeypatch):
    chunks = [
        {"id": f"{source}:p{page}:{i}", "source_id": source, "page": page, "section": section, "text": text}
        for i, (source, page, section, text, _) in enumerate(CHUNKS)
    ]
    matrix = np.stack([_unit(vector) for *_, vector in CHUNKS])
    index = GuidelineIndex(chunks=chunks, matrix=matrix, bm25=BM25([f"{c['section']} {c['text']}" for c in chunks]))
    monkeypatch.setattr(chatbot_rag_service, "_load_guideline_index", lambda: index)
    return index


def fake_embeddings(monkeypatch, mapping):
    """mapping: substring of the query -> embedding; unknown queries embed onto nothing relevant."""

    def embed(queries):
        rows = []
        for query in queries:
            vector = next((v for key, v in mapping.items() if key in query.lower()), [0, 0, 0, 0, 0, 1])
            rows.append(_unit(vector))
        return np.stack(rows)

    monkeypatch.setattr(chatbot_rag_service, "_embed_queries", embed)


# ---------------------------------------------------------------- queries


def test_short_follow_ups_borrow_the_previous_question():
    assert chatbot_rag_service.build_query("what about salt?", "How can I lower my blood pressure?") == (
        "How can I lower my blood pressure?\nwhat about salt?"
    )
    long_question = "Which cooking oils are healthiest for people with high cholesterol?"
    assert chatbot_rag_service.build_query(long_question, "Earlier question") == long_question


def test_topic_free_questions_search_once_per_top_factor():
    context = {"top_factors": ["Smoking", "Blood pressure", "Cholesterol", "Age"]}
    queries = chatbot_rag_service.build_queries("What should I focus on first?", None, context)
    assert queries == [
        "Practical lifestyle advice to improve Smoking",
        "Practical lifestyle advice to improve Blood pressure",
        "Practical lifestyle advice to improve Cholesterol",
    ]
    # Questions with their own topic keep it, even on a page with risk factors.
    assert chatbot_rag_service.build_queries("Is the DASH diet good?", None, context) == ["Is the DASH diet good?"]
    assert chatbot_rag_service.build_queries("What does my risk score mean?", None, context) == ["What does my risk score mean?"]


# ---------------------------------------------------------------- hybrid retrieval


def test_hybrid_search_finds_exact_terms_and_skips_near_duplicates(fake_index, monkeypatch):
    fake_embeddings(monkeypatch, {"salt": [1, 0, 0, 0, 0, 0]})
    hits = chatbot_rag_service.retrieve_guidelines("How much salt should I eat?")

    ids = [(hit["source_id"], hit["page"]) for hit in hits]
    assert ids[0] == ("msh_hypertension_2018", 40)
    assert ("who_salt_2025", 24) in ids
    # The second sodium chunk repeats the first almost word for word.
    assert sum(1 for hit in hits if hit["source_id"] == "msh_hypertension_2018") == 1
    assert all(hit["match"] == "hybrid" for hit in hits)
    assert hits[0]["section"] == "Sodium Restriction"  # numbering stripped for display
    assert hits[0]["region"] == "Malaysia"


def test_keyword_match_rescues_an_excerpt_the_embedding_under_ranks(fake_index, monkeypatch):
    # The HbA1c chunk is only ~0.31 similar to the query embedding, under the 0.35 threshold on its own.
    fake_embeddings(monkeypatch, {"hba1c": [0, 0, 0, 0, 0.37, 0.93]})
    hits = chatbot_rag_service.retrieve_guidelines("What HbA1c means diabetes?")
    assert [(hit["source_id"], hit["page"]) for hit in hits] == [("t2dm_2020", 26)]
    assert 0.28 <= hits[0]["score"] < chatbot_rag_service.MIN_GUIDELINE_SIMILARITY


def test_topic_free_question_uses_the_page_context_factors(fake_index, monkeypatch):
    fake_embeddings(monkeypatch, {"smoking": [0, 0, 1, 0, 0, 0], "cholesterol": [0, 0, 0, 1, 0, 0]})
    hits = chatbot_rag_service.retrieve_guidelines(
        "What should I focus on first?", page_context={"top_factors": ["Smoking", "Cholesterol"]}
    )
    sources = {hit["source_id"] for hit in hits}
    assert {"cvd_prevention_2017", "dyslipidaemia_2023"} <= sources


def test_source_filter_keeps_action_plans_on_malaysian_guidelines(fake_index, monkeypatch):
    from app.services.guideline_sources import MALAYSIAN_SOURCE_IDS

    fake_embeddings(monkeypatch, {"activity": [0, 1, 0, 0, 0, 0], "salt": [1, 0, 0, 0, 0, 0]})
    results = chatbot_rag_service.search_guidelines(
        {"activity": "physical activity each week", "salt": "salt substitutes"}, source_ids=MALAYSIAN_SOURCE_IDS
    )
    for hits in results.values():
        assert all(hit["source_id"] in MALAYSIAN_SOURCE_IDS for hit in hits)
    assert not results["activity"]  # the only activity excerpt is WHO's


def test_keyword_search_still_works_without_embeddings(fake_index, monkeypatch):
    def unavailable(_queries):
        raise RuntimeError("OPENAI_API_KEY is not configured")

    monkeypatch.setattr(chatbot_rag_service, "_embed_queries", unavailable)
    hits = chatbot_rag_service.retrieve_guidelines("soluble fibre oats LDL cholesterol")
    assert hits and hits[0]["source_id"] == "dyslipidaemia_2023"
    assert hits[0]["match"] == "lexical"
    assert not chatbot_rag_service.has_relevant_guideline(hits)  # BM25 scores never open the scope check


def test_unrelated_questions_do_not_pass_the_scope_signal(fake_index, monkeypatch):
    fake_embeddings(monkeypatch, {})
    hits = chatbot_rag_service.retrieve_guidelines("Recommend a good movie to watch tonight")
    assert not chatbot_rag_service.has_relevant_guideline(hits)


def test_app_help_answers_questions_about_the_app():
    chatbot_rag_service._load_knowledge.cache_clear()
    hits = chatbot_rag_service._retrieve_curated("Why is my confidence level medium?", {"page": "assessment_result"}, 3)
    assert hits and hits[0]["id"] == "app_confidence"
    assert hits[0]["kind"] == "app_help"


# ---------------------------------------------------------------- citations


GUIDELINE_HITS = [
    {"kind": "guideline", "source_id": "msh_hypertension_2018", "section": "Home BP Measurement"},
    {"kind": "guideline", "source_id": "nice_ng136", "section": ""},
]


def test_grounded_citations_become_sources():
    reply = (
        "Home readings use a lower cut-off (Malaysian Hypertension CPG 2018), "
        "while the UK NICE guideline averages several days (UK NICE Hypertension Guideline NG136)."
    )
    cleaned, sources = check_citations(reply, GUIDELINE_HITS)
    assert cleaned == reply
    assert [source["name"] for source in sources] == ["Malaysian Hypertension CPG 2018", "UK NICE Hypertension Guideline NG136"]
    assert sources[0]["section"] == "Home BP Measurement"
    assert sources[1]["region"] == "United Kingdom (NICE)"


def test_ungrounded_citations_are_removed():
    reply = (
        "Aim for less salt (Malaysian Hypertension CPG 2018; WHO Salt Substitutes Guideline 2025). "
        "The US AHA Dietary Guidance 2021 also agrees (US AHA Dietary Guidance 2021)."
    )
    cleaned, sources = check_citations(reply, GUIDELINE_HITS)
    assert "WHO Salt" not in cleaned and "AHA" not in cleaned
    assert "(Malaysian Hypertension CPG 2018)" in cleaned
    assert "The clinical guidelines also agrees." in cleaned
    assert [source["name"] for source in sources] == ["Malaysian Hypertension CPG 2018"]


def test_replies_without_citations_have_no_sources():
    cleaned, sources = check_citations("Try a 10-minute walk after dinner.", GUIDELINE_HITS)
    assert cleaned == "Try a 10-minute walk after dinner."
    assert sources == []


# ---------------------------------------------------------------- endpoints


def _events(body: str) -> list[tuple[str, dict]]:
    events = []
    for block in body.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((lines["event"], json.loads(lines["data"])))
    return events


@pytest.fixture
def grounded_turn(monkeypatch):
    monkeypatch.setattr(
        chatbot_rag_service,
        "retrieve_knowledge",
        lambda *args, **kwargs: [
            {"kind": "guideline", "source_id": "msh_hypertension_2018", "section": "Sodium", "match": "hybrid", "score": 0.6},
        ],
    )


def test_stream_sends_deltas_then_a_checked_done_event(client, monkeypatch, grounded_turn):
    pieces = ["Cut down on salty sauces ", "(Malaysian Hypertension CPG 2018) ", "(WHO Salt Substitutes Guideline 2025)."]
    monkeypatch.setattr(chatbot_ai_service, "stream_ai_reply", lambda **kwargs: iter(pieces))

    response = client.post("/api/chatbot/stream", json={"message": "How can I eat less salt?", "page_context": {"page": "dashboard"}})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")

    events = _events(response.text)
    assert [name for name, _ in events] == ["delta", "delta", "delta", "done"]
    done = events[-1][1]
    assert done["reply"] == "Cut down on salty sauces (Malaysian Hypertension CPG 2018)."
    assert done["sources"] == [{"name": "Malaysian Hypertension CPG 2018", "section": "Sodium", "region": "Malaysia"}]
    assert done["suggested_questions"]


def test_stream_falls_back_when_openai_fails(client, monkeypatch, grounded_turn):
    def broken(**kwargs):
        raise RuntimeError("OPENAI_API_KEY is not configured")

    monkeypatch.setattr(chatbot_ai_service, "stream_ai_reply", broken)
    response = client.post("/api/chatbot/stream", json={"message": "How do reminders work?"})
    events = _events(response.text)
    assert [name for name, _ in events] == ["done"]
    assert "Reminders" in events[0][1]["reply"]


def test_stream_redirects_out_of_scope_questions(client, monkeypatch):
    monkeypatch.setattr(chatbot_rag_service, "retrieve_knowledge", lambda *args, **kwargs: [])
    response = client.post("/api/chatbot/stream", json={"message": "Who won the football last night?"})
    events = _events(response.text)
    assert [name for name, _ in events] == ["done"]
    assert events[0][1]["reply"].startswith("I can only help")
    assert events[0][1]["sources"] == []


def test_message_endpoint_returns_sources(client, monkeypatch, grounded_turn):
    monkeypatch.setattr(
        chatbot_ai_service,
        "generate_ai_reply",
        lambda **kwargs: {"reply": "Use less salt (Malaysian Hypertension CPG 2018)."},
    )
    response = client.post("/api/chatbot/message", json={"message": "How can I eat less salt?"})
    assert response.status_code == 200
    body = response.json()
    assert body["sources"][0]["name"] == "Malaysian Hypertension CPG 2018"


def test_empty_messages_are_rejected(client):
    assert client.post("/api/chatbot/stream", json={"message": "   "}).status_code == 422
