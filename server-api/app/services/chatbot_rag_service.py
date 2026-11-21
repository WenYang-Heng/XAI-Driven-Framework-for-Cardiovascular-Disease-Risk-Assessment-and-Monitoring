import json
import os
import re
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.services.guideline_sources import SOURCES_BY_ID

KNOWLEDGE_PATH = Path(__file__).resolve().parent.parent / "data" / "chatbot_knowledge.json"
INDEX_DIR = Path(__file__).resolve().parent.parent / "knowledge" / "index"
MAX_SNIPPET_LENGTH = 360

DEFAULT_EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_TIMEOUT_SECONDS = 4.0
GUIDELINE_LIMIT = 4
# Cosine similarity below this is treated as "not about the question" (text-embedding-3-small scale).
MIN_GUIDELINE_SIMILARITY = 0.35
# A guideline match this strong also lets an otherwise unrecognised question through the scope check.
MIN_SCOPE_SIMILARITY = 0.42
MIN_LEXICAL_OVERLAP = 3
FOLLOW_UP_MAX_WORDS = 6
STOP_WORDS = {
    "about",
    "after",
    "again",
    "also",
    "because",
    "could",
    "does",
    "from",
    "have",
    "help",
    "into",
    "like",
    "more",
    "need",
    "should",
    "that",
    "their",
    "there",
    "this",
    "what",
    "when",
    "where",
    "which",
    "with",
    "would",
    "your",
}


def embedding_model() -> str:
    return os.getenv("OPENAI_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)


def retrieve_knowledge(
    message: str,
    page_context: dict[str, Any],
    limit: int = 3,
    previous_user_message: str | None = None,
) -> list[dict[str, Any]]:
    """Guideline excerpts (semantic search) first, then curated snippets (keyword match). Never raises."""
    guideline_hits = retrieve_guidelines(message, previous_user_message)
    return guideline_hits + _retrieve_curated(message, page_context, limit)


def retrieve_guidelines(message: str, previous_user_message: str | None = None) -> list[dict[str, Any]]:
    index = _load_guideline_index()
    if index is None:
        return []
    chunks, matrix = index
    query = _guideline_query(message, previous_user_message)

    try:
        scores = matrix @ _embed_query(query)
        ranked = [(float(scores[i]), chunks[i]) for i in scores.argsort()[::-1][:GUIDELINE_LIMIT]]
        hits = [(score, chunk) for score, chunk in ranked if score >= MIN_GUIDELINE_SIMILARITY]
        match = "semantic"
    except Exception as error:  # no key, network or model mismatch: fall back to word overlap
        _log(f"guideline_semantic_unavailable reason={type(error).__name__}")
        hits = _lexical_guideline_hits(query, chunks)
        match = "lexical"

    return [_public_guideline(chunk, score, match) for score, chunk in hits]


def search_guidelines(queries: dict[str, str], per_query: int = 2) -> dict[str, list[dict[str, Any]]]:
    """Top guideline excerpts for several labelled queries, embedded in one call. Never raises.

    Returns {label: [excerpt, ...]}; labels with no relevant excerpt map to an empty list.
    """
    index = _load_guideline_index()
    if index is None or not queries:
        return {label: [] for label in queries}
    chunks, matrix = index
    labels = list(queries)

    try:
        query_matrix = _embed_queries([queries[label] for label in labels])
        results = {}
        for row, label in enumerate(labels):
            scores = matrix @ query_matrix[row]
            ranked = [(float(scores[i]), chunks[i]) for i in scores.argsort()[::-1][:per_query]]
            results[label] = [
                _public_guideline(chunk, score, "semantic")
                for score, chunk in ranked
                if score >= MIN_GUIDELINE_SIMILARITY
            ]
        return results
    except Exception as error:
        _log(f"guideline_semantic_unavailable reason={type(error).__name__}")
        return {
            label: [
                _public_guideline(chunk, score, "lexical")
                for score, chunk in _lexical_guideline_hits(queries[label], chunks)[:per_query]
            ]
            for label in labels
        }


def corpus_texts() -> list[str]:
    """Every indexed guideline passage (plus hand-written table renderings), for corpus-wide checks."""
    from app.services.guideline_sources import GUIDELINE_SOURCES

    index = _load_guideline_index()
    texts = [str(chunk.get("text", "")) for chunk in index[0]] if index else []
    return texts + [text for source in GUIDELINE_SOURCES for _, _, text in source.table_passages]


def has_relevant_guideline(retrieved_knowledge: list[dict[str, Any]]) -> bool:
    # Only cosine similarities are comparable to the threshold; lexical scores are word-overlap counts.
    return any(
        item.get("match") == "semantic" and float(item.get("score") or 0) >= MIN_SCOPE_SIMILARITY
        for item in retrieved_knowledge
    )


def _retrieve_curated(
    message: str,
    page_context: dict[str, Any],
    limit: int,
) -> list[dict[str, Any]]:
    if not _load_knowledge():
        return []
    message_text = message.lower()
    message_terms = _terms(message_text)
    query_text = _build_query_text(message, page_context)
    query_terms = _terms(query_text)
    scored: list[tuple[int, dict[str, Any]]] = []

    for item in _load_knowledge():
        score = _score_item(item, message_text, message_terms, query_text, query_terms)
        if score > 0:
            scored.append((score, item))

    if not scored and _looks_app_related(page_context):
        scored = [
            (1, item)
            for item in _load_knowledge()
            if item.get("topic") in {"heart_health_basics", "safety"}
        ]

    scored.sort(key=lambda pair: (-pair[0], str(pair[1].get("id", ""))))
    return [_public_item(item, score) for score, item in scored[: max(limit, 0)]]


@lru_cache(maxsize=1)
def _load_knowledge() -> tuple[dict[str, Any], ...]:
    # Optional hand-curated snippets; app/data/ is gitignored, so the file may not exist.
    try:
        with KNOWLEDGE_PATH.open("r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, ValueError):
        return tuple()
    if not isinstance(data, list):
        return tuple()
    return tuple(item for item in data if isinstance(item, dict))


@lru_cache(maxsize=1)
def _load_guideline_index() -> tuple[list[dict[str, Any]], Any] | None:
    chunks_path = INDEX_DIR / "guideline_chunks.json"
    matrix_path = INDEX_DIR / "guideline_embeddings.npy"
    try:
        import numpy as np

        payload = json.loads(chunks_path.read_text(encoding="utf-8"))
        matrix = np.load(matrix_path)
    except (OSError, ValueError, ImportError):
        _log("guideline_index_missing (run scripts.build_guideline_index to enable guideline retrieval)")
        return None

    chunks = payload.get("chunks", [])
    if payload.get("embedding_model") != embedding_model() or len(chunks) != len(matrix):
        _log("guideline_index_mismatch (rebuild the index for the configured embedding model)")
        return None
    _log(f"guideline_index_loaded chunks={len(chunks)}")
    return chunks, matrix


def _guideline_query(message: str, previous_user_message: str | None) -> str:
    # Short follow-ups ("what about salt?") borrow the previous question for context.
    if previous_user_message and len(message.split()) <= FOLLOW_UP_MAX_WORDS:
        return f"{previous_user_message.strip()}\n{message.strip()}"
    return message.strip()


def _embed_query(query: str) -> Any:
    return _embed_queries([query])[0]


def _embed_queries(queries: list[str]) -> Any:
    import numpy as np
    from openai import OpenAI

    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError("OPENAI_API_KEY is not configured")
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"), timeout=EMBEDDING_TIMEOUT_SECONDS)
    response = client.embeddings.create(model=embedding_model(), input=queries)
    matrix = np.asarray([item.embedding for item in response.data], dtype=np.float32)
    return matrix / np.linalg.norm(matrix, axis=1, keepdims=True)


def _lexical_guideline_hits(query: str, chunks: list[dict[str, Any]]) -> list[tuple[float, dict[str, Any]]]:
    query_terms = _terms(query)
    scored = []
    for chunk in chunks:
        overlap = len(query_terms & _terms(f"{chunk.get('section', '')} {chunk.get('text', '')}"))
        if overlap >= MIN_LEXICAL_OVERLAP:
            scored.append((float(overlap), chunk))
    scored.sort(key=lambda pair: -pair[0])
    return scored[:GUIDELINE_LIMIT]


def _public_guideline(chunk: dict[str, Any], score: float, match: str) -> dict[str, Any]:
    source = SOURCES_BY_ID.get(str(chunk.get("source_id")))
    return {
        "id": chunk.get("id"),
        "kind": "guideline",
        "match": match,
        "topic": chunk.get("section") or "",
        "source_name": source.short_name if source else str(chunk.get("source_id")),
        "page": chunk.get("page"),
        "content": chunk.get("text", ""),
        "score": round(score, 3),
    }


def _log(message: str) -> None:
    print(f"[chatbot-rag] {message}", file=sys.stderr, flush=True)


def _build_query_text(message: str, page_context: dict[str, Any]) -> str:
    parts = [message, str(page_context.get("page", ""))]

    for key in ["risk_category", "confidence_level", "latest_risk_category"]:
        if page_context.get(key):
            parts.append(str(page_context[key]))

    for key in ["top_factors", "missing_inputs", "available_inputs"]:
        value = page_context.get(key)
        if isinstance(value, list):
            parts.extend(str(item) for item in value[:5])

    action_items = page_context.get("action_items")
    if isinstance(action_items, list):
        for item in action_items[:3]:
            if isinstance(item, dict):
                parts.extend(str(item.get(key, "")) for key in ["title", "factor", "priority"])

    return " ".join(part for part in parts if part).lower()


def _score_item(
    item: dict[str, Any],
    message_text: str,
    message_terms: set[str],
    query_text: str,
    query_terms: set[str],
) -> int:
    score = 0
    topic = str(item.get("topic", "")).replace("_", " ").lower()
    content = str(item.get("content", "")).lower()
    hint = str(item.get("safe_response_hint", "")).lower()
    keywords = [str(keyword).lower() for keyword in item.get("keywords", []) if keyword]

    for keyword in keywords:
        if keyword in message_text:
            score += 9 if " " in keyword else 7
        if keyword in query_text:
            score += 5 if " " in keyword else 3

    topic_terms = _terms(topic)
    score += 10 * len(topic_terms & message_terms)
    score += 2 * len(topic_terms & query_terms)

    body_terms = _terms(f"{content} {hint}")
    score += min(len(body_terms & query_terms), 4)

    if item.get("topic") == "safety" and _contains_any(
        query_text,
        ["medication", "medicine", "chest pain", "symptoms", "emergency", "diagnosis"],
    ):
        score += 8

    return score


def _public_item(item: dict[str, Any], score: int) -> dict[str, Any]:
    content = str(item.get("content", ""))[:MAX_SNIPPET_LENGTH]
    hint = str(item.get("safe_response_hint", ""))[:MAX_SNIPPET_LENGTH]
    return {
        "id": item.get("id"),
        "kind": "curated",
        "topic": item.get("topic"),
        "source_name": item.get("source_name"),
        "source_url": item.get("source_url"),
        "content": content,
        "safe_response_hint": hint,
        "score": score,
    }


def _terms(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]+", text.lower())
        if len(token) > 2 and token not in STOP_WORDS
    }


def _contains_any(text: str, terms: list[str]) -> bool:
    return any(term in text for term in terms)


def _looks_app_related(page_context: dict[str, Any]) -> bool:
    return bool(page_context.get("page") and page_context.get("page") != "unknown")
