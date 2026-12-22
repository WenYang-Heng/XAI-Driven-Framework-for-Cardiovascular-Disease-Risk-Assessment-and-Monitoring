"""Questions that teach: is this about how the body works, or about the patient's own values? (stage 8, commit 14a)

"What does high cholesterol do to my arteries?" is general: the saved result stays out of it, whatever "my" suggests. "Is my
cholesterol high?" is personal. The rules only decide what the AI is given and how to pitch it; no answers are written here.
"""

import re

from app.services.chatbot_router import asks_to_simplify, normalise, route

# ---------- general or personal ----------

_CONCEPT = re.compile(
    r"^(?:(?:and|but|so|ok(?:ay)?|please|(?:can|could) you|tell me|explain|describe|i want to (?:know|understand)|help me understand)\W+(?:to me )?)*"
    r"(?:what (?:is|are|does|do|causes?|happens)\b|what's\b|how (?:does|do|is|are)\b(?! i\b)|why (?:is|are|does|do)\b(?! i\b)|(?:can|does|do|is|are)\b(?! (?:i|you|my|we)\b)|the difference\b|about\b"
    r"|(?:what|how|why) (?!(?:i|you|my|we|should|can|to|many|much|often|long)\b)\w+(?: \w+){0,4} (?:is|are|means?|works?|happens?|forms?|causes?|affects?|damages?)\b)"
)
_MEASURED = r"(?:cholesterol|ldl|hdl|triglycerides?|lipids?|blood pressure|bp|blood sugar|glucose|weight|bmi)"
_OWN = re.compile(
    rf"\bmine\b|\bmy (?:own |last |latest |saved |current |total |high |low |normal |bad |good |fasting )*(?:{_MEASURED}|risk|scores?|estimate|results?|check-?ins?|readings?|numbers?|levels?|values?|plan|actions?|smoking|diabetes)\b"
)
# "When my blood pressure is high" is about anyone whose blood pressure is high.
_ANYONE = re.compile(rf"\b(?:when|if|once) my {_MEASURED} (?:is|are|gets?|goes|stays?|rises?|becomes?)\b")


def about_their_own(message: str) -> bool:
    """Names one of the patient's own values, their result or their plan: "my cholesterol", not "my arteries"."""
    return bool(_OWN.search(_ANYONE.sub(" ", normalise(message))))


def is_concept(message: str) -> bool:
    """Asks what something in heart health is or how it works, with nothing of the patient's in it. "What's an easier version?"
    names no such subject: it is about the action before it."""
    return bool(_CONCEPT.search(normalise(message))) and not about_their_own(message) and route(message).intent == "education"


# ---------- total cholesterol, LDL and HDL ----------

TOTAL_ONLY = "total cholesterol; their LDL and HDL are not known"
_LIPID_PART = r"(?:ldl|hdl|triglycerides?|(?:bad|good) cholesterol)"
OWN_LIPID_PART = rf"^(?:is|are|was|were) my {_LIPID_PART}\b|\bwhat(?:'s| is| was| are)? my (?:\w+ )?{_LIPID_PART}(?: (?:level|number|reading|value|result))?s?[\s?.!]*$|\bdo i have (?:high|low|normal) {_LIPID_PART}\b"
_ABOUT_LIPID_PART = re.compile(rf"\b{_LIPID_PART}\b")
_CONDITIONAL = re.compile(r"\b(?:if|when|whether|may|might|could|can|cannot|can't|not|n't|unknown|how|check\w*|ask\w*|test\w*)\b|n't\b")
_THEIR_LIPID_PART = re.compile(rf"\byour (?:\w+ ){{0,2}}{_LIPID_PART}(?: cholesterol)?(?: (?:level|number|reading|result))?s? (?:is|are|was|were|looks?|seems?|appears?|falls?)\b", re.IGNORECASE)


def invents_ldl(text: str) -> bool:
    """States the patient's own LDL or HDL, which the app never has: "your LDL is normal", but not "ask if your LDL is high"."""
    return any(_THEIR_LIPID_PART.search(line) and not _CONDITIONAL.search(line.lower()) for line in re.split(r"(?<=[.!?])\s+|\n+", text))


# ---------- how to pitch the answer ----------


def about_lipid_part(message: str) -> bool:
    return bool(_ABOUT_LIPID_PART.search(normalise(message)))


def guidance(message: str, concept: bool, follow_up: bool) -> str | None:
    """How to teach this one, for the AI. None for a question that is not about understanding something. No figures in here: the
    number check would take them for figures the reply may use."""
    text = normalise(message)
    if asks_to_simplify(text):
        lines = [
            "They did not follow your last explanation. Explain the same idea again in a different way: shorter sentences, no medical words, and one picture from daily life you have not used yet.",
            "Do not repeat your earlier sentences and do not add new facts. Keep it shorter than before.",
        ]
    elif follow_up:
        lines = ["They want to go further on the same subject. Pick up where the earlier answer stopped, with the next part they have not heard: the cause, what happens next, or what it leads to. Do not repeat what was said."]
    elif concept:
        lines = ["Answer in the first sentence. Then take them through it step by step in plain sentences, in two or three short paragraphs: what it is, what happens inside the body, and what that can lead to. One picture from daily life may help. Name the medical word for it once, after explaining it."]
    else:
        return None
    if concept:
        lines.append("This is a general question. Do not mention this person's check-in, values, estimate or plan, and do not send them to a page of the app. No tips unless they asked for them, and no closing advice to see a doctor.")
    return " ".join(lines)


# ---------- finding the evidence ----------

# Guidelines are written for clinicians, so the patient's word is often not in them. Added to the keyword search only. Just the
# words that were seen to help: for smoking, weight, blood sugar and heart attacks they brought in unrelated passages.
_CLINICAL_WORDS = (
    (r"\barter(?:y|ies)\b|\bplaques?\b|\bclog\w*|\bblood vessels?\b", "atherosclerosis plaque arteries"),
    (r"\bcholesterol\b|\bldl\b|\bhdl\b|\blipids?\b", "LDL atherosclerosis"),
    (r"\bblood pressure\b|\bbp\b|\bhypertens\w*", "hypertension atherosclerosis"),
)


def clinical_words(message: str) -> str:
    text = normalise(message)
    return " ".join(words for pattern, words in _CLINICAL_WORDS if re.search(pattern, text))
