"""The follow-up questions offered under a reply: the AI proposes, the app decides.

The AI ends its reply with up to three questions in a hidden last line. Each has to be one this chat can answer, safe for this
patient, and new. Fixed questions chosen from what was asked and the patient's own situation fill the rest, and do all the work
when the reply came from the app. Nothing is chosen from words in the reply. They stay on the subject: fewer than three is fine.
"""

import re
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field

from app.services import chatbot_readings, chatbot_what_if
from app.services.chatbot_conversation import number_not_given
from app.services.chatbot_records import Records, Unavailable, factors_of, is_current_score
from app.services.chatbot_router import normalise, route
from app.services.chatbot_teaching import about_lipid_part
from app.services.chatbot_what_if_meaning import mentions_medicine

MAX_SHOWN = 3
MARK = "[["
_LONGEST = 80


# ---------- the hidden line ----------


def split(text: str) -> tuple[str, list[str]]:
    """(the reply, the questions the AI proposed)."""
    reply, mark, tail = text.partition(MARK)
    reply, loose = without_loose_line(reply)  # also when it wrote the line twice, with and without brackets
    if not mark:
        tail = loose.removeprefix(MARK)
    questions = [re.sub(r"\s+", " ", part).strip(" -•\"'\n") for part in tail.split("]]")[0].split("|")]
    return reply.rstrip(), [question for question in questions if question.endswith("?")]  # a cut-off one has no question mark


_LOOSE_LINE = re.compile(r"\n\s*([^\n|?]+\?(?:\s*\|\s*[^\n|?]+\?)+)\s*$")


def without_loose_line(text: str) -> tuple[str, str]:
    """The AI sometimes leaves out the brackets: a last line of questions between bars is still not part of the reply.
    (the reply, that line with its brackets, or "")."""
    if MARK in text or not (found := _LOOSE_LINE.search(text)):
        return text, ""
    return text[: found.start()].rstrip(), f"{MARK}{found.group(1)}]]"


def written(text: str) -> int:
    """How many questions the hidden line holds, also those that can't be used (cut off, not a question)."""
    text = text if MARK in text else without_loose_line(text)[1]
    return sum(bool(part.strip()) for part in text.partition(MARK)[2].split("]]")[0].split("|"))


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


# A question about one of the patient's own values takes for granted that something is wrong with it ("why is my LDL above target?",
# "how can I bring it back to normal?"), unless it is one of these. That is fine only for what is known to raise their estimate.
_MEASURED = r"(?:cholesterol|ldl|hdl|triglycerides?|blood pressure|bp|blood sugar|glucose|weight|bmi)"
_OWN_VALUE = re.compile(rf"\bmy (?:(?!results?\b|check|doctor|body|app\b)[\w-]+ ){{0,2}}{_MEASURED}\b|^why (?:do|did) i have\b.*\b{_MEASURED}\b")
_FINDS_OUT = r"\b(?:check|measure[ds]?|find out|test(?:ed)?|know|track|record(?:ed)?|saved|included)\b"
_ASKS_WHETHER_IT_IS_THERE = re.compile(_FINDS_OUT)
_ASKS_ABOUT_A_SAVED_VALUE = re.compile(rf"^(?:is|are|was|does|do|did|should|could|can)\b|^what (?:is|was|does)\b|^how (?:does|do) my\b|^how can i keep\b|{_FINDS_OUT}")


def fits(question: str, known: str, asked: Iterable[str], in_conversation: bool, signed_in: bool, factors: Iterable[str] = ()) -> bool:
    return problem(question, known, asked, in_conversation, signed_in, factors=factors) is None


def _takes_a_value_for_granted(question: str, text: str, factors: list[str]) -> bool:
    if re.search(r"\bwhat if i\b.*\b(?:quit|stop|give up)\b.*\bsmok", text):
        return not _raises_it("smoking", factors)
    if not _OWN_VALUE.search(text):
        return False
    if about_lipid_part(question):  # never saved, so all there is to ask is whether and how it is measured
        return not _ASKS_WHETHER_IT_IS_THERE.search(text)
    return not _ASKS_ABOUT_A_SAVED_VALUE.search(text) and not _raises_it(text, factors)


def _raises_it(text: str, factors: list[str]) -> bool:
    return any(re.search(row[0], factor) for row in _PATH if re.search(row[0], text) for factor in factors)


def problem(question: str, known: str, asked: Iterable[str], in_conversation: bool, signed_in: bool, on_subject: bool = False, factors: Iterable[str] = (), subject: str = "", reply: str = "") -> str | None:
    """Why a proposed question is not one to offer, or None. `on_subject`: the conversation is about heart health itself, namely about
    `subject` (the question that named it), so it has to belong there or take up a word of the `reply`. `factors`: what raises their estimate. The patient's limits
    are checked by the caller (chatbot_service)."""
    text = normalise(question)
    if not 8 <= len(question) <= _LONGEST or "\n" in question or text.count("?") != 1:
        return "unusable"
    if mentions_medicine(question) or re.search(r"\b(?:medicines?|medications?|tablets?|pills?|dos(?:e|age)|statins?)\b", text):
        return "medicine"
    if _ASKS_IT_TO_ACT.search(text):
        return "asks_the_chat_to_act"
    if already_asked(question, asked):
        return "asked_before"
    if (term := _WHAT_IS.search(text)) and re.search(rf"\bcalled\W+{re.escape(term.group(1))}\b", reply, re.IGNORECASE):
        return "just_explained"
    if chatbot_readings.mentions_high_reading(question) or _takes_a_value_for_granted(question, text, [factor.lower() for factor in factors]):
        return "assumes_a_value"
    aside = on_subject and not belongs(question, subject, reply)
    if re.match(r"(?:and |but )?what if\b", text) or chatbot_what_if.BEST.search(text):
        if aside:
            return "off_subject"
        return None if signed_in and chatbot_what_if.parse(question) is not None else "not_for_this_chat"  # the app scores it, so its numbers are free
    if number_not_given(question, known):
        return "unknown_number"
    intent = route(question, has_subject=in_conversation).intent
    if intent in {"out_of_scope", "greeting", "thanks", "unclear"}:
        return "not_for_this_chat"
    if on_subject:
        return "off_subject" if aside or intent in {"app_help", "reminder", "appointment"} else None
    if intent not in {"unknown", "follow_up"}:
        return None
    # No topic of its own: only in a conversation about the plan or the result, and tied to it.
    return None if in_conversation and (_POINTS_BACK.search(text) or (_words(question) & _words(known))) else "off_subject"


@dataclass
class Choice:
    """What is offered under one reply, and how it came about. The record holds counts only, never the questions."""

    proposed: int = 0  # by the AI, usable or not
    parsed: int = 0
    accepted: int = 0
    rejected: Counter = field(default_factory=Counter)  # by reason
    shown: list[str] = field(default_factory=list)
    shown_ai: int = 0

    def record(self) -> str:
        reasons = ",".join(f"{reason}:{count}" for reason, count in sorted(self.rejected.items())) or "-"
        return (
            f"suggestions proposed={self.proposed} parsed={self.parsed} accepted={self.accepted} rejected={self.rejected.total()} reasons={reasons} "
            f"not_shown={self.accepted - self.shown_ai} shown_ai={self.shown_ai} shown_fixed={len(self.shown) - self.shown_ai} shown={len(self.shown)}"
        )


def choose(proposed: int, parsed: list[str], why_not: Callable[[str], str | None], fixed_ones: Iterable[str], may_offer: Callable[[str], bool], asked: list[str]) -> Choice:
    """The AI's own that pass, then the fixed ones, at most three together. `may_offer`: the patient's limits."""
    choice = Choice(proposed=max(proposed, len(parsed)), parsed=len(parsed))
    accepted: list[str] = []
    for question in parsed:
        reason = why_not(question) or (None if may_offer(question) else "against_a_limit") or ("repeated" if already_asked(question, accepted) else None)
        if reason:
            choice.rejected[reason] += 1
        else:
            accepted.append(question)
    choice.accepted = len(accepted)
    choice.shown = accepted[:MAX_SHOWN]
    choice.shown_ai = len(choice.shown)
    for question in fixed_ones:
        if len(choice.shown) < MAX_SHOWN and may_offer(question) and not already_asked(question, [*asked, *choice.shown]):
            choice.shown.append(question)
    return choice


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
# The Tehran model has no weight, so these lead nowhere there.
ABOUT_WEIGHT_IN_THE_SCORE = ("Is my weight raising my risk?", "What if I lose 5 kg?")
# More to learn about each of them, in the same order. The first also explains the saved value ("is mine high?").
_MORE = (
    ["How does the heart recover after quitting smoking?"],
    ["What is BMI?"],
    ["What is the difference between total cholesterol and LDL?", "What is the difference between LDL and HDL?", "How does plaque form?"],
    ["What do the two blood pressure numbers mean?"],
    ["How are diabetes and heart disease linked?"],
)
_ARTERIES = (r"\b(?:plaques?|atheroscl\w*|arter(?:y|ies)|clots?|blood vessels?)\b", ["What is atherosclerosis?", "Can plaque cause a heart attack?", "How can I keep my arteries healthy?", "How does plaque form?", "What does high cholesterol do to my arteries?"])
# "What does smoking actually do to my heart?", "what about smoking?": the _LEARN question in other words.
_ASKS_HOW_IT_HARMS = re.compile(r"^(?:and |so |but |ok(?:ay)? )?(?:how (?:does|do)|why (?:is|are|does|do)|what (?:does|do|about|happens))\b")
_ADVICE = re.compile(r"\bhow (?:can|do|could|should|to)\b|\b(?:lower|reduce|improve|manage|prevent|tips?|foods?|eat)\b")
# Heart disease itself, for someone who is new to it.
_BASICS = ["What is cardiovascular disease?", "What causes a heart attack?", "What are the warning signs of a stroke?"]
_HABITS = (
    (r"\b(?:diet|foods?|eat\w*|vegetables?|meals?|plates?)\b", ["How does food affect my heart?", "What is a healthy plate?"]),
    (r"\b(?:exercis\w*|walk\w*|active|activity|gym)\b", ["How does exercise help my heart?", "What is a realistic walking goal?"]),
    (r"\bsleep\w*", ["How does sleep affect my heart?"]), (r"\bstress\w*", ["How does stress affect my heart?"]),
)


# ---------- what belongs together ----------

_SUBJECTS = {
    "smoking": rf"{_PATH[0][0]}|\bcravings?\b", "weight": rf"{_PATH[1][0]}|\bkg\b|\bfat loss\b", "cholesterol": rf"{_PATH[2][0]}|\btriglycerides?\b|\blipid\w*", "blood pressure": _PATH[3][0], "blood sugar": _PATH[4][0],
    "arteries": _ARTERIES[0], "food": rf"{_HABITS[0][0]}|\b(?:fats?|oils?|fried|fibre|fiber|(?<!blood )sugar|eggs?|fish|meat|fruits?|coffee|alcohol)\b", "exercise": _HABITS[1][0], "sleep": _HABITS[2][0], "stress": _HABITS[3][0],
}
# Where a talk about one of them can go next. A question that also names the present subject always belongs ("does smoking make
# plaque worse?"), so this is only for one that does not.
_RELATED = {
    "smoking": {"arteries"}, "weight": {"food", "exercise"}, "cholesterol": {"arteries", "food", "exercise", "weight"}, "blood pressure": {"arteries", "food", "exercise", "weight"},
    "blood sugar": {"arteries", "food", "exercise", "weight"}, "arteries": {"cholesterol"}, "food": {"weight", "cholesterol", "blood pressure", "blood sugar"}, "exercise": {"weight", "blood pressure"},
    "sleep": {"stress"}, "stress": {"sleep"},
}
# The disease all of them lead to: any of them may go there, and from there to any of them.
_HEART = re.compile(r"\b(?:heart|cardi\w*|cvd|strokes?|angina|arrhythm\w*|blood flow|circulation|risk factors?)\b")
_THE_SAME_THING = re.compile(r"\b(?:it|this|that|these|those|they|them)\b")


def subjects(text: str) -> set[str]:
    return {name for name, pattern in _SUBJECTS.items() if re.search(pattern, normalise(text))}


_WHAT_IS = re.compile(r"^what (?:is|are) (?:an? |the )?([\w-]+)[\s?]*$")
_SAYS_LITTLE = set("people person someone anyone should without things started change changes better health healthy really important doctor".split())


def belongs(question: str, subject: str, reply: str = "") -> bool:
    """Whether a question goes on from the subject of the conversation, or to something close to it."""
    now, asked = subjects(subject), subjects(question)
    if asked:
        return not now or bool(asked & now.union(*(_RELATED[name] for name in now)))
    text = normalise(question)
    # Names nothing: about heart disease in general, pointing back at what was just explained, or taking up a word of it ("what
    # makes the buildup grow?").
    taken_up = {word for word in _words(question) & _words(reply) if len(word) >= 6} - _SAYS_LITTLE
    return bool(_HEART.search(text) or _THE_SAME_THING.search(text) or taken_up) and route(question).intent not in {"assessment", "action_plan"}


def names_a_subject(text: str) -> bool:
    return any(re.search(row[0], normalise(text)) for row in (*_PATH, *_HABITS, _ARTERIES))


def after_a_scenario(changes: int, worth_reaching: bool) -> list[str]:
    """After a question about a what-if: on with that scenario."""
    return [*(["Which change should I start with?"] if changes > 1 else []), *(["How do I get there?"] if worth_reaching else []), "What's the best I could reach?", "How does the risk score work?"]


def fixed(about: set[str], question: str, records: Records | None, topic: str = "", asked: Iterable[str] = ()) -> list[str]:
    """The next steps for what was asked and where the patient stands, best first. `topic`: the earlier question a follow-up is
    about, for "is mine high?" and "tell me more", which name no subject. `asked`: everything asked so far."""
    factors, has_plan, has_result = _situation(records)
    own = [row for factor in factors for row in _PATH if re.search(row[0], factor)]
    text = normalise(question if names_a_subject(question) or not topic else topic)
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
        told = any(_ASKS_HOW_IT_HARMS.search(normalise(item)) and re.search(named[0][0], normalise(item)) for item in asked)
        learn, more = [] if told else _steps(named, _LEARN), _MORE[_PATH.index(named[0])]
        is_it, try_it = _steps(named, _MINE) if has_result else [], _steps(named, _TRY) if mine else []
        act, tip = _steps(named, _ACT) if mine and has_plan else [], _steps(named, _TIP)
        if about & {"my_reading", "my_lipid_part"}:
            return [*more[:1], *is_it, *try_it, *tip, *learn, *more[1:]]
        if _ADVICE.search(normalise(question)):
            return [*tip, *try_it, *act, *is_it, *learn, *more]
        return [*learn, *more[:1], *is_it, *try_it, *act, *tip, *more[1:]]
    if re.search(_ARTERIES[0], text):
        return _ARTERIES[1]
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


def factors_raising_it(records: Records | None) -> list[str]:
    return _situation(records)[0]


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
