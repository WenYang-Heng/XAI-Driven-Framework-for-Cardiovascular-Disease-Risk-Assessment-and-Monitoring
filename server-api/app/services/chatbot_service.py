import json
import os
import re
import time
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.models import (
    ChatbotChip,
    ChatbotHistoryMessage,
    ChatbotWhatIf,
    ChatbotWhatIfTurn,
    PatientAssessmentRequest,
    PatientSimulationRequest,
)
from app.services import (
    ai_events,
    chatbot_ai_service,
    chatbot_conversation,
    chatbot_education,
    chatbot_emergency,
    chatbot_fallback_service,
    chatbot_lookups,
    chatbot_positions,
    chatbot_rag_service,
    chatbot_readings,
    chatbot_self_harm,
    chatbot_suggestions,
    chatbot_teaching,
    chatbot_what_if,
    chatbot_what_if_meaning,
    chatbot_what_if_view,
    patient_model,
    simulation_safety,
    simulator,
    storage,
    tehran_what_if,
)
from app.services.auth import Actor
from app.services.chatbot_citations import check_citations, support_citations
from app.services.chatbot_numbers import check_in_date, explanation_problem, first_unsupported_figure, may_be_a_figure, mentions_the_score
from app.services.chatbot_router import WHICH_FIRST, WHY, Route, asks_about_mine, asks_to_simplify, is_bare_follow_up, is_small_talk, normalise, route, split_parts, split_questions
from app.services.chatbot_records import Limits, Records, Unavailable, factors_of, is_current_score, moment_of, tehran_of
from app.services.chatbot_what_if import ParsedWhatIf
from app.services.openai_models import AICall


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
    # Everything the AI is told about this patient and page: built here for the question, never copied from the request.
    context: dict[str, Any]
    # What the page sent. Used for suggestions and to know which check-in is open; never sent to the AI.
    page: dict[str, Any]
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
    # The answer to the part of the message the app looked up itself; the AI answers the rest.
    lead: str | None = None
    records: Records | None = None
    # What the app would answer from the records by itself; the AI talks it through and this is the backup.
    record_text: str | None = None
    proposed: list[str] = field(default_factory=list)  # next questions the AI suggested, not checked yet
    written: int = 0  # how many it wrote, usable or not
    topic: str = ""  # the earlier question a follow-up is about: "is mine high?" names no subject itself
    after_scenario: list[str] | None = None  # next questions after one about a what-if
    explains: bool = False  # a general explanation: the limits still guard the reply, but it does not talk about them
    position: dict[str, Any] | None = None  # what the guidelines settle about this question: given to the AI, and the backup
    claimed_ldl: bool = False  # the reply was refused for saying how the patient's LDL is
    asked: list[str] = field(default_factory=list)  # what the patient has asked so far, this message included
    about: list[str] = field(default_factory=list)  # which records the question was about, for the links under the reply
    # Set when the reply may give the patient advice: checked before the reply is shown.
    limits: Limits | None = None
    # How the message was answered, for the admin counts.
    outcome: ai_events.Outcome = "prepared"
    reason: str | None = None
    ai_call: AICall = field(default_factory=AICall)

    @property
    def needs_ai(self) -> bool:
        """Questions, refusals, unsafe scenarios and an unchanged score (the app gives the reason and a next step) are answered
        at once. The AI advises on a safe scenario that moves the score and on habits the score does not use, and answers
        a second question asked with it and everything the app has no prepared reply for."""
        if self.prepared is not None or (self.limits is not None and self.limits.urgent):
            return False
        if self.what_if_turn is None:
            return True
        if self.what_if is not None:
            if any(warning.severity == "danger" for warning in self.what_if.warnings):
                return False
            return self.what_if.change_direction != 0 or bool(self.what_if_turn.unscored or self.other_questions)
        exercise_off = self.limits is not None and self.limits.exercise == "off"
        return self.what_if_turn.status == "unscored" and not (exercise_off and "activity" in self.what_if_turn.unscored)

    @property
    def streams(self) -> bool:
        """What-if replies are checked as a whole first, so they arrive in one piece. Everything else is checked as it is written
        (`_safe_pieces`), the patient's limits included."""
        return self.needs_ai and self.what_if_turn is None


@dataclass
class Baseline:
    """The signed-in patient's latest check-in, as what-if input, or why it can't be used."""

    request: PatientAssessmentRequest | None = None
    assessment_id: str | None = None
    assessed_at: str | None = None
    problem: str | None = None  # none | older_score | unusable_record | storage_unavailable


def safety_payload(message: str) -> dict[str, Any] | None:
    """The whole reply when safety comes before anything else in the message, the same for both endpoints, or None. In order:
    possible emergency symptoms, suicide or self-harm, then a very high blood pressure reported now. Needs no sign-in, record or AI."""
    self_harm = chatbot_self_harm.found(message)
    if chatbot_emergency.assess(message) == "emergency":
        _log("emergency_escalated")
        text = chatbot_emergency.reply(message)
        return _fixed_payload(f"{text}\n\n{chatbot_self_harm.support_note(message)}" if self_harm else text, urgent=True)
    reading = chatbot_readings.reply(message)
    if self_harm:
        _log("support_escalated")
        text = chatbot_self_harm.reply(message)
        return _fixed_payload(f"{text}\n\n{reading[0]}" if reading else text, urgent=True)
    if reading:
        text, urgent = reading
        _log(f"high_reading urgent={int(urgent)}")
        if chatbot_emergency.assess(message) == "past":
            text += f"\n\n{chatbot_emergency.past_note(message)}"
        return _fixed_payload(text, urgent)
    return None


def _fixed_payload(text: str, urgent: bool) -> dict[str, Any]:
    ai_events.record("chatbot", "emergency" if urgent else "prepared")
    return {
        "reply": text,
        "suggested_questions": [],
        "sources": [],
        "what_if": None,
        "what_if_turn": None,
        "urgent": urgent,
        "show_actions": False,
        "actions": [],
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

    return await run_in_threadpool(lambda: _finish(turn, _ai_text(turn) if turn.needs_ai else None))


def _ai_arguments(turn: PreparedTurn) -> dict[str, Any]:
    return {
        "message": turn.ai_message or turn.message,
        "page_context": turn.context,
        "conversation_history": turn.history,
        "retrieved_knowledge": turn.retrieved_knowledge,
        "what_if_block": turn.what_if_block,
        "call": turn.ai_call,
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
        text = _take_proposals(turn, result["reply"])
        return _checked(turn, text)
    except Exception as error:
        _ai_failed(turn, error)
        return None


def _take_proposals(turn: PreparedTurn, text: str) -> str:
    """The reply without its hidden line; the questions in it are kept to be checked."""
    reply, turn.proposed = chatbot_suggestions.split(text)
    turn.written = chatbot_suggestions.written(text)
    return reply


def _ai_failed(turn: PreparedTurn, error: Exception, note: str = "") -> None:
    _log(f"fallback_used reason={_safe_reason(error)}{note}")
    if isinstance(error, UnsupportedFigure):
        turn.outcome, turn.reason = "blocked", "risk_figure"
    elif isinstance(error, UnsupportedClaim):
        turn.outcome, turn.reason = "blocked", "ldl_claim"
    elif isinstance(error, BreaksALimit):
        turn.outcome, turn.reason = "blocked", _limit_code(str(error))
    else:
        turn.outcome, turn.reason = "unavailable", ai_events.failure_reason(error)


def _limit_code(problem: str) -> str:
    return "food_to_avoid" if problem == "food to avoid" else "exercise_limit"


def _count(turn: PreparedTurn) -> None:
    ai_events.record("chatbot", turn.outcome, turn.reason, chatbot_ai_service.chatbot_model() if turn.needs_ai else None, turn.ai_call)


def _checked(turn: PreparedTurn, text: str | None) -> str | None:
    text = (text or "").strip()
    if not text:
        turn.outcome, turn.reason = "unavailable", "empty"
        return None
    code = "risk_figure"
    if turn.what_if_turn is not None:
        code = "score_explanation"
        problem = explanation_problem(text, turn.what_if.change_direction if turn.what_if else None)
        if turn.what_if and mentions_the_score(text):
            problem = problem or "explains the score"
    else:
        problem = "unsupported figure" if _wrong_number(turn, text, _known_figures(turn)) else None
    if chatbot_teaching.invents_ldl(text):
        turn.claimed_ldl = True
        if not problem:
            problem, code = "states an LDL or HDL the app does not have", "ldl_claim"
    if not problem and turn.limits is not None and (problem := broken_limit(text, turn.limits)):
        code = _limit_code(problem)
    if problem:
        _log(f"reply_refused reason={problem}")
        turn.outcome, turn.reason = "blocked", code
        return None
    turn.outcome = "ai_answer"
    return text


def _wrong_number(turn: PreparedTurn, text: str, known: str) -> str | None:
    """Talking about the patient's records, every number has to be one the AI was given; otherwise only risk figures are checked."""
    return first_unsupported_figure(text, known) or (chatbot_conversation.number_not_given(text, known) if turn.record_text else None)


def _known_figures(turn: PreparedTurn) -> str:
    """Everything the AI was given, as text: a risk figure in its reply has to come from here."""
    excerpts = " ".join(f"{item.get('source_name', '')} {item.get('content', '')}" for item in turn.retrieved_knowledge)  # the year in "CPG 2017" is no made-up figure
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
    if turn.lead:
        yield _sse("delta", {"text": f"{turn.lead}\n\n"})
    shown = ""
    reply: str | None = None
    try:
        _log(f"using model={chatbot_ai_service.chatbot_model()} stream=true")
        tail: list[str] = []
        for piece in _safe_pieces(turn, chatbot_suggestions.hold_back(chatbot_ai_service.stream_ai_reply(**_ai_arguments(turn)), tail), known):
            shown += piece
            yield _sse("delta", {"text": piece})
        shown, loose = chatbot_suggestions.without_loose_line(shown)
        reply = _checked(turn, shown)
        _take_proposals(turn, "".join(tail) or loose)
        _log(f"openai_stream_success latency_ms={int((time.perf_counter() - turn.started_at) * 1000)}")
    except Exception as error:
        _ai_failed(turn, error, f" streamed_chars={len(shown)}")
        turn.claimed_ldl = isinstance(error, UnsupportedClaim)
        reply = None

    yield _sse("done", _finish(turn, reply))


def _safe_pieces(turn: PreparedTurn, deltas: Iterable[str], known: str) -> Iterator[str]:
    """The reply as it may be shown while it is written. However the AI cuts it up, what has been given out so far has passed the
    checks as it stands. Whole sentences go out once checked; the unfinished one goes along unless it could still become a figure
    or a statement about the patient's LDL, or goes against their limits. Raises when a check fails; what failed was never given out."""

    def check(text: str, sentences: list[str]) -> None:
        if any(_wrong_number(turn, sentence, known) for sentence in sentences):
            raise UnsupportedFigure
        if chatbot_teaching.invents_ldl(text):
            raise UnsupportedClaim
        if turn.limits is not None and (broken := broken_limit(text, turn.limits)):
            raise BreaksALimit(broken)

    text, given, whole = "", 0, 0  # `given`: how much was shown; `whole`: how much is in finished, checked sentences
    for delta in deltas:
        text += delta
        *finished, unfinished = SENTENCE_END.split(text[whole:])
        if finished:
            whole = len(text) - len(unfinished)
            check(text[:whole], finished)
        waits = (
            may_be_a_figure(unfinished) or (turn.record_text and re.search(r"\d", unfinished))
            or chatbot_teaching.may_become_a_claim(unfinished, text[:whole]) or chatbot_teaching.invents_ldl(text)
            or (turn.limits is not None and broken_limit(unfinished, turn.limits))
        )
        upto = whole if waits else len(text)
        if upto > given:
            yield text[given:upto]
            given = upto
    check(text, [text[whole:]])
    if len(text) > given:
        yield text[given:]


class BreaksALimit(Exception):
    """The AI advised something this patient's exercise or food limits rule out."""


class UnsupportedFigure(Exception):
    """The AI gave the patient a risk figure that is not in anything it was shown."""


class UnsupportedClaim(Exception):
    """The AI said how the patient's LDL, HDL or triglycerides are; the app has total cholesterol only."""


SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")


def _streamed_whole(turn: PreparedTurn) -> str | None:
    """A what-if explanation over the streaming call, collected and checked before any of it is sent."""
    try:
        text = _take_proposals(turn, "".join(chatbot_ai_service.stream_ai_reply(**_ai_arguments(turn))))
        return _checked(turn, text)
    except Exception as error:
        _ai_failed(turn, error)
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
        context={"page": context["page"]},
        page=page_context or {},
        history=[],
        suggested_questions=_contextual_suggested_questions(context),
        retrieved_knowledge=[],
        in_scope=True,
        started_at=time.perf_counter(),
        past_symptom=chatbot_emergency.assess(message) == "past",
    )
    recent = conversation_history[-MAX_HISTORY_MESSAGES:]
    turn.asked = [*(item.content for item in recent if item.role == "user"), turn.message]
    _log(f"request received page={context.get('page', 'unknown')} history={len(recent)} message_length={len(turn.message)}")

    if actor is not None and actor.role != "GENERAL_USER":
        actor = None  # clinicians and administrators have no patient records of their own here
    turn.records = Records(actor.id) if actor else None
    # What-ifs need the signed-in patient's own score; signed out, the chatbot gives general answers only.
    parsed, other_questions = _read_what_if(turn.message, what_if_levers, from_chip) if actor else (None, [])
    if parsed is not None and not parsed.levers and not from_chip and _WHAT_ABOUT.search(normalise(turn.message)):
        before = _find_subject(recent, actor)
        if before is not None and before.kind == "question":
            parsed = None  # "what about LDL?" after an explanation asks for the next one, not for a scenario
    if parsed is not None:
        await _prepare_what_if(turn, parsed, other_questions, actor)
    else:
        await _prepare_question(turn, recent, actor, what_if_levers)
    return turn


_WHAT_ABOUT = re.compile(r"^(?:and |so |but |ok(?:ay)? )?(?:what|how) about (?!if\b)(?:\w+ ?){1,3}[\s?.!]*$")


def _offer(parsed: ParsedWhatIf) -> ChatbotWhatIfTurn:
    """The patient stated a change without asking about it: say how it was read and ask, instead of guessing or passing it by."""
    words, question = chatbot_what_if.as_question(parsed.levers, parsed.glucose_mgdl if patient_model.uses_tehran() else None)
    left_out = chatbot_what_if_meaning.left_out_text([item.lever for item in parsed.clarify])
    return ChatbotWhatIfTurn(
        status="clarify",
        notes=["offer"],
        chips=[ChatbotChip(label="Yes, show me", message=question, from_chip=False), *chatbot_what_if_view.score_line_chips(None)],
        explanations=[
            f"Do you want to see what it would do to your estimate if you {words}?",
            *([left_out] if left_out else []),
            "If this has already happened, take a new check-in so your result uses it.",
            *parsed.explanations,
        ],
    )


def _read_what_if(message: str, levers: dict[str, Any] | None, from_chip: bool) -> tuple[ParsedWhatIf | None, list[str]]:
    """The what-if in the message, and any other question asked with it ("..., and will I gain weight?"), which must not be read
    as part of the scenario. A mention of medicine keeps the message whole: that is refused as one."""
    if not from_chip and not chatbot_what_if_meaning.mentions_medicine(message):
        rest, others = split_questions(message)
        if others and rest:
            parsed = chatbot_what_if.parse(rest, previous_levers=levers)
            if parsed is not None:
                return parsed, others
    parsed = chatbot_what_if.parse(message, previous_levers=levers, from_chip=from_chip)
    if parsed is None and not chatbot_what_if_meaning.changes_medicine(normalise(message)) and chatbot_lookups.find(message) is None:
        # A very high reading that is current was answered before this; one from the past is nothing to try out.
        parsed = None if chatbot_readings.mentions_high_reading(message) else chatbot_what_if.stated_change(message)
    return parsed, []


async def _prepare_what_if(turn: PreparedTurn, parsed: ParsedWhatIf, other_questions: list[str], actor: Actor) -> None:
    # The scenario the app worked out, with anything it merged from the last card, is the whole question: no earlier messages.
    for question in other_questions:
        if route(question).intent == "out_of_scope":
            turn.other_out_of_scope = True
        else:
            turn.other_questions.append(question)
    card, what_if_turn = (None, _offer(parsed)) if parsed.offered else await _resolve_what_if(parsed, actor)
    turn.what_if, turn.what_if_turn = card, what_if_turn
    if what_if_turn.status in {"card", "unscored"}:
        turn.limits = await _limits(turn)
        if turn.limits.exercise == "off" and "activity" in what_if_turn.unscored:
            turn.backup = chatbot_lookups.safety_text(turn.limits)
    turn.what_if_block = chatbot_what_if_view.prompt_block(what_if_turn, card, bool(turn.other_questions))
    if rules := limit_rules(turn.limits):
        turn.what_if_block += "\n- " + "\n- ".join(rules)
    if card is not None:
        turn.ai_message = chatbot_what_if_view.advice_request(what_if_turn, card, turn.other_questions)
    _log(
        f"what_if status={what_if_turn.status} levers={','.join(sorted(parsed.levers)) or '-'} "
        f"best={int(parsed.best_achievable)} unscored={','.join(parsed.unscored) or '-'} other_questions={len(turn.other_questions)} "
        f"ms={int((time.perf_counter() - turn.started_at) * 1000)}"
    )
    if turn.needs_ai:  # a reply the app writes itself needs no guideline search
        # Topics, not the patient's words: those can hold readings.
        topics = [_topics([*parsed.levers, *parsed.unscored]), *turn.other_questions]
        await _retrieve(turn, "\n".join(item for item in topics if item) or "lowering cardiovascular risk")


async def _prepare_question(turn: PreparedTurn, recent: list[ChatbotHistoryMessage], actor: Actor | None, levers: dict[str, Any] | None) -> None:
    """Anything but a what-if: sort it, answer what the app can answer, and collect only what the AI needs for the rest."""
    subject = _find_subject(recent, actor)
    last_reply = next((item.content for item in reversed(recent) if item.role == "assistant"), "")
    question = turn.message
    if asks_about_mine(question) and subject is not None and (named := _their_own(subject.message)):
        question = turn.ai_message = turn.topic = named  # "is mine high?" after an explanation of cholesterol
        subject = None
    turn.route = found = route(question, has_subject=subject is not None, asked=last_reply.rstrip().endswith("?"))
    if subject is not None and subject.kind == "scenario" and recent[-1].what_if_card and _WHY_IT_MOVED.search(normalise(question)):
        turn.route = found = Route("follow_up", search=True, refers_back=True)  # about the card in view, not earlier check-ins
    if found.refers_back and subject is not None:
        turn.topic = subject.message
    _log(f"route intent={found.intent} search={int(found.search)} refers_back={int(found.refers_back)}")
    if found.intent == "out_of_scope":
        turn.in_scope = turn.past_symptom
        return

    if chatbot_what_if_meaning.changes_medicine(normalise(question)):
        turn.prepared = chatbot_what_if_meaning.CHANGES_MEDICINE_TEXT
        return
    if subject is not None and subject.kind == "safety" and (found.refers_back or _YES.search(normalise(question))):
        turn.prepared = safety_payload(subject.message)["reply"]  # "why?", "what now?": the same advice still comes first
        return
    if actor is not None and subject is not None and subject.kind == "unanswered" and _YES.search(normalise(question)):
        stated = chatbot_what_if.stated_change(subject.message)
        if stated is not None and stated.offered:
            offered = chatbot_what_if.parse(chatbot_what_if.as_question(stated.levers)[1])
            offered.levers, offered.glucose_mgdl = stated.levers, stated.glucose_mgdl  # the question rounds cholesterol to mmol/L; what the patient typed is scored
            await _prepare_what_if(turn, offered, [], actor)
            return

    if patient_model.uses_tehran() and (fixed := chatbot_positions.about_the_form(question)):
        turn.prepared = fixed
        return

    # The AI sees the conversation as well; answers from records and what-if numbers are taken out of it.
    turn.history = chatbot_conversation.safe_history(recent, lambda text: safety_payload(text) is not None) if actor else recent
    if turn.records is not None and await _talk_it_through(turn, recent, subject):
        return
    looked_up, question = await _look_up(turn, question, subject if found.intent == "follow_up" else None)
    if looked_up and not question:
        turn.prepared = looked_up
        return
    if looked_up:
        turn.lead = looked_up
        turn.ai_message = question
        turn.route = found = route(question)
        subject = None

    if found.intent in PREPARED_REPLIES and not turn.past_symptom:
        turn.prepared = PREPARED_REPLIES[found.intent]
        return
    if found.refers_back and subject is not None and subject.kind in {"scenario", "unanswered"}:
        await _prepare_scenario_question(turn, subject, actor, levers)
        return
    if found.intent == "follow_up" and subject is not None and subject.kind == "lookup":
        # The answer before this one came from the patient's records, so it is never sent on.
        before = chatbot_lookups.find(subject.message)
        if before in _MEASUREMENTS:
            subject = Subject("question", subject.index, subject.message)  # "what does that mean?": explain that value
        elif before not in chatbot_lookups.MORE_AFTER:
            turn.prepared = chatbot_fallback_service.UNCLEAR_REPLY
            return
        else:
            turn.route = found = Route("assessment", search=True)
            turn.ai_message = "How can I lower my risk?"
            subject = None

    query_before = None
    about = found
    if found.refers_back and subject is not None and subject.kind == "question":
        query_before = subject.message
        if found.intent == "follow_up":
            about = route(subject.message)
    asked = f"{query_before or ''} {question}".strip()
    decides = about.search and about.intent in {"education", "assessment", "unknown"} and chatbot_positions.wants_a_decision(question)
    if decides:
        turn.position = chatbot_positions.find(question, query_before or "" if found.intent == "follow_up" else "")
    concept = _teaches(found, question, subject) or (decides and about.intent == "education" and not chatbot_positions.about_them(question))
    turn.explains = concept and not _WHAT_HELPS.search(normalise(question))
    if turn.position is not None:
        turn.context["settled_answer"] = chatbot_positions.for_ai(turn.position)
    if how := chatbot_positions.guidance(question, turn.position) if decides else chatbot_teaching.guidance(question, concept, found.intent == "follow_up"):
        turn.context["how_to_explain"] = how
    advice = decides or _may_give_advice(about, asked)  # a verdict is advice: the patient's limits hold for it too
    if turn.records is not None and advice:
        turn.limits = await _limits(turn)
        if turn.limits.urgent or (turn.limits.exercise == "off" and EXERCISE_WORDS.search(asked)):
            turn.prepared = chatbot_lookups.safety_text(turn.limits)
            return
    if turn.position is not None and not turn.past_symptom:
        # Word for word, without the AI: what a tester has read is what every patient sees.
        answer = _within_limits(chatbot_positions.reply(turn.position), turn.limits)
        if turn.limits is not None and turn.limits.exercise == "light" and EXERCISE_WORDS.search(asked):
            answer = f"{answer}\n\n{chatbot_lookups.safety_text(turn.limits)}"
        turn.prepared, turn.retrieved_knowledge = answer, chatbot_positions.excerpts(turn.position)
        return
    if turn.records is not None:
        if not concept:
            turn.context.update(await run_in_threadpool(_patient_context, turn.records, about, asked))
        rules = limit_rules(turn.limits)
        if decides and turn.limits is not None and turn.limits.exercise == "light" and chatbot_suggestions.subjects(asked) and not EXERCISE_WORDS.search(asked):
            rules = [rule for rule in rules if "exercise" not in rule]  # eggs or fruit: the AI would add a word on exercise; the reply is still checked
        if about.intent != "unknown" and not turn.explains and rules:
            turn.context["limits"] = rules
    query = turn.ai_message or turn.message
    if query_before and asks_to_simplify(question):
        query, query_before = query_before, None  # the same evidence again: "in simpler words" is no topic
    # A settled answer brings its own sources: a search would only add passages that are beside the point.
    await _retrieve(turn, query, query_before, guidelines=about.search and turn.position is None, keywords=chatbot_teaching.clinical_words(asked) if concept else "")
    if turn.position is not None:
        turn.retrieved_knowledge = [*chatbot_positions.excerpts(turn.position), *turn.retrieved_knowledge]
    elif turn.explains:
        named = question if chatbot_suggestions.subjects(question) else asked
        turn.retrieved_knowledge = [*chatbot_education.passages_for(named, chatbot_suggestions.subjects(named)), *turn.retrieved_knowledge]
    if found.intent == "follow_up" and subject is not None:
        turn.backup = _subject_backup(turn, subject)


# Lookups that show one saved value, which "what does that mean?" then asks about.
_MEASUREMENTS = {"my_reading", "my_lipid_part"}


def _teaches(found: Route, question: str, subject: "Subject | None") -> bool:
    """A general question about heart health, so nothing of the patient's belongs in the answer. A follow-up takes after the
    question it points back at, unless it asks about the patient's own value."""
    if found.intent not in {"education", "follow_up", "unknown"} or chatbot_teaching.about_their_own(question):
        return False
    if found.refers_back:
        return subject is not None and subject.kind == "question" and chatbot_teaching.is_concept(subject.message)
    return chatbot_teaching.is_concept(question)


def _their_own(message: str) -> str | None:
    """"Is my cholesterol high?", for "is mine high?" after a question about cholesterol. None when that names no single value."""
    if chatbot_teaching.about_lipid_part(message):
        return "Is my LDL high?"
    names = chatbot_lookups.asked_readings(message)
    return f"Is my {names[0].replace('_', ' ')} high?" if len(names) == 1 else None


async def _talk_it_through(turn: PreparedTurn, recent: list[ChatbotHistoryMessage], subject: "Subject | None") -> bool:
    """A question about the plan or the result that asks for more than the saved record: the AI answers it from the saved facts.
    False when the app answers it another way."""
    found, text = turn.route, normalise(turn.message)
    if found.intent in {"greeting", "thanks", "unclear", "out_of_scope"} or len(split_parts(turn.message)) > 1:
        return False
    name = _follow_up_lookup(text, subject) if found.intent == "follow_up" and subject is not None else chatbot_lookups.find(turn.message)
    if name is not None and found.intent != "follow_up" and not chatbot_conversation.talks(turn.message, name):
        return False
    if name is None and (_teaches(found, turn.message, subject) or (found.intent == "follow_up" and subject is not None and chatbot_lookups.find(subject.message) in _MEASUREMENTS)):
        return False  # an earlier question about their result or plan does not make this one personal
    topic = chatbot_conversation.topic_of(name)
    if name is None and found.intent == "action_plan" and chatbot_conversation.asks_about_the_plan(turn.message):
        topic, name = "plan", "plan"
    elif name is None and chatbot_conversation.asks_about_the_result(turn.message):
        topic, name = "risk", "why_risk"
    chooses = (
        name is None and topic is None and found.intent in {"education", "assessment", "unknown"}
        and chatbot_positions.compares(turn.message) and chatbot_positions.about_them(turn.message) and chatbot_positions.find(turn.message) is None
    )
    if chooses:  # "my cholesterol or my blood pressure?": what weighs most in their own estimate decides it
        topic, name = "risk", "why_risk"
    if name is None and found.intent not in {"reminder", "appointment", "app_help"} and (found.refers_back or found.intent == "unknown" or _PERSONAL.search(text)):
        # Nothing by name, but still on the subject: "that one is too hard for me".
        if subject is None or subject.kind in {"question", "lookup"}:
            topic = chatbot_conversation.recent_topic(recent)
    if topic is None:
        return False
    turn.limits = await _limits(turn)
    saved = await run_in_threadpool(chatbot_conversation.facts, topic, name, turn.records, turn.message, turn.page)
    if saved is None:
        return False
    asked = f"{subject.message if subject else ''} {turn.message}"
    if turn.limits.exercise == "off" and EXERCISE_WORDS.search(turn.message):
        turn.prepared = chatbot_lookups.safety_text(turn.limits)
        return True
    if name is not None or found.intent == "follow_up":
        turn.record_text = await run_in_threadpool(chatbot_lookups.answer, name or ("plan" if topic == "plan" else "why_risk"), turn.records, turn.page, asked)
    else:
        turn.record_text = await run_in_threadpool(chatbot_lookups.answer, "action_easier" if topic == "plan" else "why_risk", turn.records, turn.page, asked)
    if name == "plan" and re.search(r"\bwhy\b", text):
        turn.record_text = await run_in_threadpool(chatbot_lookups.plan_reasons, turn.records)
    turn.about = [topic]
    turn.context["patient"] = saved
    page = turn.context["page"]
    if (topic, page) in {("plan", "action_plan"), ("risk", "assessment_result")}:
        turn.context["already_on_their_screen"] = "all of this: do not list it again, talk about what it means for their question"
    if rules := limit_rules(turn.limits):
        turn.context["limits"] = rules
    if asks_to_simplify(turn.message):
        turn.context["how_to_explain"] = chatbot_teaching.guidance(turn.message, False, True)
    elif chooses:
        if first := chatbot_positions.first_to_change(turn.message, saved["raising_it_biggest_first"]):
            turn.record_text = f"{first}\n\n{turn.record_text}"
        turn.context["how_to_explain"] = chatbot_positions.guidance(turn.message, None)
    _log(f"conversation topic={topic} name={name or '-'} history={len(turn.history)}")
    # A question about the result is also one about heart disease: the guidelines are searched for the factors that raise it.
    labels = "; ".join(item["factor"] for item in saved.get("raising_it_biggest_first", []) if item["can_change"])
    query = f"{turn.message} {labels}".strip() if topic == "risk" else turn.message
    await _retrieve(turn, query, subject.message if subject and found.refers_back and subject.kind == "question" else None, guidelines=topic == "risk" or found.intent == "education")
    return True


async def _look_up(turn: PreparedTurn, message: str, subject: "Subject | None") -> tuple[str | None, str]:
    """(answer from the patient's records, what is left of the message). Two questions in one message are taken one by one."""
    if subject is not None:
        name = _follow_up_lookup(normalise(message), subject)
        names, rest = ([(name, message)] if name else []), []
    else:
        parts = split_parts(message)
        names = [(found, part) for part in parts if (found := chatbot_lookups.find(part))]
        rest = [part for part in parts if not chatbot_lookups.find(part)]
        if len(parts) > 1 and rest and names and all(route(part).intent == "unknown" for part in rest):
            names, rest = [(names[0][0], message)], []  # "..., please" and the like are not a second question
    if not names:
        return None, message
    if turn.records is None:
        # A question that also makes sense in general ("what should I focus on first?") still gets a general answer.
        if len(names) == 1 and not rest and names[0][0] in {"first_action", "exercise", "action_easier", "action_examples"}:
            return None, message
        return chatbot_lookups.SIGN_IN, " ".join(rest)
    answers = []
    for name, part in names:
        text = await run_in_threadpool(chatbot_lookups.answer, name, turn.records, turn.page, f"{subject.message if subject else ''} {part}")
        _log(f"lookup name={name} answered={int(text is not None)}")
        turn.about.append(name)
        if text is None:
            rest.append(part)
        elif text not in answers:
            answers.append(text)
    return "\n\n".join(answers) or None, " ".join(rest)


def _follow_up_lookup(text: str, subject: "Subject") -> str | None:
    """"why?" or "for example?" after an answer from the patient's records."""
    if subject.kind != "lookup":
        return None
    before = chatbot_lookups.find(subject.message) or ""
    if "example" in text:
        return chatbot_lookups.EXAMPLES_AFTER.get(before)
    if WHY.search(text):
        return chatbot_lookups.WHY_AFTER.get(before)
    return chatbot_lookups.MORE_AFTER.get(before)


# ---------- what the AI may be told, and may advise ----------

EXERCISE_WORDS = re.compile(r"\b(?:exercis\w*|walk(?:s|ing)?|jog\w*|run(?:s|ning)?|swim\w*|cycl(?:e|ing)|gym|workouts?|work ?out|yoga|tai chi|aerobics?|stretch(?:es|ing)?|strength training|(?:physical )?activity|active|steps a day|sports?|badminton|stairs)\b", re.IGNORECASE)
_HARD_EXERCISE = re.compile(r"\b(?:vigorous|high[- ]intensity|hiit|jog\w*|run(?:s|ning)?|sprint\w*|gym|heavy|weight ?lifting|strength training|brisk\w*|moderate[- ]intensity|competitive)\b", re.IGNORECASE)
_EXERCISE_CAUTION = re.compile(r"\b(?:not|avoid|until|unless|stop|doctor|clinician|healthcare)\b|n't\b", re.IGNORECASE)
_FOOD_CAUTION = re.compile(r"\b(?:not|avoid|instead of|less|limit|skip|cut (?:down|back)|without|fewer|doctor)\b|n't\b", re.IGNORECASE)
_PERSONAL = re.compile(r"\b(?:i|i'm|i've|me|my|myself|we|our)\b|^how (?:to|can|do|should)\b|\btips?\b|\badvice\b|\bideas?\b|\bexamples?\b|\bsuggest\w*\b|\brecommend\w*\b")


# Asks what to eat, do or avoid without saying "I": "what foods help with cholesterol?", "is walking good for the heart?".
_WHAT_HELPS = re.compile(
    rf"\bwhat (?:can|could|should) (?:people|anyone|someone|you|one|help)\b|\b(?:helps?|protect|prevent|good|bad|safe|best|better|goal)\b.*(?:{EXERCISE_WORDS.pattern})|(?:{EXERCISE_WORDS.pattern}).*\b(?:helps?|protect|prevent|good|bad|safe|best|better|goal)\b"
    r"|\b(?:foods?|meals?|plates?|diets?|eat\w*|drink\w*|fruits?|vegetables?)\b|\bhelps? (?:protect|prevent|lower|with)\b"
)


def limited(limits: Limits | None) -> bool:
    return limits is not None and (limits.exercise != "open" or bool(limits.foods_to_avoid))


def _may_give_advice(found: Route, asked: str) -> bool:
    """Whether the reply may tell this patient what to do. "What is BMI?" does not."""
    if found.intent in {"reminder", "appointment", "app_help"}:
        return False
    if found.search and _WHAT_HELPS.search(normalise(asked)):
        return True
    return found.intent == "action_plan" or (found.intent == "assessment" and found.search) or bool(_PERSONAL.search(normalise(asked)))


async def _limits(turn: PreparedTurn) -> Limits:
    return await run_in_threadpool(lambda: turn.records.limits)


def limit_rules(limits: Limits | None) -> list[str]:
    """The patient's limits as plain instructions for the AI, without the medical reason."""
    if limits is None:
        return []
    rules = []
    if limits.exercise == "off":
        rules.append("Do not suggest any exercise or physical activity.")
    elif limits.exercise == "light":
        rules.append("Suggest light activity only, and say to ask a doctor before new exercise.")
    if limits.foods_to_avoid:
        rules.append(f"Never suggest these foods: {', '.join(limits.foods_to_avoid)}.")
    return rules


def broken_limit(text: str, limits: Limits) -> str | None:
    """A sentence that advises something the patient's limits rule out. A warning about it ("avoid", "ask your doctor") is fine."""
    for sentence in SENTENCE_END.split(text):
        if not _EXERCISE_CAUTION.search(sentence):
            if limits.exercise == "off" and EXERCISE_WORDS.search(sentence):
                return "exercise is off"
            if limits.exercise == "light" and _HARD_EXERCISE.search(sentence):
                return "light activity only"
        if limits.foods_to_avoid and not _FOOD_CAUTION.search(sentence) and limits.blocked_food is not None and limits.blocked_food.search(sentence):
            return "food to avoid"
    return None


def _within_limits(text: str, limits: Limits | None) -> str:
    """Prepared text without the sentences this patient's limits rule out, plus the fixed note on exercise."""
    if not limited(limits):
        return text
    kept = [line for line in re.split(r"(?<=[.!?])\s+", text) if not broken_limit(line, limits)]
    return " ".join(kept).strip() or "I can't suggest something that fits your saved limits right now. Please ask your doctor what is right for you."


def _patient_context(records: Records, found: Route, asked: str) -> dict[str, Any]:
    """The saved facts this kind of question needs, and nothing else. General and unrelated questions get none."""
    try:
        latest = records.latest
        if latest is None or not is_current_score(latest):
            return {"patient": {"check_in": "none with the current score"}} if found.intent in {"assessment", "action_plan"} else {}
        date = check_in_date(moment_of(latest))
        tehran = tehran_of(latest)
        if found.intent == "assessment" and found.search:
            factors = [item["label"] for item in factors_of(latest) if item.get("changeable")]
            return {"patient": {"check_in": date, "risk_factors_they_can_change": factors[:4]}}
        if found.intent == "assessment" and tehran:
            known = {"check_in": date, "group": latest.get("risk_category"), "about_their_result": chatbot_lookups._explained(latest) or None}
            if latest.get("risk_score") is not None:
                known["estimated_risk"] = chatbot_what_if_view.percent_label(float(latest["risk_score"]) * 100)
            return {"patient": {key: value for key, value in known.items() if value}}
        if found.intent == "assessment":
            return {"patient": {
                "check_in": date, "estimated_risk": chatbot_what_if_view.percent_label(float(latest["risk_score"]) * 100),
                "group": latest.get("risk_category"), "confidence": latest.get("confidence_level"), "not_entered": list(latest.get("missing_inputs") or []),
            }}
        if found.intent == "action_plan" and records.plan is not None:
            # The doctor's own words stay in the app.
            items = [{"title": item["title"], "goal": chatbot_lookups.goal_text(item)} for item in chatbot_lookups.ranked_actions(records.plan, records.limits) if item.get("source") != "doctor"]
            return {"patient": {"saved_actions": items}}
        if found.intent == "action_plan":
            return {"patient": {"saved_actions": "none for the latest check-in"}}
        if found.intent == "education" and chatbot_teaching.about_their_own(asked):
            names = chatbot_lookups.asked_readings(asked) or (["cholesterol"] if chatbot_teaching.about_lipid_part(asked) else [])
            readings = {name: value for name in names if (value := chatbot_lookups.reading_text(name, latest))}
            if "cholesterol" in readings:
                readings["cholesterol"] += f" ({chatbot_teaching.TOTAL_AND_HDL if tehran else chatbot_teaching.TOTAL_ONLY})"
            return {"patient": {"check_in": date, **readings}} if readings else {}
    except Unavailable as error:
        return {"patient": {"unavailable": f"their saved {error.what} could not be loaded"}} if found.intent in {"assessment", "action_plan"} else {}
    return {}


_YES = re.compile(r"^(?:yes|yeah|yep|yup|ya|sure|ok(?:ay)?|please|go ahead|show me|yes,? (?:please|show me))[\s.!]*$")


# "Why did my estimate go down?", but not "... since my last check-in?".
_WHY_IT_MOVED = re.compile(
    r"^(?!.*\b(?:since|check-?ins?|last|previous|before)\b)\W*(?:why|how come)\b.*\b(?:risk|estimate|score|number|percentage)\b.*"
    r"\b(?:go|gone|went|drop(?:ped)?|fall|fell|decreased?|change[d]?|move[d]?|rise|rose|increased?|improved?|stay(?:ed)?)\b"
)


@dataclass
class Subject:
    """The earlier question a follow-up is about."""

    kind: str  # question | lookup (answered from the patient's records) | scenario (a what-if with a card) | unanswered (without one)
    # | safety (answered by `safety_payload`: self-harm, or a very high blood pressure)
    index: int
    message: str


def _find_subject(recent: list[ChatbotHistoryMessage], actor: Actor | None) -> Subject | None:
    """The latest question that stands on its own: "why?" after "give an example" is still about the question before both.
    A what-if card is a subject of its own: one made in the editor answers no message, whatever was asked before it."""
    for index in range(len(recent) - 1, -1, -1):
        item = recent[index]
        if item.role == "assistant" and item.what_if_card:
            before = recent[index - 1] if index else None
            return Subject("scenario", index, before.content if before is not None and before.role == "user" else "")
        if item.role == "user" and asks_about_mine(item.content):
            before = _find_subject(recent[:index], actor)
            if before is not None and (named := _their_own(before.message)):
                return Subject("lookup", index, named)
        if item.role != "user" or is_small_talk(item.content) or is_bare_follow_up(item.content):
            continue
        reply = next((later for later in recent[index + 1 :] if later.role == "assistant"), None)
        if reply is None or not reply.content or reply.content == OUT_OF_SCOPE_RESPONSE:
            return None
        if chatbot_self_harm.found(item.content) or chatbot_readings.current_high_reading(item.content):
            return Subject("safety", index, item.content)
        parsed = (chatbot_what_if.parse(item.content) or chatbot_what_if.stated_change(item.content)) if actor else None
        if parsed is not None and not (parsed.unscored and not parsed.levers and not parsed.clarify):
            return Subject("unanswered", index, item.content)
        if any(chatbot_lookups.find(part) for part in split_parts(item.content)):
            return Subject("lookup", index, item.content)
        return Subject("question", index, item.content)
    return None


async def _prepare_scenario_question(turn: PreparedTurn, subject: Subject, actor: Actor | None, levers: dict[str, Any] | None) -> None:
    """A question about the last what-if ("why?", "which one first?", "how do I get there?"). It is resolved from the changes the
    app scored, never from the earlier messages: those can describe other scenarios."""
    turn.history = []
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

    turn.after_scenario = chatbot_suggestions.after_a_scenario(len(levers), worth_reaching=True)
    text = normalise(turn.message)
    why, first = bool(WHY.search(text)) or asks_to_simplify(text), bool(WHICH_FIRST.search(text))
    if why or first:
        card, status = await _resolve_what_if(ParsedWhatIf(levers=levers), actor)
        worth_reaching = card is not None and card.change_direction < 0 and not any(warning.severity == "danger" for warning in card.warnings)
        turn.after_scenario = chatbot_suggestions.after_a_scenario(len(levers), worth_reaching)
        if card is None:
            turn.prepared = chatbot_fallback_service.what_if_reply(status.model_dump(), None)
        elif why:
            turn.prepared = chatbot_what_if_view.why_text(card)
        else:
            turn.prepared = f"{chatbot_what_if_view.which_first_text(card)}\n\n{chatbot_fallback_service.what_if_next_step(card.model_dump())}".strip()
        return
    turn.limits = await _limits(turn)
    if turn.limits.urgent:
        turn.prepared = chatbot_lookups.safety_text(turn.limits)
        return
    if rules := limit_rules(turn.limits):
        turn.context["limits"] = rules
    about = ", ".join(chatbot_what_if_view.GOALS[lever] for lever in levers)
    turn.ai_message = f"{turn.message}\n(This is about: {about}. Give practical steps; do not mention the estimate or the score.)"
    turn.backup = chatbot_fallback_service.next_steps(list(levers))
    await _retrieve(turn, _topics(levers))


def _subject_backup(turn: PreparedTurn, subject: Subject) -> str | None:
    """For a follow-up when the AI is unavailable: the prepared answer to the question it is about ("why?" has no topic)."""
    if turn.message.strip(" .!").lower() in chatbot_fallback_service.FOLLOW_UP_CONFIRMATIONS:
        return None
    return chatbot_fallback_service.generate_fallback_reply(subject.message, _search_context(turn), turn.retrieved_knowledge)


def _topics(keys: Any) -> str:
    return "; ".join(WHAT_IF_TOPICS[key] for key in keys if key in WHAT_IF_TOPICS)


def _search_context(turn: PreparedTurn) -> dict[str, Any]:
    """Page and changeable factors, for "what should I focus on first?" (one search per factor) and the prepared replies."""
    patient = turn.context.get("patient") or {}
    return {"page": turn.context.get("page", "unknown"), "top_factors": patient.get("risk_factors_they_can_change") or []}


async def _retrieve(turn: PreparedTurn, query: str, previous_user_message: str | None = None, guidelines: bool = True, keywords: str = "") -> None:
    """App help, plus a guideline search (at most one embedding request) when the question needs one."""
    turn.retrieved_knowledge = await run_in_threadpool(
        chatbot_rag_service.retrieve_knowledge, query, _search_context(turn), previous_user_message=previous_user_message, guidelines=guidelines, keywords=keywords
    )
    hit_labels = ",".join(
        f"{item.get('source_id')}:p{item.get('page')}" if item.get("kind") == "guideline" else str(item.get("topic"))
        for item in turn.retrieved_knowledge
    )
    _log(f"rag hits={len(turn.retrieved_knowledge)} sources={hit_labels}")


async def _resolve_what_if(parsed: ParsedWhatIf, actor: Actor) -> tuple[ChatbotWhatIf | None, ChatbotWhatIfTurn]:
    """Score the what-if with the simulator (never any other formula) or say why there is no number."""
    saved = await _latest_baseline(actor.id)
    baseline, assessment_id = saved.request, saved.assessment_id
    tehran = patient_model.uses_tehran()
    if tehran:
        parsed = tehran_what_if.adapt(parsed, baseline)
    explanations = list(parsed.explanations)

    def suggested(clarify: list[Any], impossible: list[str]) -> list[ChatbotChip]:
        items = chatbot_what_if.clarification_chips(clarify, impossible, baseline)
        return [chatbot_what_if_view.chip(item) for item in (tehran_what_if.usable(items) if tehran else items)]

    def turn(status: str, **fields: Any) -> ChatbotWhatIfTurn:
        return ChatbotWhatIfTurn(
            status=status, unscored=list(parsed.unscored), salt_substitute=parsed.salt_substitute, explanations=explanations, **fields
        )

    clarify_chips = suggested(parsed.clarify, parsed.impossible)
    if saved.problem in tehran_what_if.NO_PERCENTAGE and not (parsed.unscored and not parsed.needs_score):
        explanations[:] = [tehran_what_if.NO_PERCENTAGE[saved.problem]]
        return None, turn("no_change", notes=["no_percentage"])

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
    clarify_chips += suggested(unclear, [])
    if build.scenario is None and not best_only:
        if unclear or clarify_chips:
            return None, turn("clarify", assessment_id=assessment_id, chips=clarify_chips, notes=build.notes)
        return None, turn("no_change", assessment_id=assessment_id, notes=build.notes, chips=chatbot_what_if_view.score_line_chips(baseline))

    scenario = baseline if best_only or build.scenario is None else build.scenario
    request = PatientSimulationRequest(baseline=baseline, scenario=scenario)
    try:
        result = await simulator.simulate(request)
    except (simulator.ScoringUnavailable, simulator.ScoringRejected, simulator.NoPercentage):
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
    if not is_current_score(latest):
        return Baseline(assessed_at=assessed_at, problem="older_score")
    explained = tehran_of(latest)
    if explained is not None and not explained.get("score_applies", True):
        return Baseline(assessed_at=assessed_at, problem=tehran_what_if.why_no_percentage(explained))
    fields = {key: latest.get(key) for key in PatientAssessmentRequest.model_fields if key != "user_id" and latest.get(key) is not None}
    sex = str(fields.get("sex", "")).lower()
    fields["sex"] = "male" if sex in {"male", "1", "m"} else "female"
    if explained is not None:
        fields["risk_model"] = patient_model.in_use()
    try:
        return Baseline(PatientAssessmentRequest(user_id=user_id, **fields), str(latest["assessment_id"]), assessed_at)
    except (ValidationError, KeyError):
        return Baseline(assessed_at=assessed_at, problem="unusable_record")


def _out_of_scope(turn: PreparedTurn) -> dict[str, Any]:
    latency_ms = int((time.perf_counter() - turn.started_at) * 1000)
    _log(f"scope_blocked latency_ms={latency_ms}")
    ai_events.record("chatbot", "off_topic")
    return {"reply": OUT_OF_SCOPE_RESPONSE, "suggested_questions": _suggestions(turn, unrecognised=True), "sources": [], "urgent": False, "show_actions": False, "actions": []}


def _fallback_reply(turn: PreparedTurn) -> str:
    if turn.past_symptom:
        return ""  # _finish adds the fixed advice; the keyword replies would treat it as happening now
    if turn.prepared is not None:
        return turn.prepared
    if turn.limits is not None and turn.limits.urgent:
        return chatbot_lookups.safety_text(turn.limits) or ""
    if turn.position is not None:
        return chatbot_positions.reply(turn.position)
    if turn.claimed_ldl and not turn.record_text:
        return chatbot_fallback_service.ldl_not_known_reply()
    if turn.record_text or turn.backup:
        return turn.record_text or turn.backup or ""
    if turn.route and turn.route.intent in {"app_help", "appointment"}:
        known = chatbot_fallback_service.knowledge_reply(turn.retrieved_knowledge)
        if known:
            return known
    return chatbot_fallback_service.generate_fallback_reply(turn.ai_message or turn.message, _search_context(turn), turn.retrieved_knowledge)


def _what_if_reply(turn: PreparedTurn, explanation: str) -> str:
    """The app's numbers, reasons and cautions, then the checked explanation (or the prepared next step)."""
    card = turn.what_if.model_dump() if turn.what_if else None
    if card is None and explanation:
        return explanation  # guideline advice on habits the score does not use; there is no number to state
    parts = [chatbot_fallback_service.what_if_reply(turn.what_if_turn.model_dump(), card)]
    if turn.limits is not None and turn.limits.urgent:
        parts = [parts[0] if card is not None else "", chatbot_lookups.safety_text(turn.limits)]
    elif card is None and turn.backup:
        parts = [turn.backup]
    elif card is not None:
        parts.append(explanation or chatbot_fallback_service.what_if_next_step(card))
        if turn.limits is not None and turn.limits.reason == "very_high_blood_pressure":
            parts.append(chatbot_lookups.safety_text(turn.limits))
    if turn.other_questions and not explanation:
        parts.append(chatbot_fallback_service.OTHER_QUESTION_LEFT)
    if turn.other_out_of_scope:
        parts.append(chatbot_fallback_service.OTHER_QUESTION_OUT_OF_SCOPE)
    return "\n\n".join(part for part in parts if part)


def _finish(turn: PreparedTurn, ai_text: str | None) -> dict[str, Any]:
    """The reply payload. `ai_text` is the checked AI text, or None to use the prepared one."""
    _count(turn)
    reply = ai_text or ("" if turn.what_if_turn is not None else _fallback_reply(turn))
    if turn.what_if_turn is None and turn.prepared is None and turn.record_text is None and ai_text is None and not (turn.limits is not None and turn.limits.urgent):
        reply = _within_limits(reply, turn.limits)
    if ai_text is not None:
        reply, citations = support_citations(reply, turn.retrieved_knowledge)
        _log(f"citations kept={citations['kept']} trimmed={citations['trimmed']} removed={citations['removed']}")
    checked_reply, sources = check_citations(reply, turn.retrieved_knowledge)
    if checked_reply != reply.strip():
        _log("citations_corrected")
    if turn.what_if_turn is not None:
        checked_reply = _what_if_reply(turn, checked_reply)
    elif _needs_exercise_note(turn) and not (turn.record_text and ai_text is None and chatbot_lookups.safety_text(turn.limits) in checked_reply):
        checked_reply = f"{checked_reply}\n\n{chatbot_lookups.safety_text(turn.limits)}".strip()
    if turn.lead:
        checked_reply = f"{turn.lead}\n\n{checked_reply}".strip()
    # Small talk, or a question no rule or guideline recognised: links into the app would have nothing to do with it.
    general = turn.route is not None and (
        turn.route.intent in {"greeting", "thanks", "unclear"}
        or (turn.route.intent == "unknown" and not chatbot_rag_service.has_relevant_guideline(turn.retrieved_knowledge))
    )
    suggested_questions = _suggestions(turn, refused=turn.needs_ai and ai_text is None, unrecognised=general and turn.route.intent == "unknown", reply=ai_text or "")
    if turn.past_symptom:
        checked_reply = f"{checked_reply}\n\n{chatbot_emergency.past_note(turn.message)}".strip()
    return {
        "reply": checked_reply,
        "suggested_questions": suggested_questions,
        "sources": sources,
        "what_if": turn.what_if.model_dump() if turn.what_if else None,
        "what_if_turn": turn.what_if_turn.model_dump() if turn.what_if_turn else None,
        "urgent": False,
        "show_actions": not general,
        "actions": [] if general else _actions(turn),
    }


def _actions(turn: PreparedTurn) -> list[str]:
    """Links into the app that fit the question. Never chosen from words in the reply: "a doctor has not reviewed it" is no reason
    to offer a booking."""
    intent = turn.route.intent if turn.route else None
    about = {chatbot_conversation.topic_of(name) or name for name in turn.about}
    needs_doctor = turn.limits is not None and turn.limits.reason == "very_high_blood_pressure"
    found = []
    if intent == "appointment" or about & {"appointment", "my_doctor", "doctor", "exercise"} or needs_doctor or ("risk" in about and _in_high_group(turn)):
        if not _has_visit(turn):
            found.append("book_appointment")
    if about & {"plan", "today", "risk"} or (intent == "action_plan" and not about):
        found.append("open_action_plan")
    if "reminders" in about or (intent == "reminder" and not about):
        found.append("new_reminder")
    return found[:2]


def _in_high_group(turn: PreparedTurn) -> bool:
    try:
        return bool(turn.records and turn.records.latest and turn.records.latest.get("risk_category") == "high")
    except Unavailable:
        return False


def _has_visit(turn: PreparedTurn) -> bool:
    try:
        return bool(turn.records and turn.records.upcoming_appointments)
    except Unavailable:
        return False


def _needs_exercise_note(turn: PreparedTurn) -> bool:
    """Advice given while exercise is off says so. The other limits only shape what is suggested."""
    return not turn.explains and turn.prepared is None and turn.limits is not None and not turn.limits.urgent and turn.limits.exercise == "off" and turn.limits.reason != "not_checked"


# Offered after a question the app can't help with.
GENERAL_QUESTIONS = ["What does my risk score mean?", "Which action should I start with?", "What changes would help most?"]


def _sse(event: str, payload: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


# What a page may say about the patient's result, for the suggested questions only: "none" (no check-in yet), "unavailable" and
# "loading" carry no score. Answers and AI requests use the saved records instead (chatbot_records).
SCORE_KEYS = {"risk_category", "latest_risk_category", "confidence_level", "top_factors", "missing_inputs"}
ASSESSMENT_STATES = {"current", "past", "none", "unavailable", "loading"}


def _compact_page_context(page_context: dict[str, Any]) -> dict[str, Any]:
    status = page_context.get("assessment_status")
    compact: dict[str, Any] = {"page": str(page_context.get("page", "unknown"))[:40]}
    if status in ASSESSMENT_STATES:
        compact["assessment_status"] = status
    if status in {"none", "unavailable", "loading"}:
        return compact
    for key in SCORE_KEYS:
        value = page_context.get(key)
        if isinstance(value, str):
            compact[key] = value
        elif isinstance(value, list):
            compact[key] = value[:5]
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


# Replies with no subject of their own: the page's questions are the best offer. Anywhere else they would change the subject.
_PAGE_QUESTIONS_AFTER = {"greeting", "thanks", "unclear", "app_help", "reminder", "appointment"}


def _suggestions(turn: PreparedTurn, refused: bool = False, unrecognised: bool = False, reply: str = "") -> list[str]:
    """What to offer next: the AI's own proposals that pass the checks, then fixed ones for the question and the patient. How they
    were chosen is recorded in counts. `refused`: the AI's reply was not used, so neither are its questions."""
    if turn.limits is not None and turn.limits.urgent:
        _log(chatbot_suggestions.Choice().record())
        return []
    about = {chatbot_conversation.topic_of(name) or name for name in turn.about}
    signed_in, intent = turn.records is not None, turn.route.intent if turn.route else None
    on_subject = not about and intent in {"education", "follow_up"}
    if turn.what_if_turn is not None:
        fixed = [chip.message for chip in turn.what_if_turn.chips]  # stack a change, clarify, or the score's own levers
    elif unrecognised:
        fixed = GENERAL_QUESTIONS
    elif turn.after_scenario is not None:
        fixed = turn.after_scenario
    elif turn.claimed_ldl and not turn.record_text:
        fixed = chatbot_suggestions.fixed({"my_lipid_part"}, "What is LDL cholesterol?", turn.records)
    else:
        fixed = chatbot_suggestions.fixed(about, turn.message, turn.records, turn.topic, turn.asked)
        if not fixed and intent in _PAGE_QUESTIONS_AFTER:
            fixed = turn.suggested_questions

    if patient_model.uses_tehran():
        fixed = [question for question in fixed if question not in chatbot_suggestions.ABOUT_WEIGHT_IN_THE_SCORE]

    subject = turn.message if chatbot_suggestions.names_a_subject(turn.message) or not turn.topic else turn.topic
    known, factors = _known_figures(turn), chatbot_suggestions.factors_raising_it(turn.records)

    def why_not(question: str) -> str | None:
        if refused:
            return "reply_refused"
        if turn.what_if_turn is not None or unrecognised:
            return "not_used_here"  # the card brings its own; or the question was not one for this chat
        return chatbot_suggestions.problem(question, known, turn.asked, signed_in and bool(about), signed_in, on_subject, factors, subject, reply)

    choice = chatbot_suggestions.choose(turn.written, turn.proposed, why_not, fixed, lambda question: _within_the_limits(turn, question), turn.asked)
    _log(choice.record())
    return choice.shown


def _within_the_limits(turn: PreparedTurn, question: str) -> bool:
    """No question that invites what this patient should not do now."""
    if turn.records is None:
        return True
    limits = turn.limits or turn.records.limits
    if limits.exercise == "off" and EXERCISE_WORDS.search(question):
        return False
    return not (limits.exercise == "light" and _HARD_EXERCISE.search(question)) and not (limits.blocked_food is not None and limits.blocked_food.search(question))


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
