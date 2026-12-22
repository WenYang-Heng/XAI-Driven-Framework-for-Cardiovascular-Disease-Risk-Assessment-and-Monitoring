"""A very high blood pressure the patient reports as theirs now, found with fixed rules (no AI).

Runs right after the emergency check and before sign-in, medicine advice, what-ifs, records and the AI, so nothing else in the
message ("... and I stopped taking my tablets", "..., what should I do?") can hide it and no outage can stop it.

A missed reading is the worse error: 180/110 or above counts as current unless its own sentence is clearly a what-if, about the
past, denied, or a general question. Bands and advice are the ones used for saved readings (`chatbot_lookups.stated_reading_text`).
This is a word list: it misses unusual wording and has not been clinically validated.
"""

import re
from dataclasses import dataclass

from app.services import chatbot_lookups
from app.services.chatbot_emergency import PAST, STILL_HAPPENING
from app.services.chatbot_text import normalise
from app.services.chatbot_what_if import BP_WORD
from app.services.chatbot_what_if_meaning import PEOPLE, changes_medicine

MEDICINE_NOTE = "Tell them about any medicine you have stopped, skipped or changed, and don't change it again on your own."

# Wider than the what-if ranges: an extreme number still needs a repeat check.
SYSTOLIC = (70, 300)
DIASTOLIC = (40, 200)

_BP = rf"(?:{BP_WORD}|tekanan darah|darah tinggi)"
_NOT_BP = r"(?!\s*(?:mg|ml|mcg|g|kg|kgs|kilos?|km|cm|%|percent|mmol|minutes?|mins?|steps|calories|kcal)\b)(?![\d/]|\.\d)"
_PAIR = re.compile(rf"(?<![\d/.])(\d{{2,3}})\s*(?:/|\\|over|per)\s*(\d{{2,3}}){_NOT_BP}")
_LOOSE_PAIR = re.compile(rf"(?<![\d/.])(\d{{3}})(?:\s*[-–]\s*|\s+(?:on |and )?)(\d{{2,3}}){_NOT_BP}")  # "bp 215 125", only next to a BP word
_IS = r"(?:\s+(?:is|was|at|of|now|today|just|reads?|shows?|has|been|hit|reached|went|gone|up|to|still|about|around|over|above|nearly|almost|as|high|reading|number|figure|level|currently|saya|sekarang))*\s*[:=]?\s*"
_ONE_NUMBER = re.compile(rf"\b{_BP}\b{_IS}(?<![\d/.])(\d{{3}}){_NOT_BP}")
_PART = r"(?:number|reading|figure|value)"
_TOP = re.compile(rf"\b(?:systolic|sbp|sys|(?:top|upper)(?= \d)|(?:top|upper|first)(?: {BP_WORD})?(?: {_PART}|(?= (?:is|was)\b))){_IS}(\d{{3}}){_NOT_BP}")
_BOTTOM = re.compile(rf"\b(?:diastolic|dbp|dia|bottom(?= \d)|(?:bottom|lower|second)(?: {BP_WORD})?(?: {_PART}|(?= (?:is|was)\b))){_IS}(\d{{3}}){_NOT_BP}")
_AFTER_CHOLESTEROL = re.compile(r"\b(?:chol\w*|ldl|hdl|glucose|sugar)\b[^,;]{0,15}$")

_SENTENCE_END = re.compile(r"[.!?;]+(?=\s|$)")
_CLAUSE_END = re.compile(r",|\b(?:but|and|although|though|because|so|tapi|tetapi|dan)\b")

# ---------- not a reading the patient has now ----------

_HYPOTHETICAL = re.compile(
    r"\b(?:if(?! i (?:remember|recall|am not|read))|suppose|supposing|imagine|pretend|assum\w+|simulate|calculate|re-?calculate|let's say|say my|would|what about|how about|make it|try|unless|until|in case|when(?:ever)? (?:my|the|your|a|someone)"
    r"|kalau|jika|andai\w*|sekiranya|what happens)\b"
)
# "What should I do if my BP is 215/125?" wants this advice, whether or not it has happened yet.
_ADVICE = re.compile(
    r"\b(?:should|can|could|must|may|do|shall) i\b|\bi (?:should|need to)\b|\bwhat (?:to do|now|next)\b|\bis it (?:safe|ok|okay|fine|alright)\b|\bneed (?:a |to see a |to go )"
    r"|\b(?:apa|patut|perlu|boleh|perlukah|bolehkah)\b.*\bsaya\b"
)
_ASKS_WHAT_IF = re.compile(r"\bwhat if\b|\bwhat (?:would|will) happen\b|\bwhat happens\b|\b(?:my|the) (?:\w+ )?(?:risk|score|estimate|chances?)\b")
# "What if I quit smoking, my bp is 215/125 now": said as a fact again after the what-if.
_STATED = re.compile(rf"^\s*(?:(?:right )?now |today |currently )?(?:my|the) (?:current |latest )?(?:{_BP}|reading) (?:is|now)\b")

_WAS = re.compile(r"\b(?:was|were|had|used to|went|gone|came|dropped|fell|reduced|lowered|improved)\b")
_IS_NOW = re.compile(r"\b(?:is|it's|now|today|just|currently|reads|shows|has been|sekarang|still)\b[^,]{0,25}$")
_BEFORE = re.compile(
    r"\b(?:previously|in the past|before (?:this|that|i|my|the|starting|treatment|medicines?|medication|surgery|pregnancy)|when i was (?:pregnant|first|diagnosed|admitted|in hospital)|(?:last|previous|first) (?:check-?in|assessment|result))\b"
)
_CAME_DOWN = re.compile(r"\b(?:went|gone|came|dropped|fell|reduced|lowered|improved|is down|was)\b.*\bfrom\s*$")
_DOWN_TO = re.compile(r"\b(?:went|gone|came|dropped|fell|reduced|lowered|improved|down)\b.*\bto\s+(\d{2,3})\s*/\s*\d{2,3}(?:\s*mmhg)?\s+from\s*$")
_TO_A_READING = re.compile(r"^\s*(?:mmhg\s*)?(?:down )?to\s+(?:about |around )?(\d{2,3})")
_DENIED = re.compile(r"\b(?:not|isn't|wasn't|never|bukan|tak pernah|tidak pernah)(?: (?:been|had|reached|gone|hit|seen|at|over|above|to|as|high|close|near|yet|a|reading|of|anywhere))*\s*$")

_GENERAL_QUESTION = re.compile(
    r"^(?:(?:so|and|also|please|hi|hello|hey|can you|could you|ok|okay)[ ,]+)*(?:what|what's|which|who|why|how|is|are|does|do|can|could|explain|tell|define|describe|show|give|apa|apakah|adakah|kenapa|mengapa)\b"
)
_GENERAL_STATEMENT = re.compile(
    r"\b(?:guidelines?|people|persons?|patients|someone|somebody|anyone|adults|cut-?offs?|threshold|for example|example|stage \d|category|defined|definition|classified|considered|means|crisis)\b"
)
_OWN = re.compile(
    rf"\bmy (?:\w+ )?(?:{_BP}|readings?|numbers?|results?|machine|monitor|systolic|diastolic|top|bottom|upper|lower)\b|\bi(?:'m| am| have| got| get| had| measured| just| checked| took|'ve)\b|\bmine\b|\bfor me\b|\b(?:saya|aku)\b"
)
# "What does 215/125 mean? That is my reading."
_CLAIMED = re.compile(r"\b(?:that|this|it)(?:'s| is| was)? (?:what )?(?:my|mine|i)\b|\bi (?:just |have |'ve )*(?:got|have|had|measured) (?:that|this|it)\b|\bmy (?:\w+ )?(?:bp|pressure|reading) is (?:that|this|the same)\b")


@dataclass(frozen=True)
class Reading:
    systolic: float | None
    diastolic: float | None
    someone_else: bool = False

    @property
    def text(self) -> str | None:
        return chatbot_lookups.stated_reading_text(self.systolic, self.diastolic, self.someone_else)

    @property
    def urgent(self) -> bool:
        return chatbot_lookups.needs_review_now(self.systolic, self.diastolic)


def current_high_reading(message: str) -> Reading | None:
    """The highest blood pressure of 180/110 or above that the message reports as current, or None."""
    found = [reading for reading, current in _high_readings(message) if current]
    return max(found, key=lambda item: (item.urgent, item.systolic or 0, item.diastolic or 0), default=None)


def mentions_high_reading(message: str) -> bool:
    """Any reading in that range, also a past one or a what-if."""
    return bool(_high_readings(message))


def reply(message: str) -> tuple[str, bool] | None:
    """(the fixed advice, whether it can't wait), or None when no very high current reading is reported."""
    reading = current_high_reading(message)
    if reading is None:
        return None
    text = reading.text or ""
    if changes_medicine(normalise(message)):
        text += f"\n\n{MEDICINE_NOTE}"
    return text, reading.urgent


def _high_readings(message: str) -> list[tuple[Reading, bool]]:
    text = normalise(re.sub(r"\s*\n+\s*", ". ", message))
    sentences = [part.strip() for part in _SENTENCE_END.split(text) if part.strip()]
    claimed = any(_CLAIMED.search(sentence) for sentence in sentences)
    newer = _newer_normal_reading(text)
    found = []
    for sentence in sentences:
        for start, end, systolic, diastolic in _numbers(sentence):
            other = bool(re.search(PEOPLE, sentence[:start])) and not _OWN.search(sentence)
            reading = Reading(systolic, diastolic, other)
            if reading.text is None:
                continue
            current = _is_current(sentence, start, end, other, claimed) and not (newer and not _is_today(sentence, start, end))
            found.append((reading, current))
    return found


def _numbers(sentence: str) -> list[tuple[int, int, float | None, float | None]]:
    """(start, end, top number, bottom number) for each blood pressure in the sentence."""
    found: list[tuple[int, int, float | None, float | None]] = []
    about_bp = re.search(rf"\b(?:{_BP}|systolic|diastolic|reading|mmhg)\b", sentence)
    for pattern in (_PAIR, _LOOSE_PAIR) if about_bp else (_PAIR,):
        for match in pattern.finditer(sentence):
            top, bottom = float(match.group(1)), float(match.group(2))
            if _within(top, SYSTOLIC) and _within(bottom, DIASTOLIC) and bottom < top and not _AFTER_CHOLESTEROL.search(sentence[: match.start()]):
                found.append((match.start(), match.end(), top, bottom))
        if found:
            return found
    for pattern, is_top in ((_TOP, True), (_BOTTOM, False), (_ONE_NUMBER, True)):
        for match in pattern.finditer(sentence):
            value = float(match.group(1))
            # One number with no label can only be the top one from 180 up; below that it is unclear and the chat asks.
            if _within(value, SYSTOLIC if is_top else DIASTOLIC) and not (pattern is _ONE_NUMBER and value < 180):
                found.append((match.start(1), match.end(1), value if is_top else None, None if is_top else value))
    return found


def _is_current(sentence: str, start: int, end: int, someone_else: bool, claimed: bool) -> bool:
    before, after = sentence[:start], sentence[end:]
    clause_start = max((match.end() for match in _CLAUSE_END.finditer(before)), default=0)
    next_break = _CLAUSE_END.search(after)
    own_words, rest = before[clause_start:], after[: next_break.start()] if next_break else after
    clause = f"{own_words} {rest}"
    if _DENIED.search(before):
        return False
    if _HYPOTHETICAL.search(before) and not _STATED.search(own_words) and (_ASKS_WHAT_IF.search(sentence) or not _ADVICE.search(sentence)):
        return False
    if (_CAME_DOWN.search(own_words) and (to := _TO_A_READING.search(after)) and float(to.group(1)) < 180):
        return False
    if (down := _DOWN_TO.search(own_words)) and float(down.group(1)) < 180:
        return False
    long_ago = PAST.search(clause) or _BEFORE.search(clause) or (_WAS.search(own_words) and (PAST.search(sentence) or _BEFORE.search(sentence)))
    if long_ago and not STILL_HAPPENING.search(clause) and not _IS_NOW.search(own_words):
        return False
    if someone_else and _WAS.search(own_words) and not STILL_HAPPENING.search(clause):
        return False  # family history
    general = _GENERAL_QUESTION.search(sentence) or _GENERAL_STATEMENT.search(sentence)
    return not general or claimed or bool(_OWN.search(sentence) or _ADVICE.search(sentence)) or (someone_else and not _GENERAL_STATEMENT.search(sentence))


def _newer_normal_reading(text: str) -> bool:
    """"It was 215/125 but now it is 130/80": the high one is over."""
    for match in _PAIR.finditer(text):
        top, bottom = float(match.group(1)), float(match.group(2))
        near = re.split(r"[.,;!?]|\b(?:but|and|then)\b", text[: match.start()])[-1] + " | " + re.split(r"[.,;!?]|\b(?:but|and|then)\b", text[match.end() :])[0]
        if top < 180 and bottom < 110 and re.search(r"\b(?:now|currently|sekarang|latest|today|this morning)\b", near):
            return True
    return False


def _is_today(sentence: str, start: int, end: int) -> bool:
    clause = re.split(r",|\b(?:but|and|then)\b", sentence[:start])[-1] + re.split(r",|\b(?:but|and|then)\b", sentence[end:])[0]
    return bool(re.search(r"\b(?:now|today|just|this (?:morning|afternoon|evening)|tonight|is|sekarang|hari ini)\b", clause))


def _within(value: float, bounds: tuple[int, int]) -> bool:
    return bounds[0] <= value <= bounds[1]
