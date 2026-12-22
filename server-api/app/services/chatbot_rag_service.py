"""Retrieval for the patient chatbot (and guideline lookups for action plans).

Guideline excerpts come from a prebuilt index (scripts/build_guideline_index.py). Retrieval is hybrid:
the query's embedding (one OpenAI call) and BM25 keyword scores are merged with reciprocal rank fusion,
so exact terms such as "LDL", "HbA1c" or "DASH" are found even when the embedding ranks them lower.
Near-duplicate excerpts are dropped so the few excerpts the model sees cover different points.

App-help snippets (app/knowledge/app_help.json, committed) explain how this app works and are matched
by keywords. Retrieval never raises: with no index or no API key it degrades to keyword search.
"""

import json
import math
import os
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.services.guideline_sources import SOURCES_BY_ID

APP_DIR = Path(__file__).resolve().parent.parent
APP_HELP_PATH = APP_DIR / "knowledge" / "app_help.json"
# Optional extra hand-curated snippets; app/data/ is gitignored, so the file may not exist.
KNOWLEDGE_PATH = APP_DIR / "data" / "chatbot_knowledge.json"
INDEX_DIR = APP_DIR / "knowledge" / "index"
MAX_SNIPPET_LENGTH = 600

DEFAULT_EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_TIMEOUT_SECONDS = 4.0
GUIDELINE_LIMIT = 4
# Cosine similarity below this is treated as "not about the question" (text-embedding-3-small scale).
MIN_GUIDELINE_SIMILARITY = 0.35
# A guideline match this strong also lets an otherwise unrecognised question through the scope check.
MIN_SCOPE_SIMILARITY = 0.42
# A top keyword match may keep an excerpt whose embedding similarity is slightly under the threshold.
LEXICAL_RESCUE_SIMILARITY = 0.28
LEXICAL_RESCUE_RANK = 5
# Candidates taken from each ranking before fusion, and the usual reciprocal-rank-fusion constant.
CANDIDATE_POOL = 30
RRF_K = 60
# Diversity: at most this many excerpts from one page, and skip excerpts that mostly repeat a chosen one.
MAX_PER_PAGE = 2
NEAR_DUPLICATE_OVERLAP = 0.6
# Keyword-only fallback (no embeddings): an excerpt must share this many query terms.
MIN_LEXICAL_OVERLAP = 3
FOLLOW_UP_MAX_WORDS = 6
FOLLOW_UP_OPENERS = ("and ", "what about", "how about", "also ", "but ", "then ", "what if", "is it", "does it", "is that")
MAX_CONTEXT_FACTORS = 3

STOP_WORDS = {
    "about", "after", "again", "also", "am", "an", "and", "any", "are", "as", "at", "be", "because", "been", "but",
    "by", "can", "could", "did", "do", "does", "doing", "for", "from", "get", "got", "had", "has", "have", "help",
    "how", "if", "in", "into", "is", "it", "its", "just", "like", "me", "more", "much", "my", "need", "no", "not",
    "of", "on", "or", "our", "should", "so", "some", "than", "that", "the", "their", "them", "then", "there",
    "these", "they", "this", "those", "to", "too", "up", "very", "was", "we", "were", "what", "when", "where",
    "which", "who", "why", "will", "with", "would", "you", "your",
}
# Words that carry no topic on their own ("What should I focus on first?"); such questions borrow the
# patient's top risk factors from the page context.
GENERIC_TERMS = {
    "advice", "best", "better", "change", "changes", "do", "doing", "first", "focus", "give", "good", "health",
    "healthy", "important", "improve", "keep", "lower", "main", "most", "next", "now", "plan", "practical",
    "priority", "reduce", "risk", "start", "step", "steps", "thing", "things", "tip", "tips", "today",
    "way", "ways", "work", "try", "lifestyle", "practical",
}
# Keyword ranks count half as much as embedding ranks in the fusion: the embedding is the better judge of
# meaning, BM25 mainly rescues exact terms the embedding under-ranks.
DENSE_WEIGHT = 1.0
LEXICAL_WEIGHT = 0.5
# This many top embedding matches are always kept, so keyword noise can never push out the best match.
DENSE_ANCHORS = 2


def embedding_model() -> str:
    return os.getenv("OPENAI_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)


# ---------------------------------------------------------------- public API


def retrieve_knowledge(
    message: str,
    page_context: dict[str, Any],
    limit: int = 3,
    previous_user_message: str | None = None,
    guidelines: bool = True,
    keywords: str = "",
) -> list[dict[str, Any]]:
    """Guideline excerpts (hybrid search) first, then app-help/curated snippets (keyword match). Never raises.
    `guidelines=False`: app help only, with no embedding call. `keywords`: more words for the keyword half of the search."""
    guideline_hits = retrieve_guidelines(message, previous_user_message, page_context=page_context, keywords=keywords) if guidelines else []
    return guideline_hits + _retrieve_curated(message, page_context, limit)


def retrieve_guidelines(
    message: str,
    previous_user_message: str | None = None,
    page_context: dict[str, Any] | None = None,
    source_ids: Iterable[str] | None = None,
    limit: int = GUIDELINE_LIMIT,
    keywords: str = "",
) -> list[dict[str, Any]]:
    index = _load_guideline_index()
    if index is None:
        return []
    queries = build_queries(message, previous_user_message, page_context)
    allowed = index.allowed(source_ids)

    try:
        query_matrix = _embed_queries(queries)  # one call, even with several sub-queries
    except Exception as error:  # no key, network or model mismatch: keyword search only
        _log(f"guideline_semantic_unavailable reason={type(error).__name__}")
        query_matrix = None

    rankings = []
    for row, query in enumerate(queries):
        dense = index.matrix @ query_matrix[row] if query_matrix is not None else None
        words = f"{query} {keywords}".strip()  # the embedding is of the question alone
        rankings.append(_rank(index, dense, index.bm25.scores(words), allowed, words))
    return _finalise(index, _interleave(rankings), limit, semantic=query_matrix is not None)


def search_guidelines(
    queries: dict[str, str],
    per_query: int = 2,
    source_ids: Iterable[str] | None = None,
    semantic: bool = True,
) -> dict[str, list[dict[str, Any]]]:
    """Top guideline excerpts for several labelled queries, embedded in one call. Never raises.
    `semantic=False`: keyword ranking only, with no embedding call.

    Returns {label: [excerpt, ...]}; labels with no relevant excerpt map to an empty list.
    """
    index = _load_guideline_index()
    if index is None or not queries:
        return {label: [] for label in queries}
    labels = list(queries)
    allowed = index.allowed(source_ids)

    try:
        query_matrix = _embed_queries([queries[label] for label in labels]) if semantic else None
    except Exception as error:
        _log(f"guideline_semantic_unavailable reason={type(error).__name__}")
        query_matrix = None

    results = {}
    for row, label in enumerate(labels):
        dense = index.matrix @ query_matrix[row] if query_matrix is not None else None
        ranking = _rank(index, dense, index.bm25.scores(queries[label]), allowed, queries[label])
        results[label] = _finalise(index, ranking, per_query, semantic=query_matrix is not None)
    return results


def corpus_texts(source_ids: Iterable[str] | None = None) -> list[str]:
    """Indexed guideline passages (plus hand-written table renderings), for corpus-wide checks."""
    from app.services.guideline_sources import GUIDELINE_SOURCES

    wanted = set(source_ids) if source_ids is not None else None
    index = _load_guideline_index()
    chunks = index.chunks if index else []
    texts = [str(chunk.get("text", "")) for chunk in chunks if wanted is None or chunk.get("source_id") in wanted]
    return texts + [
        text
        for source in GUIDELINE_SOURCES
        if wanted is None or source.id in wanted
        for _, _, text in source.table_passages
    ]


def has_relevant_guideline(retrieved_knowledge: list[dict[str, Any]]) -> bool:
    # Only cosine similarities are comparable to the threshold; keyword-only scores are BM25 values.
    return any(
        item.get("match") in {"semantic", "hybrid"} and float(item.get("score") or 0) >= MIN_SCOPE_SIMILARITY
        for item in retrieved_knowledge
    )


def build_query(
    message: str,
    previous_user_message: str | None = None,
    page_context: dict[str, Any] | None = None,
) -> str:
    """The main retrieval query: the message, plus the previous question for short follow-ups ("what about salt?")."""
    text = message.strip()
    if previous_user_message and (
        len(text.split()) <= FOLLOW_UP_MAX_WORDS or text.lower().startswith(FOLLOW_UP_OPENERS)
    ):
        return f"{previous_user_message.strip()}\n{text}"
    return text


def build_queries(
    message: str,
    previous_user_message: str | None = None,
    page_context: dict[str, Any] | None = None,
) -> list[str]:
    """Queries to search with. A question with no topic of its own ("What should I focus on first?") is
    searched once per top risk factor from the page context instead, so each factor gets its own excerpts."""
    query = build_query(message, previous_user_message, page_context)
    if _is_generic(query):
        factors = _context_factors(page_context or {})
        if factors:
            return [f"Practical lifestyle advice to improve {factor}" for factor in factors]
    return [query]


# ---------------------------------------------------------------- selection


def _rank(
    index: "GuidelineIndex",
    dense: Any,
    lexical: dict[int, float],
    allowed: set[int] | None,
    query: str,
) -> list[tuple[int, float]]:
    """Eligible chunks for one query, best first, as (chunk index, score). The score is the cosine
    similarity when embeddings are available, otherwise the BM25 score."""

    def permitted(i: int) -> bool:
        return allowed is None or i in allowed

    lexical_ranked = [i for i, _ in sorted(lexical.items(), key=lambda pair: -pair[1]) if permitted(i)]

    if dense is None:
        query_terms = set(_tokens(query))
        needed = min(MIN_LEXICAL_OVERLAP, max(2, len(query_terms)))
        return [(i, lexical[i]) for i in lexical_ranked if len(query_terms & index.bm25.doc_terms[i]) >= needed]

    dense_ranked = [int(i) for i in dense.argsort()[::-1] if permitted(int(i))][:CANDIDATE_POOL]
    lexical_top = lexical_ranked[:CANDIDATE_POOL]
    fused: dict[int, float] = defaultdict(float)
    for rank, i in enumerate(dense_ranked, start=1):
        fused[i] += DENSE_WEIGHT / (RRF_K + rank)
    for rank, i in enumerate(lexical_top, start=1):
        fused[i] += LEXICAL_WEIGHT / (RRF_K + rank)

    rescue = set(lexical_top[:LEXICAL_RESCUE_RANK])
    # The strongest semantic matches always stay; fusion fills the remaining slots.
    anchors = [i for i in dense_ranked[:DENSE_ANCHORS] if dense[i] >= MIN_GUIDELINE_SIMILARITY]
    rest = [
        i
        for i in sorted(fused, key=lambda i: -fused[i])
        if i not in anchors
        and (dense[i] >= MIN_GUIDELINE_SIMILARITY or (i in rescue and dense[i] >= LEXICAL_RESCUE_SIMILARITY))
    ]
    return [(i, float(dense[i])) for i in anchors + rest]


def _interleave(rankings: list[list[tuple[int, float]]]) -> list[tuple[int, float]]:
    """Round-robin merge of several rankings (one per sub-query), keeping each chunk's first appearance."""
    if len(rankings) == 1:
        return rankings[0]
    merged: list[tuple[int, float]] = []
    seen: set[int] = set()
    for position in range(max((len(ranking) for ranking in rankings), default=0)):
        for ranking in rankings:
            if position < len(ranking) and ranking[position][0] not in seen:
                merged.append(ranking[position])
                seen.add(ranking[position][0])
    return merged


def _finalise(index: "GuidelineIndex", ranking: list[tuple[int, float]], limit: int, semantic: bool) -> list[dict[str, Any]]:
    scores = dict(ranking)
    match = "hybrid" if semantic else "lexical"
    chosen = _diversify(index, [i for i, _ in ranking], limit)
    if semantic:
        # Fusion decides *which* excerpts make the cut (keyword matches can rescue one the embedding
        # under-ranked); the embedding decides their order, since it judges meaning better.
        chosen.sort(key=lambda i: -scores[i])
    return [_public_guideline(index.chunks[i], scores[i], match) for i in chosen]


def _diversify(index: "GuidelineIndex", ordered: list[int], limit: int) -> list[int]:
    chosen: list[int] = []
    per_page: Counter[tuple[Any, Any]] = Counter()
    for i in ordered:
        chunk = index.chunks[i]
        page_key = (chunk.get("source_id"), chunk.get("page"))
        if per_page[page_key] >= MAX_PER_PAGE:
            continue
        terms = index.bm25.doc_terms[i]
        if any(_overlap(terms, index.bm25.doc_terms[j]) >= NEAR_DUPLICATE_OVERLAP for j in chosen):
            continue
        chosen.append(i)
        per_page[page_key] += 1
        if len(chosen) >= limit:
            break
    return chosen


def _overlap(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


# ---------------------------------------------------------------- index


class BM25:
    """Okapi BM25 over the guideline chunks (section heading + text)."""

    K1 = 1.5
    B = 0.75

    def __init__(self, documents: list[str]):
        tokenised = [_tokens(document) for document in documents]
        self.doc_terms = [set(tokens) for tokens in tokenised]
        self.doc_lengths = [len(tokens) for tokens in tokenised]
        self.average_length = (sum(self.doc_lengths) / len(tokenised)) if tokenised else 0.0
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for doc_id, tokens in enumerate(tokenised):
            for term, count in Counter(tokens).items():
                self.postings[term].append((doc_id, count))
        total = len(tokenised)
        self.idf = {
            term: math.log(1 + (total - len(postings) + 0.5) / (len(postings) + 0.5))
            for term, postings in self.postings.items()
        }

    def scores(self, query: str) -> dict[int, float]:
        # Topic-free words ("tips", "improve", "risk") match almost everything; only topic words count here.
        result: dict[int, float] = defaultdict(float)
        for term in set(_tokens(query)) - GENERIC_TERMS:
            idf = self.idf.get(term)
            if idf is None:
                continue
            for doc_id, count in self.postings[term]:
                norm = self.K1 * (1 - self.B + self.B * self.doc_lengths[doc_id] / (self.average_length or 1))
                result[doc_id] += idf * count * (self.K1 + 1) / (count + norm)
        return dict(result)


@dataclass
class GuidelineIndex:
    chunks: list[dict[str, Any]]
    matrix: Any
    bm25: BM25

    def allowed(self, source_ids: Iterable[str] | None) -> set[int] | None:
        if source_ids is None:
            return None
        wanted = set(source_ids)
        return {i for i, chunk in enumerate(self.chunks) if chunk.get("source_id") in wanted}

    # Backwards compatible tuple-style access: (chunks, matrix) = index
    def __iter__(self):
        return iter((self.chunks, self.matrix))

    def __getitem__(self, position: int) -> Any:
        return (self.chunks, self.matrix)[position]


@lru_cache(maxsize=1)
def _load_guideline_index() -> GuidelineIndex | None:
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
    bm25 = BM25([f"{chunk.get('section', '')} {chunk.get('text', '')}" for chunk in chunks])
    _log(f"guideline_index_loaded chunks={len(chunks)}")
    return GuidelineIndex(chunks=chunks, matrix=matrix, bm25=bm25)


def _embed_query(query: str) -> Any:
    return _embed_queries([query])[0]


def _embed_queries(queries: list[str]) -> Any:
    import numpy as np
    from openai import OpenAI

    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError("OPENAI_API_KEY is not configured")
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"), timeout=EMBEDDING_TIMEOUT_SECONDS, max_retries=0)
    response = client.embeddings.create(model=embedding_model(), input=queries)
    matrix = np.asarray([item.embedding for item in response.data], dtype=np.float32)
    return matrix / np.linalg.norm(matrix, axis=1, keepdims=True)


def _public_guideline(chunk: dict[str, Any], score: float, match: str) -> dict[str, Any]:
    source = SOURCES_BY_ID.get(str(chunk.get("source_id")))
    return {
        "id": chunk.get("id"),
        "kind": "guideline",
        "source_id": chunk.get("source_id"),
        "match": match,
        "topic": chunk.get("section") or "",
        "section": display_section(chunk.get("section") or ""),
        "source_name": source.short_name if source else str(chunk.get("source_id")),
        "region": source.region if source else "",
        "page": chunk.get("page"),
        "content": chunk.get("text", ""),
        "score": round(score, 3),
    }


SECTION_DISPLAY_CHARS = 48
# Headings too vague to help a patient ("Others", "Recommendations") are not shown.
VAGUE_SECTIONS = {"others", "other", "recommendations", "recommendation", "introduction", "background", "key messages"}


def display_section(section: str) -> str:
    """Patient-facing section label: '8.1.2.7 Salt - Sodium and Potassium' -> 'Salt - Sodium and Potassium',
    'TABLE 1-B Staging ...' -> 'Staging ...', 'R ecommendations'/'Diabet es' (PDF spacing artefacts) re-joined."""
    text = re.sub(r"\s+", " ", section.strip())
    text = re.sub(r"^\d{1,2}(?:\.\d{1,2})*\.?\s+", "", text)
    text = re.sub(r"^(?:table|figure)\s+[\w.-]+\s+", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\b([A-Z]) ([a-z]{2,})", r"\1\2", text)
    text = re.sub(r"\b([A-Za-z]{3,}) (es|al|ic|ics|ion|ive|ate)\b", r"\1\2", text)
    if text.isupper():
        text = text.capitalize()
    if text.lower() in VAGUE_SECTIONS:
        return ""
    if len(text) > SECTION_DISPLAY_CHARS:
        text = text[:SECTION_DISPLAY_CHARS].rsplit(" ", 1)[0].rstrip(" -,:&") + "…"
    return text.rstrip(" -,:")


# ---------------------------------------------------------------- app help / curated snippets


def _retrieve_curated(
    message: str,
    page_context: dict[str, Any],
    limit: int,
) -> list[dict[str, Any]]:
    knowledge = _load_knowledge()
    if not knowledge:
        return []
    message_text = message.lower()
    message_terms = _terms(message_text)
    query_text = _build_query_text(message, page_context)
    query_terms = _terms(query_text)
    scored: list[tuple[int, dict[str, Any]]] = []

    for item in knowledge:
        score = _score_item(item, message_text, message_terms, query_text, query_terms)
        if score > 0:
            scored.append((score, item))

    if not scored and _looks_app_related(page_context):
        scored = [(1, item) for item in knowledge if item.get("topic") in {"heart_health_basics", "safety"}]

    scored.sort(key=lambda pair: (-pair[0], str(pair[1].get("id", ""))))
    return [_public_item(item, score) for score, item in scored[: max(limit, 0)]]


@lru_cache(maxsize=1)
def _load_knowledge() -> tuple[dict[str, Any], ...]:
    items: list[dict[str, Any]] = []
    for path in (APP_HELP_PATH, KNOWLEDGE_PATH):
        try:
            with path.open("r", encoding="utf-8") as file:
                data = json.load(file)
        except (OSError, ValueError):
            continue
        entries = data.get("items", []) if isinstance(data, dict) else data
        if isinstance(entries, list):
            items.extend(item for item in entries if isinstance(item, dict))
    return tuple(items)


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

    # Page-specific help ranks first on its own page.
    pages = item.get("pages")
    if isinstance(pages, list) and score > 0 and any(str(page) in query_text for page in pages):
        score += 2

    return score


def _public_item(item: dict[str, Any], score: int) -> dict[str, Any]:
    content = str(item.get("content", ""))[:MAX_SNIPPET_LENGTH]
    hint = str(item.get("safe_response_hint", ""))[:MAX_SNIPPET_LENGTH]
    return {
        "id": item.get("id"),
        "kind": str(item.get("kind") or "curated"),
        "topic": item.get("topic"),
        "source_name": item.get("source_name"),
        "source_url": item.get("source_url"),
        "content": content,
        "safe_response_hint": hint,
        "score": score,
    }


# ---------------------------------------------------------------- text helpers


def _tokens(text: str) -> list[str]:
    """Lower-case word tokens for BM25: stop words dropped, simple plural folding ("eggs" -> "egg")."""
    tokens = []
    for token in re.findall(r"[a-z0-9]+", text.lower()):
        if len(token) < 2 or token in STOP_WORDS:
            continue
        if len(token) > 3 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
            token = token[:-1]
        tokens.append(token)
    return tokens


def _terms(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]+", text.lower())
        if len(token) > 2 and token not in STOP_WORDS
    }


def _is_generic(message: str) -> bool:
    content = [token for token in _tokens(message) if token not in GENERIC_TERMS and len(token) > 2]
    return len(content) == 0


def _context_factors(page_context: dict[str, Any]) -> list[str]:
    factors = page_context.get("top_factors")
    if not isinstance(factors, list):
        return []
    return [str(item).strip() for item in factors if str(item).strip()][:MAX_CONTEXT_FACTORS]


def _contains_any(text: str, terms: list[str]) -> bool:
    return any(term in text for term in terms)


def _looks_app_related(page_context: dict[str, Any]) -> bool:
    return bool(page_context.get("page") and page_context.get("page") != "unknown")


def _log(message: str) -> None:
    print(f"[chatbot-rag] {message}", file=sys.stderr, flush=True)
