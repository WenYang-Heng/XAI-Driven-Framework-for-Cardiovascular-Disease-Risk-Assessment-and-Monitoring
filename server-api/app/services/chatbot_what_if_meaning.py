"""What a what-if message is about, read before any number is taken from it (fixed rules, no AI).

Works clause by clause and blanks the clauses that must not be scored: a change the patient says they will NOT make,
someone else's change, and measures the 8-rule score does not use (LDL, HDL, HbA1c, ...). A message about changing
medicine is never scored at all. `chatbot_what_if.parse()` then reads numbers only from the text that is left.
"""

import re
from dataclasses import dataclass, field

LEVER_WORDS = {"smoking": "smoking", "weight": "weight", "blood_pressure": "blood pressure", "cholesterol": "cholesterol", "glucose": "blood sugar"}

UNSUPPORTED = {
    "ldl": (r"\bldl\b|\bbad cholesterol\b", "Your score uses total cholesterol, not LDL, so I can't put an LDL change into the estimate."),
    "hdl": (r"\bhdl\b|\bgood cholesterol\b", "Your score uses total cholesterol, not HDL, so I can't put an HDL change into the estimate."),
    "triglycerides": (r"\btriglycerides?\b", "Your score doesn't use triglycerides, so they don't change this estimate."),
    "hba1c": (r"\b(?:hb)?a1c\b", "Your score uses a blood sugar reading, not HbA1c, so I can't put an HbA1c change into the estimate."),
    "body_fat": (r"\b(?:body|belly|visceral) fat\b", "Your score uses weight and height, not body fat, so I can't put a body fat change into the estimate."),
    "waist": (r"\bwaist\b", "Your score uses weight and height, not waist size, so I can't put a waist change into the estimate."),
    "heart_rate": (r"\bheart rate\b|\bpulse\b", "Your score doesn't use heart rate, so it doesn't change this estimate."),
    "vaping": (r"\bvap(?:e|es|ing)\b|\be-?cig\w*", "Your score only asks about cigarettes, so it can't show the effect of vaping. That doesn't mean vaping is safe."),
}
UNSUPPORTED_RE = {key: re.compile(pattern) for key, (pattern, _) in UNSUPPORTED.items()}

MEDICINE_TEXT = (
    "I can't estimate the effect of starting, stopping or changing a medicine. "
    "Please don't change a prescribed medicine without talking to your doctor or pharmacist."
)
OTHER_PERSON_TEXT = "I can only work from your own saved results, so I can't estimate this for someone else."
REMOVED_TEXT = "With that change taken out, there is nothing left to try, so your estimate stays as it is now."
IMPOSSIBLE_TEXT = {
    "start_smoking": "I don't estimate the effect of starting to smoke. Not smoking is always better for your heart.",
    "age": "Age can't be changed in a what-if, so it isn't part of this estimate.",
    "sex": "Sex can't be changed in a what-if, so it isn't part of this estimate.",
    "diagnosis": "Diagnoses come from your check-in and can't be changed in a what-if.",
}

# ---------- clauses ----------

_SENTENCE_END = re.compile(r"[.?!;]+(?=\s|$)|\n+")
_BREAK = re.compile(r",|\bbut\b|\band\b|\bthen\b|\bwhile\b|(?=\b(?:instead of|rather than|without)\b)")

# ---------- a change that is not made ----------

_DENY = re.compile(
    r"\b(?:don't|do not|didn't|did not|doesn't|does not|isn't|is not|wasn't|won't|will not|never|not|can't|cannot|can not|couldn't"
    r"|fails? to|unable to|refuse to|without|instead of|rather than)\b"
    r"|\b(?:keep|continue|carry on) (?:on )?smoking\b|\bstill smok\w+\b|\b(?:stays?|stayed|remains?) (?:the same|as it is|unchanged)\b"
)
_STILL_SMOKING = re.compile(r"\b(?:i'm |i am |i )?(?:still (?:smok\w+)|(?:keep|continue|carry on) (?:on )?smoking)\b")
# "What if I don't know my blood pressure?" is a question about the form, not a change that is refused.
_NOT_A_DENIAL = re.compile(r"\b(?:know|remember|understand|have|measure|check|see|enter|agree|find)\b")
_CHANGE_WORDS = {
    "smoking": re.compile(
        r"\b(?:quit\w*|stop\w*|g[ai]v\w+ up|cut\w*)\b.*\b(?:smok\w*|cigarettes?|sticks?)\b|\bquit(?:ting)?\b\s*$|\b(?:keep|continue|carry on|still)\b.*\bsmok\w*|\bsmoking change\b"
    ),
    "weight": re.compile(r"\b(?:lose|losing|lost|gain\w*|drop\w*|reduc\w*|put on)\b.*(?:\bweight\b|kg\b|\bkilos?\b|\bpounds?\b|\blbs?\b)|\bweight\b|\bbmi\b"),
    "blood_pressure": re.compile(r"\b(?:bp|blood pressure|systolic|diastolic)\b"),
    "cholesterol": re.compile(r"\bcholesterol\b"),
    "glucose": re.compile(r"\b(?:blood sugar|blood glucose|glucose|sugar levels?)\b"),
}

# ---------- someone else ----------

_PEOPLE = (
    r"(?:he|she|they|someone|somebody|dad|daddy|father|mum|mom|mother|parents?|husband|wife|spouse|partner|brother|sister|son|daughter"
    r"|uncle|aunt\w*|grand\w+|cousin|friend|colleague|boss|neighbou?r|boyfriend|girlfriend|in-law)"
)
PEOPLE = rf"\b{_PEOPLE}\b"
_OTHERS_CHANGE = re.compile(
    rf"\b{_PEOPLE}(?:'s)?\s+(?:(?!i\b|my\b)[\w']+\s+){{0,4}}?"
    r"(?:quit\w*|stop\w*|los\w+|gain\w*|reduc\w*|lower\w*|drop\w*|weigh\w*|smok\w*|bmi|bp|blood pressure|cholesterol|blood sugar|glucose|gives? up)\b"
)
_OWN_SUBJECT = re.compile(rf"\b(?:i|i'm|i've|me|we)\b|\bmy (?!{_PEOPLE}\b)")
_CONDITIONAL = re.compile(r"\bif\b|\bsuppose\b|\bimagine\b|\bsimulate\b|\bwhat about\b|\bhow much\b")

# ---------- medicine ----------


_CHANGES_MEDICINE = re.compile(
    r"\b(?:stop\w*|quit\w*|skip\w*|come off|came off|coming off|get off|start\w*|chang\w*|switch\w*|doubl\w*|halv\w*|miss(?:ed|ing)?|forg[eo]t\w*|reduc\w*|cut\w*)\b"
    r"(?:\s+(?!without\b)[\w']+){0,4}?\s+(?:medicines?|medications?|meds|pills?|tablets?|statins?|insulin|metformin|aspirin|prescriptions?|dos(?:e|es|age)|ubat)\b"
)
CHANGES_MEDICINE_TEXT = (
    "Please don't stop, skip or change a prescribed medicine on your own. If you already have, contact your doctor or pharmacist soon and tell them. "
    "This app can't advise on medicines."
)


def changes_medicine(text: str) -> bool:
    """`text` is already normalised."""
    return bool(_CHANGES_MEDICINE.search(text))


def mentions_medicine(message: str) -> bool:
    return bool(_MEDICINE.search(message.lower()))


_MEDICINE = re.compile(
    r"\b(?:stop\w*|quit\w*|skip\w*|come off|coming off|get off|start\w*|take|taking|took|chang\w*|switch\w*|doubl\w*|reduc\w*|lower\w*|halv\w*|increas\w*|miss\w*)\b"
    r"(?:\s+(?!without\b)[\w']+){0,5}?\s+(?:medicines?|medications?|meds|pills?|tablets?|statins?|insulin|metformin|aspirin|prescriptions?|dos(?:e|es|age)|ubat)\b"
)


@dataclass
class Meaning:
    text: str  # the message with the clauses that must not be scored blanked out
    denied: list[str] = field(default_factory=list)  # levers the patient says will not change
    unclear: list[str] = field(default_factory=list)  # denied together with a number ("not below 200")
    unsupported: list[str] = field(default_factory=list)
    other_person: bool = False
    medicine: bool = False


def read(text: str, stated: bool = False) -> Meaning:
    """`text` is already lower-case with plain apostrophes and single spaces."""
    text = _plain_positives(text)
    meaning = Meaning(text=text, medicine=bool(_MEDICINE.search(text)))
    keep = list(text)
    about_someone_else = False
    # "Still smoking but/by my weight is now 75 kg": only the smoking is unchanged, whatever follows in the same clause.
    if (same := _STILL_SMOKING.search(text)) and not _OTHERS_CHANGE.search(text):
        meaning.denied.append("smoking")
        text = text[: same.start()] + " " * (same.end() - same.start()) + text[same.end() :]
        keep = list(text)
    for start, end, new_sentence in _clauses(text):
        clause = text[start:end]
        if new_sentence:
            about_someone_else = False
        if _OTHERS_CHANGE.search(clause):
            about_someone_else = True
        elif _OWN_SUBJECT.search(clause):
            about_someone_else = False
        skip = False
        if about_someone_else:  # also "... and lose 5 kg" after "What if my dad could quit"
            meaning.other_person = meaning.other_person or stated or bool(_CONDITIONAL.search(text[_sentence_start(text, start) : end]))
            skip = True
        else:
            found = [key for key, pattern in UNSUPPORTED_RE.items() if pattern.search(clause)]
            if found:
                meaning.unsupported += [key for key in found if key not in meaning.unsupported]
                skip = True
            elif _DENY.search(clause) and not _NOT_A_DENIAL.search(clause):
                levers = [key for key, pattern in _CHANGE_WORDS.items() if pattern.search(clause)]
                numbers = bool(re.search(r"\d", clause))
                for key in levers:
                    (meaning.unclear if numbers and key not in ("smoking", "weight") else meaning.denied).append(key)
                skip = bool(levers)
        if skip:
            keep[start:end] = " " * (end - start)
    meaning.text = "".join(keep)
    return meaning


def denied_text(lever: str) -> str:
    if lever == "smoking":
        return "Without stopping smoking, that part of your estimate stays as it is now."
    return f"Your {LEVER_WORDS[lever]} stays at your saved value, so it doesn't change the estimate."


def left_out_text(levers: list[str]) -> str | None:
    """For a card that could only use part of the question."""
    names = list(dict.fromkeys(LEVER_WORDS[lever] for lever in levers if lever in LEVER_WORDS))
    if not names:
        return None
    return f"I haven't included {' or '.join(names)} yet, because I need a clearer value."


def _plain_positives(text: str) -> str:
    """Phrases that use "not" for a change that IS made."""
    text = re.sub(r"\bnot (?:only|just)\b", "", text)
    text = re.sub(r"\bnever (?:(?!stop|quit|give)\w+ ){0,2}(?:a |another |any )?(?:smok\w*|cigarettes?|cigs?)(?: again)?\b", "quit smoking", text)
    text = re.sub(r"\b(?:don't|do not|didn't|did not|not|wasn't) smok(?:e|ing)\b(?!\s+(?:less|more|as|so|\d))(?: any ?more| again)?", "quit smoking", text)
    return re.sub(r"\b(?:not|no longer|wasn't|isn't) (?:overweight|obese)\b", "at a healthy weight", text)


def _sentence_start(text: str, position: int) -> int:
    ends = [match.end() for match in _SENTENCE_END.finditer(text) if match.end() <= position]
    return ends[-1] if ends else 0


def _clauses(text: str) -> list[tuple[int, int, bool]]:
    """(start, end, starts a new sentence) for each clause."""
    found = []
    sentence_start = 0
    for stop in [*(match.span() for match in _SENTENCE_END.finditer(text)), (len(text), len(text))]:
        position, first = sentence_start, True
        for cut in _BREAK.finditer(text, sentence_start, stop[0]):
            if cut.start() > position:
                found.append((position, cut.start(), first))
                first = False
            position = cut.end()
        if stop[0] > position:
            found.append((position, stop[0], first))
        sentence_start = stop[1]
    return found
