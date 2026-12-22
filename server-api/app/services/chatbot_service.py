import json
import os
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.models import (
    ChatbotHistoryMessage,
    ChatbotWhatIf,
    ChatbotWhatIfTurn,
    PatientAssessmentRequest,
    PatientSimulationRequest,
)
from app.services import (
    chatbot_ai_service,
    chatbot_emergency,
    chatbot_fallback_service,
    chatbot_rag_service,
    chatbot_what_if,
    chatbot_what_if_meaning,
    chatbot_what_if_view,
    score_card,
    simulation_safety,
    simulator,
    storage,
)
from app.services.auth import Actor
from app.services.chatbot_citations import check_citations
from app.services.chatbot_numbers import check_in_date, explanation_problem, first_unsupported_figure, may_be_a_figure, mentions_the_score
from app.services.chatbot_router import WHICH_FIRST, WHY, Route, is_bare_follow_up, is_small_talk, normalise, route, split_questions
from app.services.chatbot_what_if import ParsedWhatIf


MAX_HISTORY_MESSAGES = 6

# Extra search words so a what-if also finds the matching guideline advice.
WHAT_IF_TOPICS = {
    "smoking": "stopping smoking and cardiovascular risk",
    "weight": "weight loss and blood pressure",
    "blood_pressure": "blood pressure target and lifestyle",
    "cholesterol": "lowering cholesterol with diet",
    "glucose": "blood sugar and diabetes control",
    "activity": "physical activity 150 minutes a week",
    "salt": "salt intake less than 5 g a day",
    "diet": "healthy eating for blood pressure",
    "alcohol": "alcohol and blood pressure",
    "sleep": "sleep and heart health",
    "stress": "stress and heart health",
}
OUT_OF_SCOPE_RESPONSE = chatbot_fallback_service.out_of_scope_reply()
PREPARED_REPLIES = {
    "greeting": chatbot_fallback_service.GREETING_REPLY,
    "thanks": chatbot_fallback_service.THANKS_REPLY,
    "unclear": chatbot_fallback_service.UNCLEAR_REPLY,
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
    # Set on what-if turns (docs/chatbot-what-if.md): worked out before the single AI call.
    what_if: ChatbotWhatIf | None = None
    what_if_turn: ChatbotWhatIfTurn | None = None
    what_if_block: str | None = None
    # A symptom from long ago: answered as usual, plus fixed advice to tell a doctor.
    past_symptom: bool = False
    route: Route | None = None  # what kind of question it is; None on what-if turns
    # The whole reply, written by the app. No AI call.
    prepared: str | None = None
    # What the AI is asked, when it is not the patient's own words, and what the patient sees if the AI is unavailable.
    ai_message: str | None = None
    backup: str | None = None
    # Questions asked in the same message as a what-if, and whether they are about something else entirely.
    other_questions: list[str] = field(default_factory=list)
    other_out_of_scope: bool = False

    @property
    def needs_ai(self) -> bool:
        """Questions, refusals, unsafe scenarios and an unchanged score (the app gives the reason and a next step) are answered
        at once. The AI advises on a safe scenario that moves the score and on habits the score does not use, and answers
        a second question asked with it and everything the app has no prepared reply for."""
        if self.prepared is not None:
            return False
        if self.what_if_turn is None:
            return True
        if self.what_if is not None:
            if any(warning.severity == "danger" for warning in self.what_if.warnings):
                return False
            return self.what_if.change_direction != 0 or bool(self.what_if_turn.unscored or self.other_questions)
        return self.what_if_turn.status == "unscored"

    @property
    def streams(self) -> bool:
        """What-if replies are checked as a whole first, so they arrive in one piece."""
        return self.needs_ai and self.what_if_turn is None


@dataclass
class Baseline:
    """The signed-in patient's latest check-in, as what-if input, or why it can't be used."""

    request: PatientAssessmentRequest | None = None
    assessment_id: str | None = None
    assessed_at: str | None = None
    problem: str | None = None  # none | older_score | unusable_record | storage_unavailable


def emergency_payload(message: str) -> dict[str, Any]:
    """The whole reply to a possible emergency, the same for both endpoints. Needs no other service."""
    _log("emergency_escalated")
    return {
        "reply": chatbot_emergency.reply(message),
        "suggested_questions": [],
        "sources": [],
        "what_if": None,
        "what_if_turn": None,
        "urgent": True,
    }


async def generate_chatbot_message(
    message: str,
    page_context: dict[str, Any],
    conversation_history: list[ChatbotHistoryMessage],
    actor: Actor | None = None,
    what_if_levers: dict[str, Any] | None = None,
    from_chip: bool = False,
) -> dict[str, Any]:
    turn = await prepare_turn(message, page_context, conversation_history, actor, what_if_levers, from_chip)
    if not turn.in_scope:
        return _out_of_scope(turn)

    return _finish(turn, await run_in_threadpool(_ai_text, turn) if turn.needs_ai else None)


def _ai_arguments(turn: PreparedTurn) -> dict[str, Any]:
    return {
        "message": turn.ai_message or turn.message,
        "page_context": turn.context,
        "conversation_history": turn.history,
        "suggested_questions": turn.suggested_questions,
        "retrieved_knowledge": turn.retrieved_knowledge,
        "what_if_block": turn.what_if_block,
    }


def _ai_text(turn: PreparedTurn) -> str | None:
    """The AI's whole reply, or None when there is none or it failed a check (the prepared text is used)."""
    try:
        _log(f"using model={chatbot_ai_service.chatbot_model()}")
        result = chatbot_ai_service.generate_ai_reply(**_ai_arguments(turn))
        _log(
            "openai_success "
            f"latency_ms={result.get('latency_ms')} "
            f"input_tokens={result.get('input_tokens')} "
            f"output_tokens={result.get('output_tokens')}"
        )
        return _checked(turn, result["reply"])
    except Exception as error:
        _log(f"fallback_used reason={_safe_reason(error)}")
        return None


def _checked(turn: PreparedTurn, text: str | None) -> str | None:
    text = (text or "").strip()
    if not text:
        return None
    if turn.what_if_turn is not None:
        problem = explanation_problem(text, turn.what_if.change_direction if turn.what_if else None)
        if turn.what_if and mentions_the_score(text):
            problem = problem or "explains the score"
    else:
        problem = "unsupported figure" if first_unsupported_figure(text, _known_figures(turn)) else None
    if problem:
        _log(f"reply_refused reason={problem}")
        return None
    return text


def _known_figures(turn: PreparedTurn) -> str:
    """Everything the AI was given, as text: a risk figure in its reply has to come from here."""
    excerpts = " ".join(str(item.get("content", "")) for item in turn.retrieved_knowledge)
    conversation = " ".join(item.content for item in turn.history)
    return f"{json.dumps(turn.context, default=str)} {excerpts} {conversation} {turn.message}"


def stream_chatbot_events(turn: PreparedTurn) -> Iterator[str]:
    """Server-sent events for one prepared reply: `delta` events with text as it is written, then one `done`
    event carrying the final reply (citations checked), suggested questions, sources and any what-if card.
    What-if replies have no `delta`: they are checked as a whole and arrive in `done`.
    The turn (retrieval, what-if scoring) is prepared in the async route first, so this plain generator only
    streams the single AI call; Starlette runs it in a worker thread."""
    if not turn.in_scope:
        yield _sse("done", _out_of_scope(turn))
        return

    if not turn.streams:
        yield _sse("done", _finish(turn, _streamed_whole(turn) if turn.needs_ai else None))
        return

    known = _known_figures(turn)
    shown = sentence = waiting = ""
    reply: str | None = None
    try:
        _log(f"using model={chatbot_ai_service.chatbot_model()} stream=true")
        for delta in chatbot_ai_service.stream_ai_reply(**_ai_arguments(turn)):
            waiting += delta
            # Show text as it arrives, except a sentence that holds a figure: that one waits until it can be checked.
            *finished, sentence = SENTENCE_END.split(sentence + delta)
            if any(first_unsupported_figure(part, known) for part in finished):
                raise UnsupportedFigure
            if not may_be_a_figure(sentence):
                shown += waiting
                yield _sse("delta", {"text": waiting})
                waiting = ""
        if first_unsupported_figure(sentence, known):
            raise UnsupportedFigure
        if waiting:
            shown += waiting
            yield _sse("delta", {"text": waiting})
        reply = _checked(turn, shown)
        _log(f"openai_stream_success latency_ms={int((time.perf_counter() - turn.started_at) * 1000)}")
    except Exception as error:
        _log(f"fallback_used reason={_safe_reason(error)} streamed_chars={len(shown)}")
        reply = None

    yield _sse("done", _finish(turn, reply))


class UnsupportedFigure(Exception):
    """The AI gave the patient a risk figure that is not in anything it was shown."""


SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")


def _streamed_whole(turn: PreparedTurn) -> str | None:
    """A what-if explanation over the streaming call, collected and checked before any of it is sent."""
    try:
        return _checked(turn, "".join(chatbot_ai_service.stream_ai_reply(**_ai_arguments(turn))))
    except Exception as error:
        _log(f"fallback_used reason={_safe_reason(error)}")
        return None


async def prepare_turn(
    message: str,
    page_context: dict[str, Any],
    conversation_history: list[ChatbotHistoryMessage],
    actor: Actor | None = None,
    what_if_levers: dict[str, Any] | None = None,
    from_chip: bool = False,
) -> PreparedTurn:
    """Everything before the AI call. Raises chatbot_what_if.InvalidLevers for tampered follow-up levers."""
    context = _compact_page_context(page_context or {"page": "unknown"})
    turn = PreparedTurn(
        message=message.strip(),
        context=context,
        history=[],
        suggested_questions=_contextual_suggested_questions(context),
        retrieved_knowledge=[],
        in_scope=True,
        started_at=time.perf_counter(),
        past_symptom=chatbot_emergency.assess(message) == "past",
    )
    recent = conversation_history[-MAX_HISTORY_MESSAGES:]
    _log(f"request received page={context.get('page', 'unknown')} history={len(recent)} message_length={len(turn.message)}")

    # What-ifs need the signed-in patient's own score; signed out, the chatbot answers as it always has.
    parsed, other_questions = _read_what_if(turn.message, what_if_levers, from_chip) if actor else (None, [])
    if parsed is not None:
        await _prepare_what_if(turn, parsed, other_questions, actor)
    else:
        await _prepare_question(turn, recent, actor, what_if_levers)
    return turn


def _read_what_if(message: str, levers: dict[str, Any] | None, from_chip: bool) -> tuple[ParsedWhatIf | None, list[str]]:
    """The what-if in the message, and any other question asked with it ("..., and will I gain weight?"), which must not be read
    as part of the scenario. A mention of medicine keeps the message whole: that is refused as one."""
    if not from_chip and not chatbot_what_if_meaning.mentions_medicine(message):
        rest, others = split_questions(message)
        if others and rest:
            parsed = chatbot_what_if.parse(rest, previous_levers=levers)
            if parsed is not None:
                return parsed, others
    return chatbot_what_if.parse(message, previous_levers=levers, from_chip=from_chip), []


async def _prepare_what_if(turn: PreparedTurn, parsed: ParsedWhatIf, other_questions: list[str], actor: Actor) -> None:
    # The scenario the app worked out, with anything it merged from the last card, is the whole question: no earlier messages.
    # The page's score is left out too: the what-if starts from the saved check-in, and the AI writes no figures.
    turn.context = {key: value for key, value in turn.context.items() if key not in SCORE_KEYS}
    for question in other_questions:
        if route(question).intent == "out_of_scope":
            turn.other_out_of_scope = True
        else:
            turn.other_questions.append(question)
    card, what_if_turn = await _resolve_what_if(parsed, actor)
    turn.what_if, turn.what_if_turn = card, what_if_turn
    turn.what_if_block = chatbot_what_if_view.prompt_block(what_if_turn, card, bool(turn.other_questions))
    if card is not None:
        turn.ai_message = chatbot_what_if_view.advice_request(what_if_turn, card, turn.other_questions)
    _log(
        f"what_if status={what_if_turn.status} levers={','.join(sorted(parsed.levers)) or '-'} "
        f"best={int(parsed.best_achievable)} unscored={','.join(parsed.unscored) or '-'} other_questions={len(turn.other_questions)} "
        f"ms={int((time.perf_counter() - turn.started_at) * 1000)}"
    )
    if turn.needs_ai:  # a reply the app writes itself needs no guideline search
        topics = _topics([*parsed.levers, *parsed.unscored])
        await _retrieve(turn, f"{turn.message}\n{topics}" if topics else turn.message)


async def _prepare_question(turn: PreparedTurn, recent: list[ChatbotHistoryMessage], actor: Actor | None, levers: dict[str, Any] | None) -> None:
    """Anything but a what-if: sort it, answer what the app can answer, and collect only what the AI needs for the rest."""
    subject = _find_subject(recent, actor)
    last_reply = next((item.content for item in reversed(recent) if item.role == "assistant"), "")
    turn.route = found = route(turn.message, has_subject=subject is not None, asked=last_reply.rstrip().endswith("?"))
    _log(f"route intent={found.intent} search={int(found.search)} refers_back={int(found.refers_back)}")
    if found.intent == "out_of_scope":
        turn.in_scope = turn.past_symptom
        return
    if found.intent in PREPARED_REPLIES and not turn.past_symptom:
        turn.prepared = PREPARED_REPLIES[found.intent]
        return
    if found.intent == "assessment" and not found.search and turn.context.get("assessment_status") in {"none", "unavailable"}:
        turn.prepared = chatbot_fallback_service.no_result_reply(turn.context["assessment_status"])
        return

    if found.refers_back and subject is not None and subject.kind != "question":
        await _prepare_scenario_question(turn, subject, actor, levers)
        return
    query_before = None
    if found.refers_back and subject is not None:
        # Only the exchange it points back at: other topics in the chat are left out.
        turn.history = recent[subject.index :]
        query_before = subject.message
    search = found.search if found.intent != "follow_up" or subject is None else route(subject.message).search
    await _retrieve(turn, turn.message, query_before, guidelines=search)
    if found.intent == "follow_up" and subject is not None:
        turn.backup = _subject_backup(turn, subject)


@dataclass
class Subject:
    """The earlier question a follow-up is about."""

    kind: str  # question | scenario (a what-if with a card) | unanswered (a what-if without one)
    index: int
    message: str


def _find_subject(recent: list[ChatbotHistoryMessage], actor: Actor | None) -> Subject | None:
    """The latest question that stands on its own: "why?" after "give an example" is still about the question before both."""
    for index in range(len(recent) - 1, -1, -1):
        item = recent[index]
        if item.role != "user" or is_small_talk(item.content) or is_bare_follow_up(item.content):
            continue
        reply = next((later.content for later in recent[index + 1 :] if later.role == "assistant"), "")
        if reply.startswith(chatbot_fallback_service.CARD_OPENINGS):
            return Subject("scenario", index, item.content)
        if not reply or reply == OUT_OF_SCOPE_RESPONSE:
            return None
        parsed = chatbot_what_if.parse(item.content) if actor else None
        if parsed is not None and not (parsed.unscored and not parsed.levers and not parsed.clarify):
            return Subject("unanswered", index, item.content)
        return Subject("question", index, item.content)
    return None


async def _prepare_scenario_question(turn: PreparedTurn, subject: Subject, actor: Actor | None, levers: dict[str, Any] | None) -> None:
    """A question about the last what-if ("why?", "which one first?", "how do I get there?"). It is resolved from the changes the
    app scored, never from the earlier messages: those can describe other scenarios."""
    turn.context = {key: value for key, value in turn.context.items() if key not in SCORE_KEYS}
    if subject.kind == "unanswered":
        turn.prepared = chatbot_fallback_service.UNCLEAR_REPLY
        return
    if actor is None or levers is None:
        turn.prepared = chatbot_fallback_service.WHICH_SCENARIO_REPLY
        return
    levers = chatbot_what_if.validate_levers(levers)
    if not levers:  # the best achievable: every changeable factor that raises the score
        saved = await _latest_baseline(actor.id)
        levers = chatbot_what_if_view.score_line_levers(saved.request) if saved.request else {}
        if not levers:
            turn.prepared = chatbot_fallback_service.WHICH_SCENARIO_REPLY
            return

    text = normalise(turn.message)
    why, first = bool(WHY.search(text)) and is_bare_follow_up(text), bool(WHICH_FIRST.search(text))
    if why or first:
        card, status = await _resolve_what_if(ParsedWhatIf(levers=levers), actor)
        if card is None:
            turn.prepared = chatbot_fallback_service.what_if_reply(status.model_dump(), None)
        elif why:
            turn.prepared = chatbot_what_if_view.why_text(card)
        else:
            turn.prepared = f"{chatbot_what_if_view.which_first_text(card)}\n\n{chatbot_fallback_service.what_if_next_step(card.model_dump())}".strip()
        return
    about = ", ".join(chatbot_what_if_view.GOALS[lever] for lever in levers)
    turn.ai_message = f"{turn.message}\n(This is about: {about}. Give practical steps; do not mention the estimate or the score.)"
    turn.backup = chatbot_fallback_service.next_steps(list(levers))
    await _retrieve(turn, _topics(levers))


def _subject_backup(turn: PreparedTurn, subject: Subject) -> str | None:
    """For a follow-up when the AI is unavailable: the prepared answer to the question it is about ("why?" has no topic)."""
    if turn.message.strip(" .!").lower() in chatbot_fallback_service.FOLLOW_UP_CONFIRMATIONS:
        return None
    return chatbot_fallback_service.generate_fallback_reply(subject.message, turn.context, turn.retrieved_knowledge)


def _topics(keys: Any) -> str:
    return "; ".join(WHAT_IF_TOPICS[key] for key in keys if key in WHAT_IF_TOPICS)


async def _retrieve(turn: PreparedTurn, query: str, previous_user_message: str | None = None, guidelines: bool = True) -> None:
    """App help, plus a guideline search (at most one embedding request) when the question needs one."""
    turn.retrieved_knowledge = await run_in_threadpool(
        chatbot_rag_service.retrieve_knowledge, query, turn.context, previous_user_message=previous_user_message, guidelines=guidelines
    )
    hit_labels = ",".join(
        f"{item.get('source_id')}:p{item.get('page')}" if item.get("kind") == "guideline" else str(item.get("topic"))
        for item in turn.retrieved_knowledge
    )
    _log(f"rag hits={len(turn.retrieved_knowledge)} sources={hit_labels}")


async def _resolve_what_if(parsed: ParsedWhatIf, actor: Actor) -> tuple[ChatbotWhatIf | None, ChatbotWhatIfTurn]:
    """Score the what-if with the simulator (never any other formula) or say why there is no number."""
    explanations = list(parsed.explanations)

    def turn(status: str, **fields: Any) -> ChatbotWhatIfTurn:
        return ChatbotWhatIfTurn(
            status=status, unscored=list(parsed.unscored), salt_substitute=parsed.salt_substitute, explanations=explanations, **fields
        )

    saved = await _latest_baseline(actor.id)
    baseline, assessment_id = saved.request, saved.assessment_id
    clarify_chips = [
        chatbot_what_if_view.chip(item)
        for item in chatbot_what_if.clarification_chips(parsed.clarify, parsed.impossible, baseline)
    ]

    if not parsed.needs_score:
        if parsed.unchanged and not parsed.blocked:
            return None, turn("no_change", assessment_id=assessment_id, chips=chatbot_what_if_view.score_line_chips(baseline))
        if parsed.clarify or parsed.impossible or explanations:
            chips = clarify_chips or chatbot_what_if_view.score_line_chips(baseline)
            return None, turn("clarify", assessment_id=assessment_id, chips=chips[:5])
        # Only habits the score does not use: guidance, plus chips for changes that do affect the score.
        return None, turn("unscored", assessment_id=assessment_id, chips=chatbot_what_if_view.score_line_chips(baseline))

    if baseline is None or assessment_id is None:
        if saved.problem == "storage_unavailable":
            return None, turn("unavailable", notes=["storage_unavailable"])
        date = check_in_date(saved.assessed_at)
        when = f" on {date}" if date else ""
        if saved.problem == "older_score":
            explanations.append(
                f"Your last check-in{when} was scored by an older version of this score. The two use different rules, so I can't "
                "try changes on it. Please take the risk assessment again."
            )
        elif saved.problem == "unusable_record":
            explanations.append(f"Your last check-in{when} is missing values the score needs. Please take the risk assessment again.")
        return None, turn("no_assessment", notes=[saved.problem] if saved.problem != "none" else [])

    best_only = parsed.best_achievable
    # "10% lower" becomes the value it stands for, so the card and any follow-up show and build on that value.
    levers, unresolved = chatbot_what_if.resolve_relative({} if best_only else parsed.levers, baseline)
    build = chatbot_what_if.to_scenario(levers, baseline)
    unclear = [*unresolved, *build.clarify]
    clarify_chips += [chatbot_what_if_view.chip(item) for item in chatbot_what_if.clarification_chips(unclear, [], baseline)]
    if build.scenario is None and not best_only:
        if unclear or clarify_chips:
            return None, turn("clarify", assessment_id=assessment_id, chips=clarify_chips, notes=build.notes)
        return None, turn("no_change", assessment_id=assessment_id, notes=build.notes, chips=chatbot_what_if_view.score_line_chips(baseline))

    scenario = baseline if best_only or build.scenario is None else build.scenario
    request = PatientSimulationRequest(baseline=baseline, scenario=scenario)
    try:
        result = await simulator.simulate(request)
    except (simulator.ScoringUnavailable, simulator.ScoringRejected):
        return None, turn("unavailable", assessment_id=assessment_id)
    warnings = simulation_safety.assess_scenario(baseline, scenario, result)
    left_out = chatbot_what_if_meaning.left_out_text([item.lever for item in [*parsed.clarify, *unclear]])
    if left_out:
        explanations.append(left_out)
    not_entered = chatbot_what_if_view.missing_text(baseline)
    if not_entered:
        explanations.append(not_entered)

    card = chatbot_what_if_view.build_card(
        result, warnings, {key: levers[key] for key in build.applied}, assessment_id, build.notes, best_only,
        unchanged=chatbot_what_if_view.unchanged_reasons(result, baseline, scenario, best_only), assessed_at=saved.assessed_at,
        worse=chatbot_what_if_view.worse_changes(baseline, scenario),
    )
    chips = clarify_chips + chatbot_what_if_view.follow_up_chips(baseline, card)
    return card, turn("card", assessment_id=assessment_id, chips=chips[:5], notes=build.notes)


async def _latest_baseline(user_id: str) -> Baseline:
    """The patient's latest check-in as simulator input, if it was scored by the current card.

    Loaded for the signed-in user only, never from the request. A failed read is reported as such: "no assessment" would
    send a patient who has one back to the form.
    """
    try:
        history = await run_in_threadpool(storage.patient_assessment_history, user_id)
    except Exception as error:
        _log(f"assessment_history_unavailable reason={type(error).__name__}")
        return Baseline(problem="storage_unavailable")
    if not history:
        return Baseline(problem="none")
    latest = history[0]
    moment = latest.get("assessed_at") or latest.get("created_at")
    assessed_at = moment.isoformat() if hasattr(moment, "isoformat") else str(moment) if moment else None
    if score_card.card_version_of(latest) != score_card.CARD_VERSION:
        return Baseline(assessed_at=assessed_at, problem="older_score")
    fields = {key: latest.get(key) for key in PatientAssessmentRequest.model_fields if key != "user_id" and latest.get(key) is not None}
    sex = str(fields.get("sex", "")).lower()
    fields["sex"] = "male" if sex in {"male", "1", "m"} else "female"
    try:
        return Baseline(PatientAssessmentRequest(user_id=user_id, **fields), str(latest["assessment_id"]), assessed_at)
    except (ValidationError, KeyError):
        return Baseline(assessed_at=assessed_at, problem="unusable_record")


def _out_of_scope(turn: PreparedTurn) -> dict[str, Any]:
    latency_ms = int((time.perf_counter() - turn.started_at) * 1000)
    _log(f"scope_blocked latency_ms={latency_ms}")
    return {"reply": OUT_OF_SCOPE_RESPONSE, "suggested_questions": turn.suggested_questions, "sources": [], "urgent": False}


def _fallback_reply(turn: PreparedTurn) -> str:
    if turn.past_symptom:
        return ""  # _finish adds the fixed advice; the keyword replies would treat it as happening now
    if turn.prepared is not None:
        return turn.prepared
    if turn.backup:
        return turn.backup
    if turn.route and turn.route.intent in {"app_help", "appointment"}:
        known = chatbot_fallback_service.knowledge_reply(turn.retrieved_knowledge)
        if known:
            return known
    return chatbot_fallback_service.generate_fallback_reply(turn.message, turn.context, turn.retrieved_knowledge)


def _what_if_reply(turn: PreparedTurn, explanation: str) -> str:
    """The app's numbers, reasons and cautions, then the checked explanation (or the prepared next step)."""
    card = turn.what_if.model_dump() if turn.what_if else None
    if card is None and explanation:
        return explanation  # guideline advice on habits the score does not use; there is no number to state
    parts = [chatbot_fallback_service.what_if_reply(turn.what_if_turn.model_dump(), card)]
    if card is not None:
        parts.append(explanation or chatbot_fallback_service.what_if_next_step(card))
    if turn.other_questions and not explanation:
        parts.append(chatbot_fallback_service.OTHER_QUESTION_LEFT)
    if turn.other_out_of_scope:
        parts.append(chatbot_fallback_service.OTHER_QUESTION_OUT_OF_SCOPE)
    return "\n\n".join(part for part in parts if part)


def _finish(turn: PreparedTurn, ai_text: str | None) -> dict[str, Any]:
    """The reply payload. `ai_text` is the checked AI text, or None to use the prepared one."""
    reply = ai_text or ("" if turn.what_if_turn is not None else _fallback_reply(turn))
    checked_reply, sources = check_citations(reply, turn.retrieved_knowledge)
    if turn.what_if_turn is not None:
        # What-if turns suggest the chips (stack a change, clarify, or the score's own levers).
        chip_messages = [item.message for item in turn.what_if_turn.chips]
        suggested_questions = _unique_questions([*chip_messages, *turn.suggested_questions])[:5]
    else:
        suggested_questions = _next_suggested_questions(checked_reply, turn.suggested_questions, turn.context)
    if checked_reply != reply.strip():
        _log("citations_corrected")
    if turn.what_if_turn is not None:
        checked_reply = _what_if_reply(turn, checked_reply)
    if turn.past_symptom:
        checked_reply = f"{checked_reply}\n\n{chatbot_emergency.past_note(turn.message)}".strip()
    return {
        "reply": checked_reply,
        "suggested_questions": suggested_questions,
        "sources": sources,
        "what_if": turn.what_if.model_dump() if turn.what_if else None,
        "what_if_turn": turn.what_if_turn.model_dump() if turn.what_if_turn else None,
        "urgent": False,
    }


def _sse(event: str, payload: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


# What a page may say about the patient's result, and only when there is one: "none" (no check-in yet), "unavailable" and
# "loading" carry no score, so a number that slipped into the request can't be presented as the patient's.
SCORE_KEYS = {"risk_score", "risk_category", "latest_risk_score", "latest_risk_category", "confidence_level", "top_factors", "missing_inputs", "explanation"}
ASSESSMENT_STATES = {"current", "past", "none", "unavailable", "loading"}


def _compact_page_context(page_context: dict[str, Any]) -> dict[str, Any]:
    status = page_context.get("assessment_status")
    if status in {"none", "unavailable", "loading"}:
        page_context = {key: value for key, value in page_context.items() if key not in SCORE_KEYS}
    page = page_context.get("page", "unknown")
    compact: dict[str, Any] = {"page": page}
    if status in ASSESSMENT_STATES:
        compact["assessment_status"] = status
    if status in {"current", "past"} and (date := check_in_date(page_context.get("assessment_date"))):
        compact["assessment_date"] = date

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
