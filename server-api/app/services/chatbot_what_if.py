"""What-if questions in the patient chatbot: a rule-based parser (no AI) and the scenario builder.

`parse()` turns a message into changes ("levers") for the 5 changeable rules of the 8-rule score:
smoking (quit only), weight, blood pressure, total cholesterol and blood sugar. It returns None for anything
that is not a what-if, so the chatbot answers it as before. Numbers always come from the simulator
(`simulator.simulate`); nothing here estimates risk.

Design: docs/chatbot-what-if.md. Same rules as the simulator: age, sex and diagnoses are fixed, smoking can
only stop, values stay inside what `PatientAssessmentRequest` accepts. What is denied, about someone else, about medicine
or not used by the score is taken out first (`chatbot_what_if_meaning`); anything unclear asks instead of guessing.
"""

import math
import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from app.models import PatientAssessmentRequest, PatientSimulationRequest
from app.services import chatbot_what_if_meaning as meaning_rules
from app.services.chatbot_text import normalise as _normalise
from app.services.lab_units import CHOLESTEROL_MG_PER_MMOL, GLUCOSE_MG_PER_MMOL, cholesterol_text, glucose_text
from app.services.patient_targets import (
    BMI_GOAL,
    CARD_CUT_OFFS,
    CHOLESTEROL_CUT_OFF,
    bmi_for,
    bp_target_for,
    weight_for_bmi,
)

LEVERS = ("smoking", "weight", "blood_pressure", "cholesterol", "glucose")
UNSCORED = ("activity", "salt", "diet", "alcohol", "sleep", "stress")
CATEGORIES = ("normal", "above_normal", "well_above_normal")
WEIGHT_CATEGORIES = ("healthy", "overweight", "obese")

# Plausible ranges; anything outside asks the patient to check the number (API limits are wider).
WEIGHT_RANGE = (30.0, 250.0)
BMI_RANGE = (15.0, 60.0)
SYSTOLIC_RANGE = (70.0, 260.0)
DIASTOLIC_RANGE = (40.0, 140.0)
CHOLESTEROL_RANGE = (80.0, 500.0)
GLUCOSE_RANGE = (40.0, 500.0)
MAX_WEIGHT_CHANGE_KG = 60.0
MAX_WEIGHT_CHANGE_PCT = 40.0


class InvalidLevers(ValueError):
    """Levers sent back by the client failed validation (unknown key, bad value, or e.g. "start smoking")."""


@dataclass(frozen=True)
class Clarification:
    lever: str  # a lever key, or "scenario" for whole-message issues
    # vague | cut_down | ambiguous_number | out_of_range | impossible | needs_both_numbers | height_unknown | weight_unknown
    # | baseline_unknown | which_number (value: the change) | add_or_replace (value: the new change, other: both together) | invalid
    reason: str
    value: float | None = None
    other: float | None = None


@dataclass(frozen=True)
class Chip:
    label: str
    message: str


CHOLESTEROL_CHIP = Chip(f"Cholesterol below {CHOLESTEROL_CUT_OFF}", f"What if my cholesterol drops below {CHOLESTEROL_CUT_OFF}?")


@dataclass
class ParsedWhatIf:
    levers: dict[str, dict[str, Any]] = field(default_factory=dict)
    glucose_mgdl: float | None = None  # the number behind the glucose range, for the Tehran model
    best_achievable: bool = False
    unscored: list[str] = field(default_factory=list)
    clarify: list[Clarification] = field(default_factory=list)
    impossible: list[str] = field(default_factory=list)  # start_smoking | age | sex | diagnosis
    salt_substitute: bool = False
    merged: bool = False
    # Patient-facing sentences: what was not used in the estimate, and why.
    explanations: list[str] = field(default_factory=list)
    # The message must not be scored at all (medicine, only about someone else, an unclear change to the last scenario).
    blocked: bool = False
    # Nothing changes: the patient said they would not make the change, or took out the only one.
    unchanged: bool = False
    # A change stated without asking anything ("my bp is 128/82"): the chat asks before it scores it.
    offered: bool = False

    @property
    def needs_score(self) -> bool:
        """Only scored changes (or the best achievable) call the simulator; unscored habits never do."""
        return (bool(self.levers) or self.best_achievable) and not self.blocked


# ---------- intent ----------

STRONG_INTENT = re.compile(
    r"\bwhat if\b|\bwhat about\b|\bif i\b|\bif my\b|\bsuppose\b|\bimagine\b|\bsimulate\b"
    r"|\bwhat (?:would|will) happen\b|\bwhat happens\b"
    r"|\bhow (?:much )?(?:would|will|could)\b.*\b(?:risk|score|chance|estimate)\b"
    r"|\bbest (?:i|i'd|i would) (?:can |could )?(?:reach|get|do|achieve)\b|\bbest (?:possible|case|achievable)\b"
    r"|\blowest (?:possible|i can|i could)\b"
)
# Trying something out, in any words: with one of these, a change that can be read is scored at once.
HYPOTHETICAL = re.compile(
    r"\b(?:pretend|picture|calculate|assum(?:e|ing)|suppos(?:e|ing)|imagine|let's say|say (?:i|my|that)|as if|re-?run|re-?calculate|simulate|try (?:it )?with)\b"
    r"|\b(?:risk|score|estimate|result) (?:if|when) (?:i|my)\b|\bhow about\b.*\d|\bthen (?:how|what)\b"
    r"|\bshow me (?:the|my) (?:result|risk|score|estimate|number)\b|\b(?:what|how|where) (?:would|will|does|do|could|might) (?:that|this|it|i|my|the)\b.*\b(?:risk|score|estimate|number|leave|land|shift|look|do)\b"
    r"|\b(?:does|would|will) (?:that|this|it) (?:shift|change|move|help|lower|affect)\b"
)
WEAK_INTENT = re.compile(
    r"\blose\b|\bdrop(?:s|ped)?\b|\bget (?:my |it )?(?:\w+ )?(?:down )?to\b|\bbring\b|\breach\b|\bquit\b"
    r"|\bstop smoking\b|\bgive up\b|\bcut (?:down|back)\b|\blower\b|\breduce\b|\bgain\b|\bweigh\b"
)
INFORMATIONAL = re.compile(
    r"\bwhy\b|\btold me\b|\badvised\b|\bsaid\b|\bshould i\b|\bhow (?:do|can|to|should)\b|\bwhat is\b|\bwhat's\b"
    r"|\bwhat are\b|\bis (?:it|this|that|\d)|\bis my\b|\bdoes\b|\bdo i need\b|\bmean(?:s|ing)?\b|\bexplain\b"
    r"|\btips?\b|\bways? to\b|\badvice\b"
)
# "Should I exercise if my BP is high?" asks for advice: a question opener wins over "if my" unless the
# message also says "what if", "suppose", "imagine", "simulate" or asks how much the risk would change.
ADVICE_QUESTION = re.compile(r"^(?:should|can|could|is|are|do|does|why|when|how (?:do|can|should|to|often|long))\b")
EXPLICIT_WHAT_IF = re.compile(rf"\bwhat if\b|\bhow much would\b|{HYPOTHETICAL.pattern}")

REFINEMENT = re.compile(
    r"\balso\b|\bas well\b|\band if i\b|\band what if\b|\binstead\b|\bwhat about adding\b|\bplus\b|\bon top\b"
    r"|\badditionally\b|\btogether with\b|^and\b|\bmake it\b|\banother \d|\d\s*\w* more\b"
    r"|\bwithout (?:quitting|stopping|losing|gaining|lowering|reducing|changing|the)\b"
)
MORE = re.compile(r"\banother\b|\bmore\b|\bfurther\b|\badditional\b|\bextra\b")
INSTEAD = re.compile(r"\binstead\b|\bmake it\b")

NUM = r"(\d+(?:\.\d+)?)"
BELOW = r"(below|under|<|less than)?\s*"

# ---------- relative changes and ranges ----------

UNIT = r"(%|percent|per cent|mg/?dl|mmol(?:/l)?|kgs?|kilos?|kilograms?|lbs?|pounds?|mmhg|points?)"
CHANGE_BY = re.compile(rf"\bby (?:about |around |another |a further )?{NUM}\s*{UNIT}?")
CHANGE_AFTER = re.compile(rf"\b{NUM}\s*{UNIT}?\s*(?:points? )?(?:lower|less|lighter|higher|more|heavier)\b")
CHANGE_DOWN = re.compile(rf"\b(?:down|up|drop\w*|f[ae]ll\w*|ris\w+|rose|lower\w*|reduc\w*|rais\w*|increas\w*)\s+{NUM}\s*(points?|mg/?dl|mmol(?:/l)?|mmhg)")
CHANGE_PCT = re.compile(rf"\b{NUM}\s*(%|percent|per cent)")
DOWN = re.compile(r"\b(?:drop\w*|lower\w*|reduc\w*|decreas\w*|fall\w*|fell|down|less|lighter|cut\w*|los\w+|lost|improv\w*)\b")
UP = re.compile(r"\b(?:up|increas\w*|ris\w+|rose|rais\w+|higher|gain\w*|heavier|more|worse\w*)\b")
FROM_TO = re.compile(r"\bfrom\s+\d+(?:\.\d+)?(?:\s*(?:/|over)\s*\d+)?\s*(?:%|mg/?dl|mmol(?:/l)?|kgs?|kilos?|kilograms?|lbs?|pounds?|mmhg)?\s+(?:down |up )?to\b")
BETWEEN = re.compile(rf"\bbetween\s+{NUM}\s*(?:kgs?|kilos?|%)?\s+and\s+{NUM}")
RANGE = re.compile(rf"\b{NUM}\s*(?:kgs?|kilos?|%)?\s*(?:-|–|to|or)\s*{NUM}\b\s*{UNIT}?(?!\s*(?:minutes?|mins?|hours?|days?|weeks?|months?|years?|times|/))")
CLAUSE_BREAK = re.compile(r"[,;?!]|\band\b|\bbut\b|\bthen\b")

# ---------- smoking ----------

SMOKING_WORD = r"(?:smok\w*|cigarettes?|cigs?|sticks?|vap\w*)"
START_SMOKING = re.compile(r"\b(?:start|begin|take up|go back to)\s+smoking\b|\bsmoke more\b")
QUIT_SMOKING = re.compile(
    rf"\b(?:quit|quitting|stop|stopping|stopped|g[ai]v(?:e|en|ing) up|chuck\w*|ditch\w*|drop(?:ped|ping)?|kick\w*|off)\b(?:\s+\w+){{0,2}}?\s+{SMOKING_WORD}|\bwithout (?:the |my |any )?(?:cigarettes?|cigs?|smoking)\b"
    rf"|\b{SMOKING_WORD}\b(?:\s+\w+){{0,2}}?\s+(?:quit|stop(?:ped)?)\b"
    r"|\bsmoke-?free\b|\bnon-?smoker\b|\bsmoking no more\b|\bno more (?:smoking|cigarettes?|cigs?)\b|\bno longer (?:a )?smok\w*|\bquit completely\b"
)
CUT_DOWN = re.compile(
    rf"\b(?:cut (?:down|back)|reduce|smoke less|fewer|less|half|halve)\b(?:\s+(?:to|on|my|the|number of|\d+))*\s+{SMOKING_WORD}"
    rf"|\bsmok\w* (?:only |just )?(?:less|fewer|half)\b|\bsmok\w*\b(?:\s+\w+){{0,2}}?\s+half as much\b"
    rf"|\b{SMOKING_WORD}\s+(?:reduced|fewer|less|in half)\b"
    rf"|\b(?:only|just)\s+\d+\s+{SMOKING_WORD}|\b\d+\s+{SMOKING_WORD}\s+(?:a|per)\s+day\b"
    rf"|\binstead of quitting\b|\b(?:only|just) smoke\s+\d+\b|\bsmok\w*\s+\d+\s+{SMOKING_WORD}"
)
# "If I quit, what happens?": quit with no object means smoking (quitting anything else names it).
BARE_QUIT = re.compile(r"\bquit\b(?=\s*(?:$|[,.?!]|and\b|then\b|what\b|how\b))")

# ---------- weight ----------

KG = r"(?:kg|kgs|kilo|kilos|kilograms?)"
LB = r"(?:lb|lbs|pounds?)"
LOSE_KG = re.compile(rf"\b(?:lose|losing|lost|drop(?:ped|ping)?|shed(?:ding)?|cut(?:ting)?)\s+(?:about |around |another |a further )?{NUM}\s*{KG}\b")
LOSE_LB = re.compile(rf"\b(?:lose|losing|lost|drop(?:ped|ping)?|shed(?:ding)?)\s+(?:about |around |another |a further )?{NUM}\s*{LB}\b")
LOSE_PCT = re.compile(rf"\b(?:lose|losing|lost|drop(?:ped|ping)?|shed(?:ding)?|cut(?:ting)?)\s+(?:about |around )?{NUM}\s*(?:%|percent|per cent)")
GAIN_KG = re.compile(rf"\b(?:gain|gained|put on)\s+(?:about |around |another )?{NUM}\s*{KG}\b")
GAIN_LB = re.compile(rf"\b(?:gain|gained|put on)\s+(?:about |around |another )?{NUM}\s*{LB}\b")
GAIN_PCT = re.compile(rf"\b(?:gain|gained|put on)\s+(?:about |around )?{NUM}\s*(?:%|percent|per cent)")
ABS_KG = re.compile(rf"\b{NUM}\s*{KG}\b(?!\s+of\s+(?!my\b|body\b))")  # not "3 kg of rice"
ABS_LB = re.compile(rf"\b{NUM}\s*{LB}\b(?!\s+of\s+(?!my\b|body\b))")
WEIGHT_WORD = re.compile(r"\bweigh(?:t|s|ed|ing)?\b")
WEIGHT_NO_UNIT = re.compile(rf"\bweigh(?:t|s|ed|ing)?\b(?:\s+(?!in\b|by\b)[a-z]+){{0,3}}?\s+{NUM}\b(?!\s*(?:kg|kilo|lb|pound|%|percent|times|days?|weeks?|months?|years?|\.\d))")
BMI_VALUE = re.compile(
    rf"\bbmi\b(?:\s+(?!by\b|or\b|and\b)[a-z']+){{0,4}}?\s*{BELOW}{NUM}"
)
HEALTHY_WEIGHT = re.compile(r"\b(?:healthy|normal|ideal|good)\s+(?:body\s+)?weight\b|\bno longer overweight\b|\bnot overweight\b")
WEIGHT_VAGUE = re.compile(
    r"\b(?:lose|losing|lost|drop|shed|reduce|cut)\b(?:\s+\w+){0,3}\s+(?:weight|kilos?|kg|pounds)\b|\bslimmer\b|\bthinner\b|\bslim(?:med)? down\b|\b(?:heavier|lighter|fatter|chubbier)\b"
    r"|\blose weight\b|\bweight loss\b|\b(?:gain|put on)\s+(?:\w+\s+){0,2}weight\b|\bweight (?:changes?|changed|goes (?:up|down)|went (?:up|down)|increases?|decreases?|rises?|drops?|falls?|improves?|gets? (?:\w+ ){0,2}(?:better|worse))\b"
)

# ---------- blood pressure ----------

BP_WORD = r"(?:bp|blood pressure|pressure)"
BP_PAIR = re.compile(r"\b(\d{2,3})\s*(?:/|over)\s*(\d{2,3})\b")
BP_LINKER = r"(?:\s+(?:blood pressure|bp))?(?:\s+(?:number|reading))?(?:\s+(?:of|to|at|is|be|was|drops?(?:\s+to)?|down to|=))?\s*"
PART = r"(?:(bottom|lower|top|upper)(?: (?:blood pressure|bp))? (?:number|reading|figure)|(diastolic|dbp|systolic|sbp))"
BP_PART = re.compile(rf"\b{PART}\b")
DIASTOLIC = re.compile(rf"\b(?:bottom|lower|diastolic|dbp|second)\b{BP_LINKER}{BELOW}(\d{{2,3}})\b")
SYSTOLIC = re.compile(rf"\b(?:top|upper|systolic|sbp|first)\b{BP_LINKER}{BELOW}(\d{{2,3}})\b")
BP_TARGET = re.compile(rf"\b{BP_WORD}\b.*\btarget\b|\btarget\b.*\b{BP_WORD}\b|\bbp target\b")
BP_SINGLE = re.compile(rf"\b{BP_WORD}\b\D{{0,20}}?\b(\d{{2,3}})\b")
BP_VAGUE = re.compile(
    rf"\b(?:lower|reduce|bring down|control|better|normal|improve|drop)\b(?:\s+\w+){{0,2}}\s+{BP_WORD}\b"
    rf"|\b{BP_WORD}\b(?:\s+\w+){{0,2}}\s+(?:down|lower|normal|controlled|under control|better|drops|dropped|falls|fell|improves|improved)\b"
    rf"|\b{BP_WORD} (?:changes?|changed|goes (?:up|down)|went (?:up|down)|increases?|decreases?|rises?|drops?|falls?|improves?|gets? (?:\w+ ){{0,2}}(?:better|worse))\b"
)

# ---------- cholesterol ----------

CHOL_WORD = r"(?:total\s+)?(?:cholesterol|chol)"
CHOL_VALUE = re.compile(rf"\b{CHOL_WORD}\b(?:\s+[a-z]+){{0,3}}?\s*{BELOW}{NUM}\s*(mg/?dl|mmol(?:/l)?)?")
CHOL_NORMAL = re.compile(rf"\b{CHOL_WORD}\b(?:\s+\w+){{0,3}}\s+(?:normal|healthy|good|ok|okay|fine)\b|\b(?:normal|healthy|good)\s+{CHOL_WORD}\b")
CHOL_ABOVE = re.compile(rf"\b{CHOL_WORD}\b(?:\s+\w+){{0,3}}\s+(?:borderline|above normal|slightly high)\b")
CHOL_VAGUE = re.compile(rf"\b(?:lower|reduce|bring down|drop|improve|better)\b(?:\s+\w+){{0,2}}\s+{CHOL_WORD}\b|\b{CHOL_WORD}\b(?:\s+\w+){{0,2}}\s+(?:down|lower|better)\b|\b{CHOL_WORD} (?:changes?|changed|goes (?:up|down)|went (?:up|down)|increases?|decreases?|rises?|drops?|falls?|improves?|gets? (?:\w+ ){{0,2}}(?:better|worse))\b")

# ---------- blood sugar ----------

GLUCOSE_WORD = r"(?:blood sugar|blood glucose|glucose|sugar levels?|sugar readings?|my sugar)"
GLUCOSE_VALUE = re.compile(rf"\b{GLUCOSE_WORD}\b(?:\s+[a-z]+){{0,3}}?\s*{BELOW}{NUM}\s*(mg/?dl|mmol(?:/l)?)?")
GLUCOSE_NORMAL = re.compile(
    rf"\b{GLUCOSE_WORD}\b(?:\s+\w+){{0,4}}\s+(?:normal|healthy|good|ok|okay|fine|controlled|under control|out of the diabetes range|below the diabetes range)\b"
    rf"|\b(?:normal|healthy|good|controlled)\s+{GLUCOSE_WORD}\b"
)
GLUCOSE_ABOVE = re.compile(rf"\b{GLUCOSE_WORD}\b(?:\s+\w+){{0,4}}\s+(?:above normal|prediabet\w*|borderline)\b")
GLUCOSE_VAGUE = re.compile(rf"\b{GLUCOSE_WORD} (?:\w+ )?(?:better|worse|lower|higher)\b|\b(?:lower|reduce|bring down|control|improve|better)\b(?:\s+\w+){{0,2}}\s+{GLUCOSE_WORD}\b|\b{GLUCOSE_WORD} (?:changes?|changed|goes (?:up|down)|went (?:up|down)|increases?|decreases?|rises?|drops?|falls?|improves?|gets? (?:\w+ ){{0,2}}(?:better|worse))\b")

# ---------- other ----------

BEST = re.compile(
    r"\bbest (?:i|i'd|i would) (?:can |could )?(?:reach|get|do|achieve)\b|\bbest (?:possible|case|achievable)\b"
    r"|\blowest (?:possible|i can|i could)\b|\bdo everything\b|\ball (?:of )?(?:the )?changes\b|\bfix everything\b"
)
UNSCORED_PATTERNS = {
    "activity": re.compile(r"\b(?:walk\w*|exercis\w*|gym|jog\w*|run|running|swim\w*|cycl\w*|active|activity|workouts?|steps|sports?|yoga)\b"),
    "salt": re.compile(r"\b(?:salt|salty|sodium|msg|kicap|soy sauce)\b"),
    "diet": re.compile(r"\b(?:diet|eat\w*|vegetables?|veg|fruits?|whole ?grains?|dash|fried|sugary|sugar|sweets?|teh tarik|nasi lemak|carbs?|rice|fast food)\b"),
    "alcohol": re.compile(r"\b(?:alcohol|beer|wine|liquor|toddy|stop drinking)\b"),
    "sleep": re.compile(r"\bsleep\w*\b"),
    "stress": re.compile(r"\b(?:stress\w*|meditat\w*|relax\w*)\b"),
}
SALT_SUBSTITUTE = re.compile(r"\bsalt substitutes?\b|\blow[- ]?sodium salt\b|\bpotassium salt\b")
IMPOSSIBLE_PATTERNS = {
    "age": re.compile(r"\byounger\b|\bbe \d+ again\b|\bmy age\b|\bif i (?:was|were) \d+\b(?!\s*(?:kgs?|kilos?|lbs?|pounds?|%))|\bturn \d+\b|\bif (?:i'm|i am) \d+ years\b|\bbecome \d+\b"),
    "sex": re.compile(r"\bif i (?:was|were|am) (?:a )?(?:woman|man|female|male)\b"),
    "diagnosis": re.compile(
        r"\b(?:no|not have|didn't have|did not have|without|cure|cured|remove|get rid of)\b(?:\s+\w+){0,3}\s+(?:diabetes|hypertension|diagnosis)\b"
        r"|\b(?:had|have|get|got|develop|developed|diagnosed with)\s+(?:\w+\s+)?(?:diabetes|hypertension)\b"
    ),
}


# A message that asks something, or is about a part of the app, is never taken as a stated change.
_ASKS = re.compile(r"^(?:who|what|why|how|when|where|which|is|are|am|do|does|did|can|could|should|will|would|may|any|give|tell|show|suggest|explain|help|got|please)\b|\?\s*$")
_APP_WORDS = re.compile(r"\b(?:remind\w*|alerts?|appointments?|book\w*|plan|actions?|goals?|app)\b")


def stated_change(message: str) -> ParsedWhatIf | None:
    """A change the message states without asking what it would do: "my bp is 128/82", "i lost weight", "my brother quit smoking".
    None when it asks something else, so education and app questions are left alone."""
    text = _normalise(message)
    if (_ASKS.search(text) and not HYPOTHETICAL.search(text)) or INFORMATIONAL.search(re.sub(r"\bis (?=\d)", "", text)) or _APP_WORDS.search(text):
        return None
    parsed = parse(message, stated=True)
    if parsed is None or not (parsed.levers or parsed.clarify or parsed.explanations):
        return None  # only habits the score does not use, or nothing
    if not parsed.levers and not re.search(rf"\b(?:i|i'm|i've|my)\b|{meaning_rules.PEOPLE}|\d", text):
        return None  # a topic ("best food to lower bp"), not something that happened to anyone
    parsed.offered = bool(parsed.levers)
    return parsed


def as_question(levers: dict[str, dict[str, Any]], glucose_mgdl: float | None = None) -> tuple[str, str]:
    """(the change in words, the what-if to send when the patient says yes). `glucose_mgdl`: the reading itself, for the Tehran model."""
    parts = []
    for lever, spec in levers.items():
        key, value = next(iter(spec.items()))
        if lever == "smoking":
            parts.append("quit smoking")
        elif lever == "weight":
            if key == "category":
                parts.append("get to a healthy weight")
            elif key == "bmi":
                parts.append(f"reach BMI {value:g}")
            elif key == "kg":
                parts.append(f"weigh {value:g} kg")
            else:
                parts.append(f"{'lose' if value < 0 else 'gain'} {abs(value):g}{'%' if key == 'delta_pct' else ' kg'}{' of my weight' if key == 'delta_pct' else ''}")
        elif lever == "blood_pressure":
            if spec.get("target"):
                parts.append("reach my blood pressure target")
            elif "systolic" in spec and "diastolic" in spec:
                parts.append(f"get my blood pressure to {spec['systolic']:g}/{spec['diastolic']:g}")
            elif key in ("systolic", "diastolic"):
                parts.append(f"get my {'top' if key == 'systolic' else 'bottom'} blood pressure number to {value:g}")
            else:
                parts.append(f"get my {'top' if key == 'delta_systolic' else 'bottom'} blood pressure number {'down' if value < 0 else 'up'} by {abs(value):g}")
        elif lever == "cholesterol":
            if key == "category":
                parts.append("get my cholesterol to normal" if value == "normal" else "have borderline cholesterol")
            elif key == "mgdl":
                parts.append(f"get my cholesterol to {cholesterol_text(value)}")
            else:
                parts.append(f"get my cholesterol {'down' if value < 0 else 'up'} by {f'{abs(value):g}%' if key == 'delta_pct' else cholesterol_text(abs(value))}")
        elif glucose_mgdl is not None:
            parts.append(f"have a blood sugar of {glucose_text(glucose_mgdl)}")
        else:
            parts.append({"normal": "get my blood sugar to normal", "above_normal": "have blood sugar above normal"}.get(value, "have blood sugar of 7.2 mmol/L"))
    joined = " and ".join(parts)
    return re.sub(r"\bmy\b", "your", joined), f"What if I {joined}?"


# Words that name a factor of the score, however the change is put.
_MENTIONS = {
    "smoking": re.compile(r"\b(?:smok\w*|cigar\w*|cigs?)\b"),
    "weight": re.compile(r"\b(?:weigh\w*|bmi|heavier|lighter|slimmer)\b"),
    "blood_pressure": re.compile(rf"\b{BP_WORD}\b|{PART}"),
    "cholesterol": re.compile(rf"\b{CHOL_WORD}\b"),
    "glucose": re.compile(rf"\b{GLUCOSE_WORD}\b"),
}


def parse(message: str, previous_levers: dict[str, Any] | None = None, from_chip: bool = False, stated: bool = False) -> ParsedWhatIf | None:
    """A what-if in the message, or None if it is not one (the chatbot then answers as usual).

    `previous_levers` (the last card's levers, sent back by the client) are merged only when the message
    refines that scenario ("also", "instead", "and if I", ...) or comes from a card chip; they are validated
    first and raise InvalidLevers if tampered with.
    """
    text = _normalise(message)
    asks_for_information = bool(INFORMATIONAL.search(text)) and not EXPLICIT_WHAT_IF.search(text)
    refines = bool(previous_levers) and (from_chip or (bool(REFINEMENT.search(text)) and not asks_for_information))
    if not (from_chip or refines or stated or _has_intent(text)):
        return None

    meaning = meaning_rules.read(text, stated)
    parsed = ParsedWhatIf()
    remaining = _drop_ranges(FROM_TO.sub("to", BETWEEN.sub(r"\1 to \2", meaning.text)), parsed)
    remaining = _parse_blood_pressure(remaining, parsed)
    remaining = _parse_smoking(remaining, parsed)
    remaining = _parse_weight(remaining, parsed)
    remaining = _parse_cholesterol(remaining, parsed)
    remaining = _parse_glucose(remaining, parsed)
    parsed.best_achievable = bool(BEST.search(meaning.text))
    _parse_unscored(remaining, parsed)
    for reason, pattern in IMPOSSIBLE_PATTERNS.items():
        if pattern.search(meaning.text):
            parsed.impossible.append(reason)
    for lever in meaning.denied + meaning.unclear:
        # "Quit smoking but don't quit", or "not below 200": ask, whatever else was read for that lever.
        if (lever in parsed.levers or lever in meaning.unclear) and not any(item.lever == lever for item in parsed.clarify):
            parsed.levers.pop(lever, None)
            parsed.clarify.append(Clarification(lever, "vague"))
    if parsed.levers and not from_chip and not (meaning.unsupported or meaning.other_person):
        # Never score part of a question in silence: a factor that is named but could not be read is asked about.
        settled = {*parsed.levers, *(item.lever for item in parsed.clarify), *meaning.denied, *meaning.unclear}
        parsed.clarify += [Clarification(lever, "vague") for lever, pattern in _MENTIONS.items() if lever not in settled and pattern.search(text)]
    denied = [lever for lever in dict.fromkeys(meaning.denied) if not any(item.lever == lever for item in parsed.clarify)]

    changes = bool(parsed.levers or parsed.best_achievable)
    found = (
        changes or parsed.unscored or parsed.clarify or parsed.impossible or denied or meaning.unsupported
        or meaning.medicine or meaning.other_person
    )
    if not found and not from_chip:
        return None

    parsed.blocked = meaning.medicine or (meaning.other_person and not changes)
    if meaning.medicine:
        parsed.explanations.append(meaning_rules.MEDICINE_TEXT)
    if meaning.other_person:
        parsed.explanations.append(meaning_rules.OTHER_PERSON_TEXT)
    parsed.explanations += [meaning_rules.UNSUPPORTED[key][1] for key in meaning.unsupported]
    parsed.explanations += [meaning_rules.IMPOSSIBLE_TEXT[key] for key in parsed.impossible]

    if refines:
        base = validate_levers(previous_levers or {})
        if not changes and not denied and (parsed.clarify or parsed.impossible or meaning.unsupported):
            parsed.blocked = True  # showing the last card again would look like an answer
        for lever in denied:
            base.pop(lever, None)
        new_levers = _combine(base, parsed, text, from_chip)
        parsed.levers = {**base, **new_levers}
        parsed.merged = True
        if denied and not parsed.levers and not parsed.best_achievable:
            parsed.unchanged = True
            parsed.explanations.append(meaning_rules.REMOVED_TEXT)
    else:
        parsed.explanations += [meaning_rules.denied_text(lever) for lever in denied]
        parsed.unchanged = bool(denied) and not changes
    return parsed


def _combine(base: dict[str, dict[str, Any]], parsed: ParsedWhatIf, text: str, from_chip: bool) -> dict[str, dict[str, Any]]:
    """New levers for a follow-up. "3 kg more" adds to the last scenario and "instead" replaces it; "also lose 3 kg" after
    "lose 5 kg" could mean either, so it asks."""
    levers = dict(parsed.levers)
    for lever, spec in list(levers.items()):
        key = next(iter(spec))
        previous = base.get(lever)
        if previous is None or not key.startswith("delta") or from_chip or INSTEAD.search(text):
            continue
        total = _added(previous, spec)
        if total is not None and MORE.search(text):
            try:
                levers[lever] = _validate_spec(lever, total)
                continue
            except InvalidLevers:
                question = Clarification(lever, "out_of_range")
        elif lever == "weight" and key == "delta_kg" and total is not None and "delta_kg" in total:
            question = Clarification(lever, "add_or_replace", spec["delta_kg"], total["delta_kg"])
        else:
            question = Clarification(lever, "vague")
        del levers[lever]
        parsed.clarify.append(question)
        parsed.blocked = parsed.blocked or not levers
    return levers


def _added(previous: dict[str, Any], change: dict[str, Any]) -> dict[str, Any] | None:
    """The last scenario's value with a further change on top, or None if the two can't be added."""
    if "delta_kg" in change:
        key = "delta_kg" if "delta_kg" in previous else "kg" if "kg" in previous else None
        return {key: round(previous[key] + change["delta_kg"], 1)} if key else None
    if "mgdl" in previous and "delta_mgdl" in change:
        return {"mgdl": float(round(previous["mgdl"] + change["delta_mgdl"]))}
    if "mgdl" in previous and "delta_pct" in change:
        return {"mgdl": float(round(previous["mgdl"] * (1 + change["delta_pct"] / 100)))}
    return None


def _has_intent(text: str) -> bool:
    if HYPOTHETICAL.search(text):
        return True
    if ADVICE_QUESTION.search(text) and not EXPLICIT_WHAT_IF.search(text):
        return False
    if STRONG_INTENT.search(text):
        return True
    return bool(WEAK_INTENT.search(text)) and not INFORMATIONAL.search(text)


def _consume(text: str, match: re.Match[str]) -> str:
    """Blank out a matched span so later levers do not read the same number twice."""
    return text[: match.start()] + " " * (match.end() - match.start()) + text[match.end() :]


def _below(word: str | None, value: float) -> float:
    return value - 1 if word else value


def _lab_mgdl(value: float, below: bool, mg_per_mmol: float | None) -> float:
    """A typed lab value in mg/dL (`mg_per_mmol` is None when it already was). "Below 5.2" is one step under it, 5.1
    mmol/L: 5.2 mmol/L is the score's cut-off itself, so taking off 1 mg/dL would leave the value on it."""
    step = (0.1 if mg_per_mmol else 1) if below else 0
    return (value - step) * (mg_per_mmol or 1)


def _in(value: float, bounds: tuple[float, float]) -> bool:
    return bounds[0] <= value <= bounds[1]


def _clause(text: str, position: int) -> tuple[int, int]:
    start, end = 0, len(text)
    for cut in CLAUSE_BREAK.finditer(text):
        if cut.end() <= position:
            start = cut.end()
        elif cut.start() >= position:
            end = cut.start()
            break
    return start, end


def _relative_change(text: str, subject: re.Pattern[str]) -> tuple[re.Match[str], float | None, str] | None:
    """A change by an amount ("drops by 20", "10% lower") in the same clause as `subject`: (match, signed amount or None when
    the direction is not said, unit)."""
    for pattern in (CHANGE_BY, CHANGE_AFTER, CHANGE_DOWN, CHANGE_PCT):
        for match in pattern.finditer(text):
            start, end = _clause(text, match.start())
            clause = text[start:end]
            if not subject.search(clause):
                continue
            words = BP_PART.sub(" ", clause)
            down, up = bool(DOWN.search(words)), bool(UP.search(words))
            sign = None if down == up else -1.0 if down else 1.0
            return match, None if sign is None else sign * float(match.group(1)), (match.group(2) or "").replace("per cent", "%").replace("percent", "%")
    return None


def _drop_ranges(text: str, parsed: ParsedWhatIf) -> str:
    """"Lose 5 to 10 kg" has no single answer: ask, and don't read either number."""
    subjects = {"weight": WEIGHT_WORD, "cholesterol": re.compile(CHOL_WORD), "glucose": re.compile(GLUCOSE_WORD), "blood_pressure": re.compile(rf"\b{BP_WORD}\b|{PART}")}
    for match in list(RANGE.finditer(text)):
        start, end = _clause(text, match.start())
        clause = text[start:end]
        lever = next((key for key, pattern in subjects.items() if key != "weight" and pattern.search(clause)), None)
        if lever is None and (re.search(rf"{KG}|{LB}|%", match.group(0)) or WEIGHT_WORD.search(clause)):
            lever = "weight"
        if lever:
            parsed.clarify.append(Clarification(lever, "vague"))
            text = _consume(text, match)
    return text


def _parse_smoking(text: str, parsed: ParsedWhatIf) -> str:
    if START_SMOKING.search(text):
        parsed.impossible.append("start_smoking")
        return text
    quit_match = QUIT_SMOKING.search(text) or BARE_QUIT.search(text)
    if CUT_DOWN.search(text) and not re.search(r"\bquit completely\b|\bnon-?smoker\b|\bsmoke-?free\b", text):
        parsed.clarify.append(Clarification("smoking", "cut_down"))
    elif quit_match:
        parsed.levers["smoking"] = {"action": "quit"}
    return text


def _parse_weight(text: str, parsed: ParsedWhatIf) -> str:
    if any(item.lever == "weight" for item in parsed.clarify):
        return text
    spec: dict[str, Any] | None = None
    for pattern, kind, scale in ((LOSE_KG, "delta_kg", -1.0), (LOSE_LB, "delta_kg", -0.4536), (GAIN_KG, "delta_kg", 1.0), (GAIN_LB, "delta_kg", 0.4536), (LOSE_PCT, "delta_pct", -1.0), (GAIN_PCT, "delta_pct", 1.0)):
        match = pattern.search(text)
        if match:
            value = round(float(match.group(1)) * scale, 1)
            limit = MAX_WEIGHT_CHANGE_PCT if kind == "delta_pct" else MAX_WEIGHT_CHANGE_KG
            if value == 0 or abs(value) > limit:
                parsed.clarify.append(Clarification("weight", "out_of_range", abs(value)))
                return _consume(text, match)
            if re.match(r"\s*(?:a|per|each|every)\s+(?:day|week|month)|\s*weekly|\s*monthly", text[match.end() :]):
                parsed.clarify.append(Clarification("weight", "vague"))  # a rate, not a total
                return _consume(text, match)
            spec = {kind: value}
            text = _consume(text, match)
            break
    if spec is None and (change := _relative_change(text, re.compile(rf"{WEIGHT_WORD.pattern}|\bbmi\b|{KG}\b|{LB}\b"))):
        match, amount, unit = change
        kilos = bool(re.fullmatch(KG, unit)) or bool(re.fullmatch(LB, unit))
        if amount is None or not (kilos or unit == "%"):
            parsed.clarify.append(Clarification("weight", "vague"))
            return _consume(text, match)
        amount = round(amount * (0.4536 if re.fullmatch(LB, unit) else 1), 1)
        if amount == 0 or abs(amount) > (MAX_WEIGHT_CHANGE_PCT if unit == "%" else MAX_WEIGHT_CHANGE_KG):
            parsed.clarify.append(Clarification("weight", "out_of_range", abs(amount)))
            return _consume(text, match)
        spec = {"delta_pct" if unit == "%" else "delta_kg": amount}
        text = _consume(text, match)
    if spec is None and (match := BMI_VALUE.search(text)):
        bmi = round(float(match.group(2)) - (0.1 if match.group(1) else 0), 1)
        if not _in(bmi, BMI_RANGE):
            parsed.clarify.append(Clarification("weight", "out_of_range", bmi))
            return _consume(text, match)
        spec = {"bmi": bmi}
        text = _consume(text, match)
    if spec is None and (match := ABS_KG.search(text) or ABS_LB.search(text)):
        kg = round(float(match.group(1)) * (1 if match.re is ABS_KG else 0.4536), 1)
        if not _in(kg, WEIGHT_RANGE):
            parsed.clarify.append(Clarification("weight", "out_of_range", kg))
            return _consume(text, match)
        spec = {"kg": kg}
        text = _consume(text, match)
    if spec is None and HEALTHY_WEIGHT.search(text):
        spec = {"category": "healthy"}
    if spec is not None and any(pattern.search(text) for pattern in (LOSE_KG, LOSE_LB, LOSE_PCT, GAIN_KG, GAIN_LB, ABS_KG, ABS_LB, BMI_VALUE)):
        parsed.clarify.append(Clarification("weight", "vague"))  # two different weight changes
        return text
    if spec is None and (match := WEIGHT_NO_UNIT.search(text)):
        parsed.clarify.append(Clarification("weight", "ambiguous_number", float(match.group(1))))
        return _consume(text, match)
    if spec is not None:
        parsed.levers["weight"] = spec
    elif WEIGHT_VAGUE.search(text):
        parsed.clarify.append(Clarification("weight", "vague"))
    return text


def _parse_blood_pressure(text: str, parsed: ParsedWhatIf) -> str:
    if any(item.lever == "blood_pressure" for item in parsed.clarify):
        return text
    spec: dict[str, Any] = {}
    if change := _relative_change(text, re.compile(rf"\b{BP_WORD}\b|{PART}")):
        match, amount, unit = change
        start, end = _clause(text, match.start())
        part = BP_PART.search(text[start:end])
        if amount is None or unit not in ("", "mmhg", "point", "points") or text[match.end() : match.end() + 1] == "/":
            parsed.clarify.append(Clarification("blood_pressure", "vague"))
        elif part is None:
            parsed.clarify.append(Clarification("blood_pressure", "which_number", amount))
        else:
            bottom = (part.group(1) or part.group(2)) in ("bottom", "lower", "diastolic", "dbp")
            parsed.levers["blood_pressure"] = {"delta_diastolic" if bottom else "delta_systolic": amount}
        return text[:start] + " " * (end - start) + text[end:]
    if (match := BP_PAIR.search(text)) and not re.search(rf"{CHOL_WORD}|{GLUCOSE_WORD}", text[max(0, match.start() - 25) : match.start()]):
        systolic, diastolic = float(match.group(1)), float(match.group(2))
        if not (_in(systolic, SYSTOLIC_RANGE) and _in(diastolic, DIASTOLIC_RANGE) and diastolic < systolic):
            parsed.clarify.append(Clarification("blood_pressure", "out_of_range"))
            return _consume(text, match)
        spec = {"systolic": systolic, "diastolic": diastolic}
        text = _consume(text, match)
    else:
        if match := DIASTOLIC.search(text):
            value = _below(match.group(1), float(match.group(2)))
            if not _in(value, DIASTOLIC_RANGE):
                parsed.clarify.append(Clarification("blood_pressure", "out_of_range", value))
            else:
                spec["diastolic"] = value
            text = _consume(text, match)
        if match := SYSTOLIC.search(text):
            value = _below(match.group(1), float(match.group(2)))
            if not _in(value, SYSTOLIC_RANGE):
                parsed.clarify.append(Clarification("blood_pressure", "out_of_range", value))
            else:
                spec["systolic"] = value
            text = _consume(text, match)
        if "systolic" in spec and "diastolic" in spec and spec["diastolic"] >= spec["systolic"]:
            parsed.clarify.append(Clarification("blood_pressure", "out_of_range"))
            return text
    if not spec and BP_TARGET.search(text):
        spec = {"target": True}
    if spec:
        parsed.levers["blood_pressure"] = spec
        return text
    if any(c.lever == "blood_pressure" for c in parsed.clarify):
        return text
    if (match := BP_SINGLE.search(text)) and not re.search(r"\b(?:kg|kilo|mg|mmol|%|percent|minutes?|mins?|cigarettes?|sticks?)\b", text[match.end() : match.end() + 12]):
        parsed.clarify.append(Clarification("blood_pressure", "ambiguous_number", float(match.group(1))))
        return _consume(text, match)
    if BP_VAGUE.search(text):
        parsed.clarify.append(Clarification("blood_pressure", "vague"))
    return text


def _parse_cholesterol(text: str, parsed: ParsedWhatIf) -> str:
    if any(item.lever == "cholesterol" for item in parsed.clarify):
        return text
    if change := _relative_change(text, re.compile(rf"\b{CHOL_WORD}\b")):
        match, amount, unit = change
        if amount is None or amount == 0 or unit not in ("", "%", "mg/dl", "mgdl", "mmol", "mmol/l", "point", "points"):
            parsed.clarify.append(Clarification("cholesterol", "vague"))
        elif unit == "%":
            parsed.levers["cholesterol"] = {"delta_pct": amount}
        else:
            in_mmol = unit.startswith("mmol") or (unit == "" and abs(amount) <= 5)  # "by 1" is mmol/L, the app's unit; "by 20" can't be
            parsed.levers["cholesterol"] = {"delta_mgdl": float(round(amount * (CHOLESTEROL_MG_PER_MMOL if in_mmol else 1)))}
        start, end = _clause(text, match.start())
        return text[:start] + " " * (end - start) + text[end:]
    if match := CHOL_VALUE.search(text):
        value, unit = float(match.group(2)), match.group(3) or ""
        mg = round(_lab_mgdl(value, bool(match.group(1)), CHOLESTEROL_MG_PER_MMOL if unit.startswith("mmol") or value <= 20 else None))
        if not _in(mg, CHOLESTEROL_RANGE):
            parsed.clarify.append(Clarification("cholesterol", "out_of_range", mg))
        else:
            parsed.levers["cholesterol"] = {"mgdl": float(mg)}
        return _consume(text, match)
    if CHOL_ABOVE.search(text):  # before "normal", which "above normal" also contains
        parsed.levers["cholesterol"] = {"category": "above_normal"}
    elif CHOL_NORMAL.search(text):
        parsed.levers["cholesterol"] = {"category": "normal"}
    elif CHOL_VAGUE.search(text):
        parsed.clarify.append(Clarification("cholesterol", "vague"))
    return text


def _parse_glucose(text: str, parsed: ParsedWhatIf) -> str:
    if any(item.lever == "glucose" for item in parsed.clarify):
        return text
    if change := _relative_change(text, re.compile(rf"\b{GLUCOSE_WORD}\b")):
        # The check-in saves a blood sugar group, not a reading, so there is no number to change.
        parsed.clarify.append(Clarification("glucose", "vague"))
        return _consume(text, change[0])
    if match := GLUCOSE_VALUE.search(text):
        value, unit = float(match.group(2)), match.group(3) or ""
        mg = _lab_mgdl(value, bool(match.group(1)), GLUCOSE_MG_PER_MMOL if unit.startswith("mmol") or value <= 35 else None)
        category = "well_above_normal" if mg >= CARD_CUT_OFFS["glucose"] else "above_normal" if mg >= 100 else "normal"
        parsed.levers["glucose"], parsed.glucose_mgdl = {"category": category}, round(mg, 1)
        return _consume(text, match)
    if GLUCOSE_ABOVE.search(text):  # before "normal", which "above normal" also contains
        parsed.levers["glucose"] = {"category": "above_normal"}
    elif GLUCOSE_NORMAL.search(text):
        parsed.levers["glucose"] = {"category": "normal"}
    elif GLUCOSE_VAGUE.search(text):
        parsed.clarify.append(Clarification("glucose", "vague"))
    return text


def _parse_unscored(text: str, parsed: ParsedWhatIf) -> None:
    # "blood sugar" is a scored lever, not a diet habit.
    text = re.sub(GLUCOSE_WORD, " ", text)
    parsed.salt_substitute = bool(SALT_SUBSTITUTE.search(text))
    for habit, pattern in UNSCORED_PATTERNS.items():
        if pattern.search(text):
            parsed.unscored.append(habit)


# ---------- levers sent back by the client ----------


def validate_levers(levers: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Re-check levers sent back by the client: known keys, known shapes, plausible values. Raises InvalidLevers."""
    if not isinstance(levers, dict):
        raise InvalidLevers("levers must be an object")
    clean: dict[str, dict[str, Any]] = {}
    for key, spec in levers.items():
        if key not in LEVERS or not isinstance(spec, dict) or not spec:
            raise InvalidLevers(f"unknown lever {key!r}")
        clean[key] = _validate_spec(key, spec)
    return clean


def _number(spec: dict[str, Any], key: str, bounds: tuple[float, float]) -> float:
    value = spec.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not _in(float(value), bounds):
        raise InvalidLevers(f"{key} out of range")
    return float(value)


def _validate_spec(lever: str, spec: dict[str, Any]) -> dict[str, Any]:
    keys = set(spec)
    if lever == "smoking":
        if spec != {"action": "quit"}:
            raise InvalidLevers("smoking can only stop")
        return {"action": "quit"}
    if lever == "weight":
        if keys == {"delta_kg"}:
            value = _number(spec, "delta_kg", (-MAX_WEIGHT_CHANGE_KG, MAX_WEIGHT_CHANGE_KG))
            return {"delta_kg": value}
        if keys == {"delta_pct"}:
            return {"delta_pct": _number(spec, "delta_pct", (-MAX_WEIGHT_CHANGE_PCT, MAX_WEIGHT_CHANGE_PCT))}
        if keys == {"kg"}:
            return {"kg": _number(spec, "kg", WEIGHT_RANGE)}
        if keys == {"bmi"}:
            return {"bmi": _number(spec, "bmi", BMI_RANGE)}
        if keys == {"category"} and spec["category"] in WEIGHT_CATEGORIES:
            return {"category": spec["category"]}
    if lever == "blood_pressure":
        if spec == {"target": True}:
            return {"target": True}
        if keys and keys <= {"systolic", "diastolic"}:
            clean = {}
            if "systolic" in spec:
                clean["systolic"] = _number(spec, "systolic", SYSTOLIC_RANGE)
            if "diastolic" in spec:
                clean["diastolic"] = _number(spec, "diastolic", DIASTOLIC_RANGE)
            if len(clean) == 2 and clean["diastolic"] >= clean["systolic"]:
                raise InvalidLevers("diastolic must be lower than systolic")
            return clean
    if lever == "cholesterol":
        if keys == {"mgdl"}:
            return {"mgdl": _number(spec, "mgdl", CHOLESTEROL_RANGE)}
        if keys == {"category"} and spec["category"] in CATEGORIES:
            return {"category": spec["category"]}
    if lever == "glucose" and keys == {"mgdl"}:
        return {"mgdl": _number(spec, "mgdl", GLUCOSE_RANGE)}
    if lever == "glucose" and keys == {"category"} and spec["category"] in CATEGORIES:
        return {"category": spec["category"]}
    raise InvalidLevers(f"bad {lever} change")


# ---------- scenario ----------


@dataclass
class ScenarioBuild:
    """The scenario to score (None when nothing scored changes) and what the reply should mention."""

    scenario: PatientAssessmentRequest | None
    applied: list[str] = field(default_factory=list)
    # already_non_smoker | glucose_with_doctor | bp_with_doctor | no_change:<lever>
    notes: list[str] = field(default_factory=list)
    clarify: list[Clarification] = field(default_factory=list)


def resolve_relative(
    levers: dict[str, dict[str, Any]], baseline: PatientAssessmentRequest
) -> tuple[dict[str, dict[str, Any]], list[Clarification]]:
    """Turn "10% lower" or "drops by 10" into the value it becomes, from the patient's saved reading. Without a saved reading,
    or when the result is not plausible, it asks. Weight changes stay relative: the scenario builder handles them."""
    resolved, clarify = dict(levers), []
    spec = levers.get("cholesterol", {})
    if "delta_pct" in spec or "delta_mgdl" in spec:
        saved = baseline.total_cholesterol if baseline.cholesterol_input_type == "exact" else None
        value = None if saved is None else saved * (1 + spec["delta_pct"] / 100) if "delta_pct" in spec else saved + spec["delta_mgdl"]
        if value is None or not _in(value, CHOLESTEROL_RANGE):
            del resolved["cholesterol"]
            clarify.append(Clarification("cholesterol", "baseline_unknown" if value is None else "out_of_range"))
        else:
            resolved["cholesterol"] = {"mgdl": float(math.floor(value + 0.5))}
    spec = levers.get("blood_pressure", {})
    for key, bounds in (("systolic", SYSTOLIC_RANGE), ("diastolic", DIASTOLIC_RANGE)):
        if f"delta_{key}" not in spec:
            continue
        saved = getattr(baseline, f"{key}_bp") if baseline.bp_input_type == "exact" else None
        value = None if saved is None else float(saved + spec[f"delta_{key}"])
        if value is None or not _in(value, bounds):
            del resolved["blood_pressure"]
            clarify.append(Clarification("blood_pressure", "baseline_unknown" if value is None else "out_of_range"))
        else:
            resolved["blood_pressure"] = {key: value}
    return resolved, clarify


def to_scenario(levers: dict[str, dict[str, Any]], baseline: PatientAssessmentRequest) -> ScenarioBuild:
    """Apply the levers to the patient's saved inputs. Relative changes ("lose 5 kg") use the saved values;
    anything that would need an invented value (e.g. a weight change with no weight saved) asks instead."""
    update: dict[str, Any] = {}
    build = ScenarioBuild(scenario=None)

    if spec := levers.get("smoking"):
        if baseline.smoking_status != "yes":
            build.notes.append("already_non_smoker")
        else:
            update.update(smoking_status="no", cigarettes_per_day=None)
            build.applied.append("smoking")

    if spec := levers.get("weight"):
        _apply_weight(spec, baseline, update, build)

    if spec := levers.get("blood_pressure"):
        _apply_blood_pressure(spec, baseline, update, build)

    if baseline.risk_model:
        from app.services import tehran_what_if  # it builds on this module

        update.update(tehran_what_if.lab_updates(levers, baseline))
    if spec := levers.get("cholesterol"):
        if baseline.risk_model:
            pass  # lab_updates
        elif "mgdl" in spec:
            update.update(cholesterol_input_type="exact", total_cholesterol=spec["mgdl"], cholesterol_category=None)
        else:
            update.update(cholesterol_input_type="category", total_cholesterol=None, cholesterol_category=spec["category"])
        build.applied.append("cholesterol")

    if spec := levers.get("glucose"):
        if baseline.diabetes_history == "yes":
            build.notes.append("glucose_with_doctor")
        else:
            if not baseline.risk_model:  # an exact reading is left over from a check-in for the other model
                mgdl = spec.get("mgdl")
                update["glucose_category"] = spec["category"] if mgdl is None else "well_above_normal" if mgdl >= 126 else "above_normal" if mgdl >= 100 else "normal"
            build.applied.append("glucose")

    if not build.applied:
        return build
    try:
        scenario = PatientAssessmentRequest(**{**baseline.model_dump(), **update})
        PatientSimulationRequest(baseline=baseline, scenario=scenario)
    except ValidationError:
        build.clarify.append(Clarification("scenario", "invalid"))
        build.applied = []
        return build
    build.scenario = scenario
    return build


def _apply_weight(spec: dict[str, Any], baseline: PatientAssessmentRequest, update: dict[str, Any], build: ScenarioBuild) -> None:
    height = baseline.height_cm
    if "category" in spec:
        if height:
            update.update(weight=weight_for_bmi(BMI_GOAL - 0.1, height), weight_category="unsure")
        else:
            update.update(weight=None, weight_category=spec["category"])
        build.applied.append("weight")
        return
    if not height:
        build.clarify.append(Clarification("weight", "height_unknown"))
        return
    if "bmi" in spec:
        kg = weight_for_bmi(spec["bmi"], height)
    elif "kg" in spec:
        kg = spec["kg"]
    elif baseline.weight is None:
        build.clarify.append(Clarification("weight", "weight_unknown"))
        return
    elif "delta_kg" in spec:
        kg = baseline.weight + spec["delta_kg"]
    else:
        kg = baseline.weight * (1 + spec["delta_pct"] / 100)
    kg = round(kg, 1)
    if not _in(kg, WEIGHT_RANGE):
        build.clarify.append(Clarification("weight", "out_of_range", kg))
        return
    update.update(weight=kg, weight_category="unsure")
    build.applied.append("weight")


def _apply_blood_pressure(spec: dict[str, Any], baseline: PatientAssessmentRequest, update: dict[str, Any], build: ScenarioBuild) -> None:
    saved_systolic = baseline.systolic_bp if baseline.bp_input_type == "exact" else None
    saved_diastolic = baseline.diastolic_bp if baseline.bp_input_type == "exact" else None
    if spec.get("target"):
        target = bp_target_for(baseline.diabetes_history)
        systolic = min(saved_systolic, target.systolic - 1) if saved_systolic else target.systolic - 1
        if saved_diastolic:
            diastolic = min(saved_diastolic, target.diastolic - 1)
        else:
            # Only the top number was entered: the bottom one stays unknown. With no reading, the target itself is tried.
            diastolic = None if saved_systolic else target.diastolic - 1
    else:
        systolic = spec.get("systolic", saved_systolic)
        diastolic = spec.get("diastolic", saved_diastolic)
        if systolic is None:
            # Only a bottom number and no saved reading: the top number would have to be invented.
            build.clarify.append(Clarification("blood_pressure", "needs_both_numbers"))
            return
        if diastolic is not None and diastolic >= systolic:
            build.clarify.append(Clarification("blood_pressure", "needs_both_numbers"))
            return
    if saved_diastolic is not None and saved_diastolic >= CARD_CUT_OFFS["diastolic"]:
        build.notes.append("bp_with_doctor")  # stage 2 blood pressure is lowered with a doctor
    update.update(bp_input_type="exact", systolic_bp=float(systolic), diastolic_bp=None if diastolic is None else float(diastolic), bp_category=None)
    build.applied.append("blood_pressure")


# ---------- clarification chips ----------


def clarification_chips(clarify: list[Clarification], impossible: list[str], baseline: PatientAssessmentRequest | None) -> list[Chip]:
    """Chips the patient can tap instead of retyping, worked out from their own values where known.
    Every chip's message parses (with from_chip=True) to a clean what-if."""
    chips: list[Chip] = []
    for item in clarify:
        chips += _chips_for(item, baseline)
    if impossible:
        chips.append(Chip("See the best I could reach", "What's the best I could reach?"))
    seen: set[str] = set()
    return [chip for chip in chips if not (chip.message in seen or seen.add(chip.message))][:4]


def _chips_for(item: Clarification, baseline: PatientAssessmentRequest | None) -> list[Chip]:
    if item.lever == "smoking":
        return [
            Chip("Simulate quitting completely", "What if I quit smoking completely?"),
            Chip("How mQuit can help", "How can mQuit help me quit smoking?"),
        ]
    if item.lever == "weight":
        if item.reason == "add_or_replace" and item.value is not None and item.other is not None:
            def total(kg: float) -> str:
                return f"{'Lose' if kg < 0 else 'Gain'} {abs(kg):g} kg in total"

            def message(kg: float) -> str:
                return f"What if I {'lose' if kg < 0 else 'gain'} {abs(kg):g} kg?"

            return [Chip(total(kg), message(kg)) for kg in (item.other, item.value) if kg]
        if item.reason == "ambiguous_number" and item.value is not None and _in(item.value, WEIGHT_RANGE):
            return [Chip(f"Weigh {item.value:g} kg", f"What if I weigh {item.value:g} kg?")] + _weight_chips(baseline)
        return _weight_chips(baseline)
    if item.lever == "blood_pressure":
        chips = []
        if item.reason == "which_number" and item.value is not None and baseline and baseline.bp_input_type == "exact":
            for name, saved, bounds in (("Top", baseline.systolic_bp, SYSTOLIC_RANGE), ("Bottom", baseline.diastolic_bp, DIASTOLIC_RANGE)):
                if saved is not None and _in(saved + item.value, bounds):
                    number = f"{saved + item.value:g}"
                    chips.append(Chip(f"{name} number {number}", f"What if my {name.lower()} blood pressure number is {number}?"))
        if item.reason == "ambiguous_number" and item.value is not None:
            number = int(item.value)
            if _in(number, SYSTOLIC_RANGE):
                chips.append(Chip(f"Top number {number}", f"What if my top blood pressure number is {number}?"))
            if _in(number, DIASTOLIC_RANGE) and number < 130:
                chips.append(Chip(f"Bottom number {number}", f"What if my bottom blood pressure number is {number}?"))
        target = bp_target_for(baseline.diabetes_history if baseline else None)
        chips.append(Chip(f"Reach my BP target ({target.label})", "What if I reach my blood pressure target?"))
        if baseline and baseline.diastolic_bp is not None and baseline.diastolic_bp >= CARD_CUT_OFFS["diastolic"]:
            chips.append(Chip("Bottom number below 100 (with your doctor)", "What if my bottom blood pressure number drops below 100?"))
        return chips
    if item.lever == "cholesterol":
        if baseline and baseline.total_cholesterol is not None and baseline.total_cholesterol >= CARD_CUT_OFFS["cholesterol"]:
            return [CHOLESTEROL_CHIP]
        return [Chip("Cholesterol to normal", "What if my cholesterol is normal?")]
    if item.lever == "glucose":
        return [Chip("Blood sugar out of the diabetes range", "What if my blood sugar is normal?")]
    return [Chip("See the best I could reach", "What's the best I could reach?")]


def _weight_chips(baseline: PatientAssessmentRequest | None) -> list[Chip]:
    """The Malaysian clinical goal (BMI below 23) comes first and is labelled as the goal; BMI 25 is labelled as
    the score milestone (where the card's line switches off), so 25 is never presented as the clinical target."""
    if not baseline or not baseline.height_cm:
        return [Chip("Reach a healthy weight", "What if I get to a healthy weight?")]
    height = baseline.height_cm
    bmi = bmi_for(baseline.weight, height)
    chips = []
    if bmi is None or bmi >= BMI_GOAL:
        chips.append(Chip(f"Goal: BMI below {BMI_GOAL:g} ({weight_for_bmi(BMI_GOAL - 0.1, height):g} kg)", f"What if I reach BMI {BMI_GOAL - 0.1:g}?"))
    if bmi is None or bmi >= CARD_CUT_OFFS["bmi"]:
        cut_off = CARD_CUT_OFFS["bmi"]
        chips.append(Chip(f"Score milestone: BMI below {cut_off:g} ({weight_for_bmi(cut_off - 0.1, height):g} kg)", f"What if I reach BMI {cut_off - 0.1:g}?"))
    if baseline.weight:
        chips.append(Chip(f"Lose 5 kg (to {baseline.weight - 5:g} kg)", "What if I lose 5 kg?"))
    return chips
