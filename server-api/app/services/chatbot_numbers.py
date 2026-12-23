"""Risk figures in chat replies: the app writes them, the AI does not.

- What-if explanations may contain no risk figure at all, and may not say the estimate moves the other way.
- General answers may only quote a risk figure that is in the material they were given.

Fixed text rules, so they are cautious: they can refuse a harmless sentence (the prepared text is shown instead) and can
miss an unusual way of writing a number.
"""

import os
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

_WORD = (
    r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen"
    r"|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?"
)
PERCENT = re.compile(rf"\b(?:\d+(?:\.\d+)?|{_WORD})\s*(?:%|per ?cent\b)", re.IGNORECASE)
FREQUENCY = re.compile(rf"\b(?:\d+|{_WORD}) (?:people )?(?:out of|in) (?:every |a )?(?:\d+|{_WORD}|hundred)\b(?!\s*(?:minutes?|hours?|days?|weeks?|months?))", re.IGNORECASE)
_RISK = r"(?:risks?|chances?|estimate|score|odds|likely|likelihood)"
MULTIPLE = re.compile(
    rf"\b(?:halv\w+|half|doubl\w+|twice|tripl\w+|two[- ]thirds|(?:a|one) (?:third|quarter|fifth)|(?:\d+|two|three|four|five|several|many) times)\b.{{0,40}}\b{_RISK}\b"
    rf"|\b{_RISK}\b.{{0,40}}\b(?:halv\w+|half|doubl\w+|twice|tripl\w+|two[- ]thirds|(?:a|one) (?:third|quarter|fifth)|(?:\d+|two|three|four|five|several|many) times)\b",
    re.IGNORECASE,
)
_SENTENCES = re.compile(r"(?<=[.!?])\s+|\n+")

_UP = r"(?:up|higher|worse|rais\w+|increas\w+|rise[sn]?|rising|rose|grow\w*)"
_DOWN = r"(?:down|lower\w*|better|reduc\w+|decreas\w+|drop\w*|fall\w*|fell|cut\w*|improv\w+)"
_NOT = re.compile(r"(?:n't|\bnot|\bnever|\bno longer|\bwithout)\b(?:\s+\w+){0,3}\s*$", re.IGNORECASE)
_ABOUT_THIS = re.compile(r"\b(?:would|will|won't|wouldn't|could|this|these|that|it|with)\b", re.IGNORECASE)

BAND_CUT_OFFS = {"10", "20"}


# Numbers that are advice or measurements, not a risk: "150 minutes", "5 g", "130/80 mmHg", "(... CPG 2018)", "10-year".
_ADVICE_NUMBERS = re.compile(
    r"\([^()]*\)|\b10[- ]years?\b|\bBMI(?: \w+){0,2} \d+(?:\.\d+)?|\b\d+(?:\.\d+)?(?:\s*(?:/|-|–|to)\s*\d+(?:\.\d+)?)?[\s-]*"
    r"(?:mmhg|mg|mg/dl|mmol|g|grams?|kg|kilos?|kilograms?|ml|litres?|minutes?|mins?|hours?|days?|nights?|weeks?|months?|years?|steps?|cups?|glasses|teaspoons?|portions?|servings?|cigarettes?|sticks?|meals?)\b",
    re.IGNORECASE,
)
_PEOPLE_OR_POINTS = re.compile(r"\b(?:people|points?|hundred|percentage)\b", re.IGNORECASE)
_EVENT = re.compile(r"\b(risks?|chances?|odds|likelihood)\s+(?:of|for)\s+(?:having\s+|getting\s+)?(?:a\s+|an\s+)?(?:heart attacks?|strokes?|heart disease|cardiovascular disease)(?:\s+(?:or|and)\s+(?:a\s+)?(?:strokes?|heart attacks?))?", re.IGNORECASE)
_SAME = re.compile(
    r"\b(?:estimate|score|number|risk|chances?)\s+(?:\w+\s+){0,2}(?:the same|unchanged|where it (?:is|was))\b"
    r"|(?:n't|\bnot|\bnever)\s+(?:really\s+)?(?:change|move|affect|shift)\s+(?:\w+\s+){0,2}(?:estimate|score|number|risk|chances?)\b"
    r"|\b(?:estimate|score|number|risk|chances?)\s+(?:\w+\s+)?(?:\w+n't|not|never)\s+(?:change|move|shift)\b|\bno (?:change|difference|effect)\b",
    re.IGNORECASE,
)


def explanation_problem(text: str, direction: int | None) -> str | None:
    """Why an AI what-if explanation can't be shown, or None. `direction`: the estimate goes down (-1), stays (0), goes up (1),
    or None when nothing was scored."""
    if PERCENT.search(text) or re.search(r"\bpercentage points?\b", text, re.IGNORECASE):
        return "percentage"
    if FREQUENCY.search(text):
        return "frequency"
    if MULTIPLE.search(text):
        return "relative change"
    for sentence in _SENTENCES.split(text):
        rest = _ADVICE_NUMBERS.sub(" ", sentence)
        if re.search(r"\d", rest) and (re.search(rf"\b{_RISK}\b", rest, re.IGNORECASE) or _PEOPLE_OR_POINTS.search(rest) or re.search(r"\b0\.\d|\bfrom \d+(?:\.\d+)? to \d", rest)):
            return "figure"
        if re.search(r"\b(?:half|third|quarter|fifth) of (?:the |all )?(?:people|patients|adults)\b", sentence, re.IGNORECASE):
            return "frequency"
        if direction is not None and _contradicts(_EVENT.sub(r"\1", sentence), direction):
            return "direction"
    return None


def mentions_the_score(text: str) -> bool:
    """With a card, the app explains the score and the AI only gives advice, so any mention of it is out of place."""
    return bool(re.search(r"\b(?:estimate[sd]?|scor(?:es?|ed|ing))\b", text, re.IGNORECASE))


def _contradicts(sentence: str, direction: int) -> bool:
    """The sentence says this scenario moves the estimate another way than it does. A general statement such as "smoking raises
    your risk" is not about the scenario, and "quitting still lowers your real risk" is right even when the score stays put."""
    if direction and _SAME.search(sentence):
        return True
    about_scenario = _ABOUT_THIS.search(sentence)
    subject = r"(?:estimate|score|number|risks?|chances?|odds)" if direction and about_scenario else r"(?:estimate|score|number)"
    for word, claimed in ((_UP, 1), (_DOWN, -1)):
        for match in re.finditer(rf"\b{word}\s+(?:\w+\s+){{0,3}}{subject}\b|\b{subject}\s+(?:\w+\s+){{0,3}}{word}\b", sentence, re.IGNORECASE):
            denied = bool(_NOT.search(sentence[: match.start()])) or bool(re.search(r"\b(?:not|never)\b|n't\b", match.group(0)))
            if (claimed == direction) if denied else (claimed != direction):
                return True
    return False


def first_unsupported_figure(text: str, known: str) -> str | None:
    """The first figure given as the patient's risk that is not in `known` (page context, excerpts, conversation)."""
    allowed = set(BAND_CUT_OFFS)
    numbers = re.findall(r"(\d+(?:\.\d+)?)\s*(?:%|per ?cent)", known) + re.findall(r'risk_score"?: "?(\d+(?:\.\d+)?)', known)
    numbers += re.findall(r"\b(\d+) (?:out of|in) \d+", known)
    for number in numbers:
        allowed |= {f"{float(number):g}", str(int(float(number) + 0.5))}
    for sentence in _SENTENCES.split(text):
        if not re.search(r"\byou(?:r|'re)?\b", sentence, re.IGNORECASE) or not re.search(rf"\b{_RISK}\b", sentence, re.IGNORECASE):
            continue
        for match in [*PERCENT.finditer(sentence), *FREQUENCY.finditer(sentence)]:
            digits = re.match(r"\d+(?:\.\d+)?", match.group(0))
            if digits is None or f"{float(digits.group(0)):g}" not in allowed:
                return match.group(0)
    return None


def may_be_a_figure(sentence: str) -> bool:
    """An unfinished sentence that holds, or may be about to finish, a figure: wait for its end before showing more of it."""
    return bool(re.search(rf"\d(?:[\d.,]*)\s*$|\b{_WORD}\s*$|\d+ (?:out|in|out of)\s*$", sentence, re.IGNORECASE) or PERCENT.search(sentence) or FREQUENCY.search(sentence))


def patient_zone() -> ZoneInfo:
    """Malaysia unless configured, as for reminders."""
    try:
        return ZoneInfo(os.getenv("REMINDER_DEFAULT_TIMEZONE") or "Asia/Kuala_Lumpur")
    except (KeyError, OSError, ValueError):
        return ZoneInfo("Asia/Kuala_Lumpur")


def patient_now() -> datetime:
    return datetime.now(patient_zone())


def to_patient_time(value: object) -> datetime | None:
    """A saved moment on the patient's clock, or None if it is not a usable time."""
    if not value:
        return None
    try:
        moment = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).astimezone(patient_zone())


def check_in_date(value: object) -> str | None:
    """"13 Dec 2026" on the patient's calendar, or None if there is no usable date."""
    local = to_patient_time(value)
    return f"{local.day} {local:%b %Y}" if local else None
