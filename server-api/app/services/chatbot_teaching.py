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
TOTAL_AND_HDL = "total cholesterol; their LDL is not known, and the app reads their HDL back itself"
_LIPID_PART = r"(?:ldl|hdl|triglycerides?|(?:bad|good) cholesterol)"
OWN_LIPID_PART = rf"^(?:is|are|was|were) my {_LIPID_PART}\b|\bwhat(?:'s| is| was| are)? my (?:\w+ )?{_LIPID_PART}(?: (?:level|number|reading|value|result))?s?[\s?.!]*$|\bdo i have (?:high|low|normal) {_LIPID_PART}\b"
_ABOUT_LIPID_PART = re.compile(rf"\b{_LIPID_PART}\b")

# A claim has three parts: whose ("your", "you have"), which part (LDL, HDL, triglycerides), and how it is ("is high", "of 130").
# Without the last it says nothing about the patient: "lower your LDL". The app has no such value, so after "your LDL is" anything
# is refused that is not on the short list of _MAY_BE_SAID; _STATE is only for wordings without that opening.
_PART = r"(?:non-)?(?:ldl|hdl|low-density lipoprotein|high-density lipoprotein|triglycerides?|(?:bad|good) cholesterol)(?:-c)?(?: cholesterol)?(?: (?:levels?|numbers?|readings?|results?|values?))?"
_PARTS = rf"{_PART}(?:,? (?:and|or) (?:your )?(?:{_PART}|total cholesterol))?"
_STATE = (
    r"(?:high|higher|highest|low|lower|lowest|normal|abnormal|fine|(?:good|bad)(?! cholesterol)|great|ok|okay|healthy|unhealthy|safe|raised|elevated|increased|reduced|borderline|optimal|ideal|perfect|excellent|poor|better|worse|improv\w+"
    r"|above|below|under|over|within|in range|in the (?:red|green|clear)|on target|controlled|too much|too little|(?:a|the) (?:\w+ )?(?:problem|concern|worry)|outside|(?:[\w-]+ ){0,3}(?:ranges?|targets?|limits?|goals?)|raising|causing|driving|contributing|damaging|building|clogging|\d[\d.]*|(?:too|as well)(?=[.!,]|$))(?![\w-])"
)
_IS = r"(?:'s|(?: (?:probably|likely|certainly|clearly|also|already|definitely))?(?: (?:must be|is|are|was|were|has been|have been|being|looks?|looked|seems?|seemed|appears?|appeared|remains?|stays?|falls?|sits?|came|comes|reads?)(?:n't)?))"
_MAY_BE_SAID = (
    r"(?:known|unknown|measured|calculated|recorded|saved|stored|shown|listed|included|available|tested|checked|asked|missing|made|carried|found|separate|different|important|part|one|two|what|on|worth|something|the|your)\b"
)
_WHOSE = r"\byour (?:(?!arter|blood\b|bod|heart|liver|vessel|your\b|is\b|are\b|was\b|were\b)[\w-]+,? ){0,4}"
_ANYTHING_ELSE = rf"(?: exceeds?\b| (?:is|are|was|were|has|have|needs?|looks?|seems?|appears?|remains?)(?:n't)?(?!(?: (?:not|been|also|only|just|still|never|\w+ly))* {_MAY_BE_SAID}) [\w-])"
_CLAIMS = tuple(re.compile(pattern) for pattern in (
    rf"{_WHOSE}{_PARTS},?{_ANYTHING_ELSE}",
    rf"{_WHOSE}{_PARTS},?{_IS}(?: (?!because|when|if)[\w-]+){{0,4}}? {_STATE}",
    rf"\byour (?:[\w-]+ ){{0,3}}{_PARTS}(?: (?:of|at) (?:about |around )?|: ?){_STATE}",
    rf"\byour (?:[\w-]+ )?{_STATE} (?:[\w-]+ ){{0,2}}?{_PART}",
    rf"\byou(?:'ve| (?:\w+ )?(?:have|had))(?: [\w-]+){{0,3}}? {_STATE} (?:[\w-]+ ){{0,3}}?{_PART}",
    rf"\byour (?:results?|check-?in|test|assessment|numbers?) (?:shows?|showed|says?|said|means?|suggests?|indicates?)(?: [\w-]+){{0,3}}? (?:{_STATE} (?:[\w-]+ ){{0,2}}?{_PART}|{_PART}(?: [\w-]+){{0,2}}? {_STATE})",
    rf"\b(?:no (?:problem|concern|issue|worry)|nothing wrong)s? (?:with|about) your {_PART}",
    rf"\b{_PARTS} (?:levels? )?in your (?:blood|case|body|results?|check-?in){_IS}(?: [\w-]+){{0,3}}? {_STATE}",
    rf"\b{_PARTS}{_IS}(?: [\w-]+){{0,3}}? {_STATE}(?: [\w-]+){{0,3}} (?:for you|in your (?:blood|case|body|results?|check-?in))\b",
))
# "LDL is the bad kind. Yours is normal." and "Your LDL is not known, but it is probably normal."
_YOURS = re.compile(rf"\byours(?:{_ANYTHING_ELSE}|{_IS}(?: [\w-]+){{0,4}}? {_STATE})")
_IT = re.compile(rf"\b(?:it|they){_IS}(?: (?!because|when|if|not known)[\w-]+){{0,3}}? {_STATE}(?! (?:to|for|that|if|when|idea|way|question|thing)\b)")
_YOUR_PART = re.compile(rf"\byour (?:[\w-]+ ){{0,2}}{_PART}\b")
_DOING_SOMETHING = re.compile(r"\b(?!meaning|showing|suggesting|indicating)\w+ing $")  # "lowering your LDL is good for you"
# What comes before the claim in its own clause can make it no claim: "if your LDL is high", "it does not mean your LDL is normal".
_OPENS_A_CLAUSE = re.compile(r"[,;:]|\b(?:but|so|because|since|although|though|however|therefore)\b")
_NOT_CLAIMED = re.compile(
    r"\b(?:if|when|whenever|whether|unless|once|until|what|how|suppose|imagine|in case|even if)\b"
    r"|(?:\b(?:not|cannot|never|nothing)|n't)\b(?: [\w-]+){0,4} (?:mean|tell|show|say|prove|know|confirm|guarantee|assume|suggest)\w*\b"
)
_PART_WORD = re.compile(rf"\b{_PART}\b")
_MAY_BECOME_A_CLAIM = re.compile(rf"\b{_PART}\b|\byours\b|\byou(?:'ve| (?:\w+ )?(?:have|had))\b|\byour (?:{_STATE}|results?|check-?in|test|assessment|numbers?)|\bno (?:problem|concern|issue|worry)|\bnothing wrong")


def _plain(text: str) -> str:
    """Lower case, without the marks a reply puts around a word: **LDL**, LDL ("bad") cholesterol."""
    text = re.sub(r"\bLDL\W{1,3}bad\W{1,3}(?=cholesterol)|\bHDL\W{1,3}good\W{1,3}(?=cholesterol)", lambda match: match.group()[:3] + " ", text, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", re.sub(r"[*_\"“”()`]", "", text.lower().replace("’", "'"))).strip()


def may_become_a_claim(sentence: str, before: str) -> bool:
    """An unfinished sentence that could still turn out to state the patient's LDL: not shown until it is whole and checked.
    `before`: all of the reply before it, shown or not ("Your LDL matters too." makes "It" about their LDL)."""
    line = _plain(sentence)
    return bool(_MAY_BECOME_A_CLAIM.search(line)) or (bool(re.search(r"\b(?:it|they)\b", line)) and bool(_YOUR_PART.search(_plain(before))))


def invents_ldl(text: str) -> bool:
    """States how the patient's own LDL, HDL or triglycerides are, which the app never knows: "your LDL is high and can damage
    arteries", but not "if your LDL is high", "your LDL may be high" or "your LDL is not known"."""
    before = ""
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        line = _plain(sentence)
        claims = [match for pattern in _CLAIMS for match in pattern.finditer(line)]
        if _PART_WORD.search(before) and "total" not in before:
            claims += _YOURS.finditer(line)
        claims += [match for match in _IT.finditer(line) if _YOUR_PART.search(f"{before} {line[: match.start()]}")]
        for match in claims:
            opened = max((found.end() for found in _OPENS_A_CLAUSE.finditer(line, 0, match.start())), default=0)
            if not _NOT_CLAIMED.search(line[opened:match.start()]) and not _DOING_SOMETHING.search(line[: match.start()]):
                return True
        before = line or before
    return False


def about_lipid_part(message: str) -> bool:
    return bool(_ABOUT_LIPID_PART.search(normalise(message)))


# ---------- how to pitch the answer ----------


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
        lines = ["Answer in the first sentence. Then take them through it step by step in plain sentences, in two or three short paragraphs: what it is, what happens inside the body, and what that can lead to. After you have explained something in plain words, give its medical name so they learn it (for example \"these deposits are called plaque\"). Compare it with something from daily life only if that makes it clearer."]
    else:
        return None
    if concept:
        lines.append("This is a general question. Do not mention this person's check-in, values, estimate or plan, and do not bring up the app, what it measures or what it leaves out. No tips unless they asked for them, and no closing advice to see a doctor.")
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
