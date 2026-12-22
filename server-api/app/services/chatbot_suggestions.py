"""The follow-up questions offered under a reply: the AI proposes, the app decides.

The AI ends its reply with up to three questions in a hidden last line. Each has to be one this chat can answer, safe for this
patient, and new. Fixed questions chosen from what was asked and the patient's own situation fill the rest, and do all the work
when the reply came from the app. Nothing is chosen from words in the reply.
"""

import re
from collections.abc import Iterable, Iterator

from app.services import chatbot_readings, chatbot_what_if
from app.services.chatbot_conversation import number_not_given
from app.services.chatbot_records import Records, Unavailable, factors_of, is_current_score
from app.services.chatbot_router import normalise, route
from app.services.chatbot_what_if_meaning import mentions_medicine

MAX_SHOWN = 3
MARK = "[["
_LONGEST = 80


# ---------- the hidden line ----------


def split(text: str) -> tuple[str, list[str]]:
    """(the reply, the questions the AI proposed)."""
    reply, _, tail = text.partition(MARK)
    questions = [re.sub(r"\s+", " ", part).strip(" -•\"'\n") for part in tail.split("]]")[0].split("|")]
    return reply.rstrip(), [question for question in questions if question.endswith("?")]  # a cut-off one has no question mark


def hold_back(deltas: Iterable[str], tail: list[str]) -> Iterator[str]:
    """The streamed reply without its hidden last line, which is collected in `tail`."""
    waiting, hidden = "", False
    for delta in deltas:
        if hidden:
            tail.append(delta)
            continue
        waiting += delta
        if MARK in waiting:
            shown, _, rest = waiting.partition(MARK)
            tail.append(MARK + rest)
            hidden, waiting = True, shown
        elif waiting.endswith("["):
            if waiting[:-1]:
                yield waiting[:-1]
            waiting = "["
            continue
        if waiting:
            yield waiting
        waiting = ""
    if waiting:
        yield waiting


# ---------- which ones may be shown ----------

# The chat explains; it cannot act for the patient.
_ASKS_IT_TO_ACT = re.compile(r"\b(?:can|could|will|would) you (?:please )?(?:book|set|create|make|change|cancel|delete|send|call|add|remove|swap|update|contact|order|remind)\b")
_POINTS_BACK = re.compile(r"\b(?:it|that|this|these|those|them|one|ones|easier|harder|smaller|instead|else|first|next)\b")
_COMMON = set("a an and are be can could do does for how i if in is it me my of on or should that the this to was what which with would you".split())


def fits(question: str, known: str, asked: Iterable[str], in_conversation: bool, signed_in: bool) -> bool:
    """Whether a proposed question is one to offer. The patient's limits are checked by the caller (chatbot_service)."""
    text = normalise(question)
    if not 8 <= len(question) <= _LONGEST or "\n" in question or text.count("?") != 1:
        return False
    if mentions_medicine(question) or re.search(r"\b(?:medicines?|medications?|tablets?|pills?|dos(?:e|age)|statins?)\b", text) or _ASKS_IT_TO_ACT.search(text) or chatbot_readings.mentions_high_reading(question):
        return False
    if already_asked(question, asked):
        return False
    if re.match(r"(?:and |but )?what if\b", text):
        return signed_in and chatbot_what_if.parse(question) is not None  # the app scores it, so its numbers are free
    if number_not_given(question, known):
        return False
    intent = route(question, has_subject=in_conversation).intent
    if intent in {"out_of_scope", "greeting", "thanks", "unclear"}:
        return False
    if intent not in {"unknown", "follow_up"}:
        return True
    # No topic of its own: only in a conversation about the plan or the result, and tied to it.
    return in_conversation and bool(_POINTS_BACK.search(text) or (_words(question) & _words(known)))


def already_asked(question: str, asked: Iterable[str]) -> bool:
    """The same question, or nearly the same words."""
    words = _words(question)
    for earlier in asked:
        before = _words(earlier)
        if words == before or (words and before and len(words & before) / max(len(words), len(before)) >= 0.75):
            return True
    return False


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9']+", normalise(text))) - _COMMON


# ---------- fixed questions ----------

# The questions lead on: understand it, see how it applies to me, then what I can do. One row per factor:
# (words for it, what it does in the body, is it raising my own estimate, trying a change, the action for it, a general tip)
_PATH = (
    (r"\b(?:smok\w*|cigarettes?|vap\w*|nicotine)\b", "How does smoking damage my heart?", "Is smoking raising my risk?", "What if I quit smoking?", "Which action helps me quit smoking?", "How do I handle smoking cravings?"),
    (r"\b(?:bmi|weight|overweight|obes\w*)\b", "How does extra weight affect my heart?", "Is my weight raising my risk?", "What if I lose 5 kg?", "Which action helps my weight most?", "How can I lose weight slowly?"),
    (r"\b(?:cholesterol|ldl|hdl)\b", "What does high cholesterol do to my arteries?", "Is my cholesterol raising my risk?", "What if my cholesterol was normal?", "Which action helps my cholesterol most?", "What foods help with cholesterol?"),
    (r"\b(?:bp|blood pressure|hypertens\w*|systolic|diastolic|salt|sodium)\b", "Why is high blood pressure dangerous?", "Is my blood pressure raising my risk?", None, "Which action helps my blood pressure most?", "How can I eat less salt?"),
    (r"\b(?:blood sugar|glucose|diabet\w*)\b", "How does blood sugar affect my heart?", "Is my blood sugar raising my risk?", None, "Which action helps my blood sugar most?", "How can I eat less sugar?"),
)
_LEARN, _MINE, _TRY, _ACT, _TIP = 1, 2, 3, 4, 5
# Heart disease itself, for someone who is new to it.
_BASICS = ["What is cardiovascular disease?", "What causes a heart attack?", "What are the warning signs of a stroke?"]
_HABITS = (
    (r"\b(?:diet|foods?|eat\w*|vegetables?|meals?)\b", ["How does food affect my heart?", "What is a healthy plate?"]),
    (r"\b(?:exercis\w*|walk\w*|active|activity|gym)\b", ["How does exercise help my heart?", "What is a realistic walking goal?"]),
    (r"\bsleep\w*", ["How does sleep affect my heart?"]), (r"\bstress\w*", ["How does stress affect my heart?"]),
)


def fixed(about: set[str], question: str, records: Records | None) -> list[str]:
    """The next steps for what was asked and where the patient stands, best first."""
    factors, has_plan, has_result = _situation(records)
    own = [row for factor in factors for row in _PATH if re.search(row[0], factor)]
    text = normalise(question)
    if records is not None and not has_result and about & {"risk", "plan", "today"}:
        return ["How do I take the risk assessment?", "What is cardiovascular disease?", "What does the risk assessment ask?", "Can I leave some values unknown?"]
    if about & {"plan", "today"}:
        if not has_plan:
            return ["How do I create an action plan?", *_steps(own[:1], _LEARN, _TRY), "How do action plans work?"]
        return [*_steps(own[:1], _ACT, _LEARN, _TRY), *_steps(own[1:2], _ACT), "Which action should I start with?", "Why does my plan have these actions?", "What should I do today?"]
    if "risk" in about:
        asked = [row for row in own if re.search(row[0], text)] or own
        return [*_steps(asked[:1], _LEARN, _TRY), *([_ACT_FIRST] if has_plan else ["How do I create an action plan?"]), *_steps(own[1:2], _LEARN), "What causes a heart attack?"]
    if "reminders" in about:
        return ["What should I do today?", "How do reminders work?", "Can I change or cancel a reminder?"]
    if about & {"appointment", "my_doctor", "doctor", "exercise"}:
        return ["What should I ask my doctor at my next visit?", "Why is my risk at this level?", "How do I book an appointment?"]
    if named := [row for row in _PATH if re.search(row[0], text)][:1]:
        # Learning about one factor: on to whether it is theirs, then what to do about it.
        mine = has_result and named[0] in own
        return [*_steps(named, _LEARN), *(_steps(named, _MINE) if has_result else []), *(_steps(named, _TRY) if mine else []), *(_steps(named, _ACT) if mine and has_plan else []), *_steps(named, _TIP)]
    for pattern, items in _HABITS:
        if re.search(pattern, text):
            return [*items, *(["Why is my risk at this level?"] if has_result else []), *_BASICS[:1]]
    if re.search(r"\b(?:heart|strokes?|cvd|cardiovascular|arter(?:y|ies)|angina|risk factors?)\b", text):
        mine = ["Why is my risk at this level?"] if has_result else []
        return [_BASICS[0], *mine, *_steps(own[:1], _LEARN), *_BASICS[1:]]
    return []


_ACT_FIRST = "Which action should I start with?"


def _steps(rows: list[tuple], *kinds: int) -> list[str]:
    return [row[kind] for row in rows for kind in kinds if row[kind]]


def _situation(records: Records | None) -> tuple[list[str], bool, bool]:
    """(labels of the factors they can change, has a plan, has a result with the current score)."""
    if records is None:
        return [], False, False
    try:
        latest = records.latest
        if latest is None or not is_current_score(latest):
            return [], False, False
        return [str(item.get("label")).lower() for item in factors_of(latest) if item.get("changeable")], records.plan is not None, True
    except Unavailable:
        return [], True, True  # unknown: never tell someone to create what they may already have
