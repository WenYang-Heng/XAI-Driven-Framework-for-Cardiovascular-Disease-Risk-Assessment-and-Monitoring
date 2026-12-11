import json
import os
import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from app.models import ChatbotHistoryMessage
from app.services import chatbot_ai_service, chatbot_fallback_service, chatbot_rag_service
from app.services.chatbot_citations import check_citations


MAX_HISTORY_MESSAGES = 6
OUT_OF_SCOPE_RESPONSE = chatbot_fallback_service.out_of_scope_reply()

ALLOWED_TERMS = {
    "risk",
    "risk score",
    "risk category",
    "assessment",
    "action plan",
    "action item",
    "reminder",
    "blood pressure",
    "cholesterol",
    "blood sugar",
    "activity",
    "exercise",
    "walking",
    "diet",
    "salt",
    "smoking",
    "nicotine",
    "sleep",
    "confidence",
    "confidence level",
    "missing",
    "missing input",
    "cvd",
    "heart",
    "heart health",
    "dashboard",
    "result",
    "what should i do",
    "next step",
    "medication",
    "medicine",
    "chest pain",
    "shortness of breath",
    "faint",
    "diabetes",
}


@dataclass
class PreparedTurn:
    message: str
    context: dict[str, Any]
    history: list[ChatbotHistoryMessage]
    suggested_questions: list[str]
    retrieved_knowledge: list[dict[str, Any]]
    in_scope: bool
    started_at: float


async def generate_chatbot_message(
    message: str,
    page_context: dict[str, Any],
    conversation_history: list[ChatbotHistoryMessage],
) -> dict[str, Any]:
    turn = _prepare_turn(message, page_context, conversation_history)
    if not turn.in_scope:
        return _out_of_scope(turn)

    try:
        _log(f"using model={chatbot_ai_service.chatbot_model()}")
        result = chatbot_ai_service.generate_ai_reply(
            message=turn.message,
            page_context=turn.context,
            conversation_history=turn.history,
            suggested_questions=turn.suggested_questions,
            retrieved_knowledge=turn.retrieved_knowledge,
        )
        reply = result["reply"] or _fallback_reply(turn)
        _log(
            "openai_success "
            f"latency_ms={result.get('latency_ms')} "
            f"input_tokens={result.get('input_tokens')} "
            f"output_tokens={result.get('output_tokens')}"
        )
    except Exception as error:
        _log(f"fallback_used reason={_safe_reason(error)}")
        reply = _fallback_reply(turn)

    return _finish(turn, reply)


def stream_chatbot_events(
    message: str,
    page_context: dict[str, Any],
    conversation_history: list[ChatbotHistoryMessage],
) -> Iterator[str]:
    """Server-sent events for one reply: `delta` events with text as it is written, then one `done` event
    carrying the final reply (citations checked), suggested questions and sources. The client replaces the
    streamed text with the `done` reply. A plain generator: Starlette runs it in a worker thread."""
    try:
        turn = _prepare_turn(message, page_context, conversation_history)
    except Exception as error:  # retrieval never raises, but never leave the client hanging
        _log(f"stream_prepare_failed reason={_safe_reason(error)}")
        yield _sse("error", {"detail": "Unable to generate chatbot reply."})
        return

    if not turn.in_scope:
        yield _sse("done", _out_of_scope(turn))
        return

    pieces: list[str] = []
    try:
        _log(f"using model={chatbot_ai_service.chatbot_model()} stream=true")
        for delta in chatbot_ai_service.stream_ai_reply(
            message=turn.message,
            page_context=turn.context,
            conversation_history=turn.history,
            suggested_questions=turn.suggested_questions,
            retrieved_knowledge=turn.retrieved_knowledge,
        ):
            pieces.append(delta)
            yield _sse("delta", {"text": delta})
        reply = "".join(pieces).strip() or _fallback_reply(turn)
        _log(f"openai_stream_success latency_ms={int((time.perf_counter() - turn.started_at) * 1000)}")
    except Exception as error:
        _log(f"fallback_used reason={_safe_reason(error)} streamed_chars={sum(len(piece) for piece in pieces)}")
        reply = _fallback_reply(turn)

    yield _sse("done", _finish(turn, reply))


def _prepare_turn(
    message: str,
    page_context: dict[str, Any],
    conversation_history: list[ChatbotHistoryMessage],
) -> PreparedTurn:
    started_at = time.perf_counter()
    context = _compact_page_context(page_context or {"page": "unknown"})
    history = conversation_history[-MAX_HISTORY_MESSAGES:]
    suggested_questions = _contextual_suggested_questions(context)
    previous_user_message = next((item.content for item in reversed(history) if item.role == "user"), None)
    retrieved_knowledge = chatbot_rag_service.retrieve_knowledge(
        message,
        context,
        previous_user_message=previous_user_message,
    )

    _log(
        f"request received page={context.get('page', 'unknown')} history={len(history)} "
        f"message_length={len(message.strip())}"
    )
    hit_labels = ",".join(
        f"{item.get('source_id')}:p{item.get('page')}" if item.get("kind") == "guideline" else str(item.get("topic"))
        for item in retrieved_knowledge
    )
    _log(f"rag hits={len(retrieved_knowledge)} sources={hit_labels}")

    in_scope = _is_in_scope(message, suggested_questions, history, retrieved_knowledge)
    return PreparedTurn(
        message=message.strip(),
        context=context,
        history=history,
        suggested_questions=suggested_questions,
        retrieved_knowledge=retrieved_knowledge,
        in_scope=in_scope,
        started_at=started_at,
    )


def _out_of_scope(turn: PreparedTurn) -> dict[str, Any]:
    latency_ms = int((time.perf_counter() - turn.started_at) * 1000)
    _log(f"scope_blocked latency_ms={latency_ms}")
    return {"reply": OUT_OF_SCOPE_RESPONSE, "suggested_questions": turn.suggested_questions, "sources": []}


def _fallback_reply(turn: PreparedTurn) -> str:
    return chatbot_fallback_service.generate_fallback_reply(turn.message, turn.context, turn.retrieved_knowledge)


def _finish(turn: PreparedTurn, reply: str) -> dict[str, Any]:
    checked_reply, sources = check_citations(reply, turn.retrieved_knowledge)
    suggested_questions = _next_suggested_questions(checked_reply, turn.suggested_questions, turn.context)
    if checked_reply != reply.strip():
        _log("citations_corrected")
    return {"reply": checked_reply, "suggested_questions": suggested_questions, "sources": sources}


def _sse(event: str, payload: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _compact_page_context(page_context: dict[str, Any]) -> dict[str, Any]:
    page = page_context.get("page", "unknown")
    compact: dict[str, Any] = {"page": page}

    for key in [
        "risk_score",
        "risk_category",
        "confidence_level",
        "latest_risk_score",
        "latest_risk_category",
        "unknown_allowed",
        "current_step",
        "pending_action_items_count",
        "assessment_id",
    ]:
        if key in page_context:
            compact[key] = page_context[key]

    for key in ["top_factors", "missing_inputs", "available_inputs"]:
        value = page_context.get(key)
        if isinstance(value, list):
            compact[key] = value[:5]

    action_items = page_context.get("action_items")
    if isinstance(action_items, list):
        compact["action_items"] = [
            {
                "title": item.get("title"),
                "factor": item.get("factor"),
                "priority": item.get("priority"),
            }
            for item in action_items[:3]
            if isinstance(item, dict)
        ]

    reminders = page_context.get("reminders")
    if isinstance(reminders, list):
        compact["reminders"] = [
            {
                "title": item.get("title"),
                "status": item.get("status"),
                "reminder_time": item.get("reminder_time"),
            }
            for item in reminders[:3]
            if isinstance(item, dict)
        ]

    explanation = page_context.get("explanation")
    if isinstance(explanation, list):
        compact["explanation"] = explanation[:2]
    elif isinstance(explanation, str):
        compact["explanation"] = explanation[:240]

    return compact


def _is_in_scope(
    message: str,
    suggested_questions: list[str],
    conversation_history: list[ChatbotHistoryMessage],
    retrieved_knowledge: list[dict[str, Any]] | None = None,
) -> bool:
    lowered = message.strip().lower()
    if not lowered:
        return False
    if any(lowered == question.lower() for question in suggested_questions):
        return True
    if _is_contextual_follow_up(lowered, conversation_history):
        return True
    if any(term in lowered for term in ALLOWED_TERMS):
        return True
    # A close match in the CVD guidelines means the question is about heart health even without a listed keyword.
    return chatbot_rag_service.has_relevant_guideline(retrieved_knowledge)


def _is_contextual_follow_up(message: str, conversation_history: list[ChatbotHistoryMessage]) -> bool:
    follow_up_terms = {
        "yes",
        "yeah",
        "yep",
        "sure",
        "ok",
        "okay",
        "please",
        "go ahead",
        "tell me more",
        "more",
        "how",
        "why",
    }
    if message not in follow_up_terms:
        return False
    return any(item.role == "assistant" and item.content.strip() for item in conversation_history[-3:])


def _contextual_suggested_questions(page_context: dict[str, Any]) -> list[str]:
    questions = chatbot_fallback_service.guided_questions_for_context(page_context)
    top_factors = [str(item).lower() for item in page_context.get("top_factors", []) if item]
    missing_inputs = [str(item).lower() for item in page_context.get("missing_inputs", []) if item]
    risk_category = str(page_context.get("risk_category") or page_context.get("latest_risk_category") or "").lower()
    confidence_level = str(page_context.get("confidence_level") or "").lower()
    page = str(page_context.get("page", "unknown"))

    dynamic_questions: list[str] = []
    if risk_category == "high":
        dynamic_questions.extend(["What should I focus on first?", "How can I lower my risk safely?"])
    elif risk_category == "moderate":
        dynamic_questions.append("What changes would help most?")
    elif risk_category == "low":
        dynamic_questions.append("How can I keep my risk low?")

    if confidence_level in {"low", "medium"} or missing_inputs:
        dynamic_questions.append("What missing values should I add?")

    if _contains_any(top_factors, ["cholesterol"]):
        dynamic_questions.extend(["How can I improve my cholesterol?", "What fibre-rich foods can I try?"])
    if _contains_any(top_factors, ["activity", "exercise", "physical"]):
        dynamic_questions.extend(["How can I increase activity safely?", "What is a realistic walking goal?"])
    if _contains_any([*top_factors, *missing_inputs], ["blood pressure", "diastolic", "systolic"]):
        dynamic_questions.append("How do I track my blood pressure?")
    if page == "action_plan":
        dynamic_questions.append("How do I set a reminder for this?")

    return _unique_questions([*dynamic_questions, *questions])[:5]


def _next_suggested_questions(reply: str, current_questions: list[str], page_context: dict[str, Any]) -> list[str]:
    lowered = reply.lower()
    dynamic_questions: list[str] = []

    if "tips on what to do today" in lowered or "what to do today" in lowered:
        dynamic_questions.append("What should I do today?")
    if "keep up healthy habits" in lowered or "healthy habits" in lowered:
        dynamic_questions.append("How can I keep up healthy habits?")
    if "blood pressure" in lowered:
        dynamic_questions.append("How do I track my blood pressure?")
    elif "monitoring" in lowered or "monitor" in lowered:
        dynamic_questions.append("What should I monitor regularly?")
    if "physical activity" in lowered or "walking" in lowered:
        dynamic_questions.append("How can I start walking more?")
    if "cholesterol" in lowered:
        dynamic_questions.append("What foods help with cholesterol?")
    if "action plan" in lowered:
        dynamic_questions.append("How do I create an action plan?")
    if "reminder" in lowered:
        dynamic_questions.append("How do reminders work?")
    if "would you like" in lowered and not dynamic_questions:
        dynamic_questions.append("What is one simple next step?")

    merged = _unique_questions([*dynamic_questions, *_contextual_suggested_questions(page_context), *current_questions])

    return merged[:5]


def _contains_any(values: list[str], terms: list[str]) -> bool:
    return any(term in value for value in values for term in terms)


def _unique_questions(questions: list[str]) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for question in questions:
        key = question.lower()
        if key not in seen:
            merged.append(question)
            seen.add(key)
    return merged


def _development_logging_enabled() -> bool:
    value = (
        os.getenv("APP_ENV")
        or os.getenv("ENV")
        or os.getenv("FASTAPI_ENV")
        or os.getenv("NODE_ENV")
        or "development"
    ).lower()
    return value not in {"production", "prod"}


def _log(message: str) -> None:
    if _development_logging_enabled():
        print(f"[chatbot] {message}")


def _safe_reason(error: Exception) -> str:
    text = str(error) or error.__class__.__name__
    if "OPENAI_API_KEY" in text:
        return "missing_api_key"
    return text[:120].replace("\n", " ")
