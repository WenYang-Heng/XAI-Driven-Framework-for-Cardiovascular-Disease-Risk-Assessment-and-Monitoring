"""What-if questions in the patient chatbot: a rule-based parser (no AI) and the scenario builder.

`parse()` turns a message into changes ("levers") for the 5 changeable rules of the 8-rule score:
smoking (quit only), weight, blood pressure, total cholesterol and blood sugar. It returns None for anything
that is not a what-if, so the chatbot answers it as before. Numbers always come from the simulator
(`simulator.simulate`); nothing here estimates risk.

Design: docs/chatbot-what-if.md. Same rules as the simulator: age, sex and diagnoses are fixed, smoking can
only stop, values stay inside what `PatientAssessmentRequest` accepts.
"""

import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from app.models import PatientAssessmentRequest, PatientSimulationRequest
from app.services.patient_targets import (
    BMI_GOAL,
    CARD_CUT_OFFS,
    CHOLESTEROL_MG_PER_MMOL,
    GLUCOSE_MG_PER_MMOL,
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
MAX_WEIGHT_CHANGE_KG = 60.0
MAX_WEIGHT_CHANGE_PCT = 40.0


class InvalidLevers(ValueError):
    """Levers sent back by the client failed validation (unknown key, bad value, or e.g. "start smoking")."""


@dataclass(frozen=True)
class Clarification:
    lever: str  # a lever key, or "scenario" for whole-message issues
    reason: str  # vague | cut_down | ambiguous_number | out_of_range | impossible | needs_both_numbers | height_unknown | weight_unknown | invalid
    value: float | None = None


@dataclass(frozen=True)
class Chip:
    label: str
    message: str


@dataclass
class ParsedWhatIf:
    levers: dict[str, dict[str, Any]] = field(default_factory=dict)
    best_achievable: bool = False
    unscored: list[str] = field(default_factory=list)
    clarify: list[Clarification] = field(default_factory=list)
    impossible: list[str] = field(default_factory=list)  # start_smoking | age | sex | diagnosis
    salt_substitute: bool = False
    merged: bool = False

    @property
    def needs_score(self) -> bool:
        """Only scored changes (or the best achievable) call the simulator; unscored habits never do."""
        return bool(self.levers) or self.best_achievable


# ---------- intent ----------

STRONG_INTENT = re.compile(
    r"\bwhat if\b|\bwhat about\b|\bif i\b|\bif my\b|\bsuppose\b|\bimagine\b|\bsimulate\b"
    r"|\bwhat (?:would|will) happen\b|\bwhat happens\b"
    r"|\bhow (?:much )?(?:would|will|could)\b.*\b(?:risk|score|chance|estimate)\b"
    r"|\bbest (?:i|i'd|i would) (?:can |could )?(?:reach|get|do|achieve)\b|\bbest (?:possible|case|achievable)\b"
    r"|\blowest (?:possible|i can|i could)\b"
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
EXPLICIT_WHAT_IF = re.compile(r"\bwhat if\b|\bsuppose\b|\bimagine\b|\bsimulate\b|\bhow much would\b")

REFINEMENT = re.compile(
    r"\balso\b|\bas well\b|\band if i\b|\band what if\b|\binstead\b|\bwhat about adding\b|\bplus\b|\bon top\b"
    r"|\badditionally\b|\btogether with\b"
)

NUM = r"(\d+(?:\.\d+)?)"
BELOW = r"(below|under|<|less than)?\s*"

# ---------- smoking ----------

SMOKING_WORD = r"(?:smok\w*|cigarettes?|cigs?|sticks?|vap\w*)"
START_SMOKING = re.compile(r"\b(?:start|begin|take up|go back to)\s+smoking\b|\bsmoke more\b")
QUIT_SMOKING = re.compile(
    rf"\b(?:quit|quitting|stop|stopping|stopped|give up|giving up)\b(?:\s+\w+){{0,2}}?\s+{SMOKING_WORD}"
    rf"|\b{SMOKING_WORD}\b(?:\s+\w+){{0,2}}?\s+(?:quit|stop(?:ped)?)\b"
    r"|\bsmoke-?free\b|\bnon-?smoker\b|\bno longer smok\w*|\bquit completely\b"
)
CUT_DOWN = re.compile(
    rf"\b(?:cut (?:down|back)|reduce|smoke less|fewer|less|half|halve)\b(?:\s+(?:to|on|my|the|number of|\d+))*\s+{SMOKING_WORD}"
    rf"|\bsmoke (?:less|fewer|half)\b|\bsmok\w*\b(?:\s+\w+){{0,2}}?\s+half as much\b"
    rf"|\b{SMOKING_WORD}\s+(?:reduced|fewer|less|in half)\b"
    rf"|\b(?:only|just)\s+\d+\s+{SMOKING_WORD}|\b\d+\s+{SMOKING_WORD}\s+(?:a|per)\s+day\b"
    r"|\binstead of quitting\b"
)
# "If I quit, what happens?": quit with no object means smoking (quitting anything else names it).
BARE_QUIT = re.compile(r"\bquit\b(?=\s*(?:$|[,.?!]|and\b|then\b|what\b|how\b))")

# ---------- weight ----------

KG = r"(?:kg|kgs|kilo|kilos|kilograms?)"
LB = r"(?:lb|lbs|pounds?)"
LOSE_KG = re.compile(rf"\b(?:lose|losing|lost|drop|shed|cut)\s+(?:about |around |another )?{NUM}\s*{KG}\b")
LOSE_LB = re.compile(rf"\b(?:lose|losing|lost|drop|shed)\s+(?:about |around )?{NUM}\s*{LB}\b")
LOSE_PCT = re.compile(rf"\b(?:lose|losing|lost|drop|shed|cut)\s+(?:about |around )?{NUM}\s*(?:%|percent|per cent)")
GAIN_KG = re.compile(rf"\b(?:gain|gained|put on)\s+{NUM}\s*{KG}\b")
ABS_KG = re.compile(rf"\b{NUM}\s*{KG}\b")
BMI_VALUE = re.compile(
    rf"\bbmi\b(?:\s+(?:of|to|at|is|be|was|were|goes|gets|falls|drops?|comes down)(?:\s+(?:to|down))?|\s+down to)?\s*{BELOW}{NUM}"
)
HEALTHY_WEIGHT = re.compile(r"\b(?:healthy|normal|ideal|good)\s+(?:body\s+)?weight\b|\bno longer overweight\b|\bnot overweight\b")
WEIGHT_VAGUE = re.compile(
    r"\b(?:lose|losing|lost|drop|shed|reduce|cut)\b(?:\s+\w+){0,3}\s+(?:weight|kilos?|kg|pounds)\b|\bslimmer\b|\bthinner\b"
    r"|\blose weight\b|\bweight loss\b"
)

# ---------- blood pressure ----------

BP_WORD = r"(?:bp|blood pressure|pressure)"
BP_PAIR = re.compile(r"\b(\d{2,3})\s*(?:/|over)\s*(\d{2,3})\b")
BP_LINKER = r"(?:\s+(?:blood pressure|bp))?(?:\s+(?:number|reading))?(?:\s+(?:of|to|at|is|be|was|drops?(?:\s+to)?|down to|=))?\s*"
DIASTOLIC = re.compile(rf"\b(?:bottom|lower|diastolic|dbp|second)\b{BP_LINKER}{BELOW}(\d{{2,3}})\b")
SYSTOLIC = re.compile(rf"\b(?:top|upper|systolic|sbp|first)\b{BP_LINKER}{BELOW}(\d{{2,3}})\b")
BP_TARGET = re.compile(rf"\b{BP_WORD}\b.*\btarget\b|\btarget\b.*\b{BP_WORD}\b|\bbp target\b")
BP_SINGLE = re.compile(rf"\b{BP_WORD}\b\D{{0,20}}?\b(\d{{2,3}})\b")
BP_VAGUE = re.compile(
    rf"\b(?:lower|reduce|bring down|control|better|normal|improve|drop)\b(?:\s+\w+){{0,2}}\s+{BP_WORD}\b"
    rf"|\b{BP_WORD}\b(?:\s+\w+){{0,2}}\s+(?:down|lower|normal|controlled|under control|better|drops|dropped|falls|fell|improves|improved)\b"
)

# ---------- cholesterol ----------

CHOL_WORD = r"(?:total\s+)?(?:cholesterol|chol)"
CHOL_VALUE = re.compile(rf"\b{CHOL_WORD}\b(?:\s+[a-z]+){{0,3}}?\s*{BELOW}{NUM}\s*(mg/?dl|mmol(?:/l)?)?")
CHOL_NORMAL = re.compile(rf"\b{CHOL_WORD}\b(?:\s+\w+){{0,3}}\s+(?:normal|healthy|good|ok|okay|fine)\b|\b(?:normal|healthy|good)\s+{CHOL_WORD}\b")
CHOL_ABOVE = re.compile(rf"\b{CHOL_WORD}\b(?:\s+\w+){{0,3}}\s+(?:borderline|above normal|slightly high)\b")
CHOL_VAGUE = re.compile(rf"\b(?:lower|reduce|bring down|drop|improve|better)\b(?:\s+\w+){{0,2}}\s+{CHOL_WORD}\b|\b{CHOL_WORD}\b(?:\s+\w+){{0,2}}\s+(?:down|lower|better)\b")

# ---------- blood sugar ----------

GLUCOSE_WORD = r"(?:blood sugar|blood glucose|glucose|sugar levels?|sugar readings?|my sugar)"
GLUCOSE_VALUE = re.compile(rf"\b{GLUCOSE_WORD}\b(?:\s+[a-z]+){{0,3}}?\s*{BELOW}{NUM}\s*(mg/?dl|mmol(?:/l)?)?")
GLUCOSE_NORMAL = re.compile(
    rf"\b{GLUCOSE_WORD}\b(?:\s+\w+){{0,4}}\s+(?:normal|healthy|good|ok|okay|fine|controlled|under control|out of the diabetes range|below the diabetes range)\b"
    rf"|\b(?:normal|healthy|good|controlled)\s+{GLUCOSE_WORD}\b"
)
GLUCOSE_ABOVE = re.compile(rf"\b{GLUCOSE_WORD}\b(?:\s+\w+){{0,4}}\s+(?:above normal|prediabet\w*|borderline)\b")
GLUCOSE_VAGUE = re.compile(rf"\b(?:lower|reduce|bring down|control|improve|better)\b(?:\s+\w+){{0,2}}\s+{GLUCOSE_WORD}\b")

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
    "age": re.compile(r"\byounger\b|\bbe \d+ again\b|\bmy age\b|\bif i (?:was|were) \d+\b|\bturn \d+ again\b"),
    "sex": re.compile(r"\bif i (?:was|were|am) (?:a )?(?:woman|man|female|male)\b"),
    "diagnosis": re.compile(
        r"\b(?:no|not have|didn't have|did not have|without|cure|cured|remove|get rid of)\b(?:\s+\w+){0,3}\s+(?:diabetes|hypertension|diagnosis)\b"
    ),
}


def parse(message: str, previous_levers: dict[str, Any] | None = None, from_chip: bool = False) -> ParsedWhatIf | None:
    """A what-if in the message, or None if it is not one (the chatbot then answers as usual).

    `previous_levers` (the last card's levers, sent back by the client) are merged only when the message
    refines that scenario ("also", "instead", "and if I", ...) or comes from a card chip; they are validated
    first and raise InvalidLevers if tampered with.
    """
    text = _normalise(message)
    refines = bool(previous_levers) and (from_chip or bool(REFINEMENT.search(text)))
    if not (from_chip or refines or _has_intent(text)):
        return None

    parsed = ParsedWhatIf()
    remaining = _parse_blood_pressure(text, parsed)
    remaining = _parse_smoking(remaining, parsed)
    remaining = _parse_weight(remaining, parsed)
    remaining = _parse_cholesterol(remaining, parsed)
    remaining = _parse_glucose(remaining, parsed)
    parsed.best_achievable = bool(BEST.search(text))
    _parse_unscored(remaining, parsed)
    for reason, pattern in IMPOSSIBLE_PATTERNS.items():
        if pattern.search(text):
            parsed.impossible.append(reason)

    found = parsed.levers or parsed.best_achievable or parsed.unscored or parsed.clarify or parsed.impossible
    if not found and not refines:
        return None

    if refines:
        base = validate_levers(previous_levers or {})
        parsed.levers = {**base, **parsed.levers}
        parsed.merged = True
    return parsed


def _normalise(message: str) -> str:
    text = message.lower().replace("’", "'").replace("‘", "'")
    text = re.sub(r"(\d),(\d{3})\b", r"\1\2", text)
    return re.sub(r"\s+", " ", text).strip()


def _has_intent(text: str) -> bool:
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


def _in(value: float, bounds: tuple[float, float]) -> bool:
    return bounds[0] <= value <= bounds[1]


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
    spec: dict[str, Any] | None = None
    for pattern, kind, scale in ((LOSE_KG, "delta_kg", -1.0), (LOSE_LB, "delta_kg", -0.4536), (GAIN_KG, "delta_kg", 1.0), (LOSE_PCT, "delta_pct", -1.0)):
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
    if spec is None and (match := BMI_VALUE.search(text)):
        bmi = round(float(match.group(2)) - (0.1 if match.group(1) else 0), 1)
        if not _in(bmi, BMI_RANGE):
            parsed.clarify.append(Clarification("weight", "out_of_range", bmi))
            return _consume(text, match)
        spec = {"bmi": bmi}
        text = _consume(text, match)
    if spec is None and (match := ABS_KG.search(text)):
        kg = float(match.group(1))
        if not _in(kg, WEIGHT_RANGE):
            parsed.clarify.append(Clarification("weight", "out_of_range", kg))
            return _consume(text, match)
        spec = {"kg": kg}
        text = _consume(text, match)
    if spec is None and HEALTHY_WEIGHT.search(text):
        spec = {"category": "healthy"}
    if spec is not None:
        parsed.levers["weight"] = spec
    elif WEIGHT_VAGUE.search(text):
        parsed.clarify.append(Clarification("weight", "vague"))
    return text


def _parse_blood_pressure(text: str, parsed: ParsedWhatIf) -> str:
    spec: dict[str, Any] = {}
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
    if match := CHOL_VALUE.search(text):
        value, unit = float(match.group(2)), match.group(3) or ""
        mg = value * CHOLESTEROL_MG_PER_MMOL if unit.startswith("mmol") or value <= 20 else value
        mg = round(_below(match.group(1), round(mg)))
        if not _in(mg, CHOLESTEROL_RANGE):
            parsed.clarify.append(Clarification("cholesterol", "out_of_range", mg))
        else:
            parsed.levers["cholesterol"] = {"mgdl": float(mg)}
        return _consume(text, match)
    if CHOL_NORMAL.search(text):
        parsed.levers["cholesterol"] = {"category": "normal"}
    elif CHOL_ABOVE.search(text):
        parsed.levers["cholesterol"] = {"category": "above_normal"}
    elif CHOL_VAGUE.search(text):
        parsed.clarify.append(Clarification("cholesterol", "vague"))
    return text


def _parse_glucose(text: str, parsed: ParsedWhatIf) -> str:
    if match := GLUCOSE_VALUE.search(text):
        value, unit = float(match.group(2)), match.group(3) or ""
        mg = value * GLUCOSE_MG_PER_MMOL if unit.startswith("mmol") or value <= 35 else value
        mg = _below(match.group(1), mg)
        category = "well_above_normal" if mg >= CARD_CUT_OFFS["glucose"] else "above_normal" if mg >= 100 else "normal"
        parsed.levers["glucose"] = {"category": category}
        return _consume(text, match)
    if GLUCOSE_NORMAL.search(text):
        parsed.levers["glucose"] = {"category": "normal"}
    elif GLUCOSE_ABOVE.search(text):
        parsed.levers["glucose"] = {"category": "above_normal"}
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

    if spec := levers.get("cholesterol"):
        if "mgdl" in spec:
            update.update(cholesterol_input_type="exact", total_cholesterol=spec["mgdl"], cholesterol_category=None)
        else:
            update.update(cholesterol_input_type="category", total_cholesterol=None, cholesterol_category=spec["category"])
        build.applied.append("cholesterol")

    if spec := levers.get("glucose"):
        if baseline.diabetes_history == "yes":
            build.notes.append("glucose_with_doctor")
        else:
            update["glucose_category"] = spec["category"]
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
        diastolic = min(saved_diastolic, target.diastolic - 1) if saved_diastolic else target.diastolic - 1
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
        return _weight_chips(baseline)
    if item.lever == "blood_pressure":
        chips = []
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
            return [Chip("Cholesterol below 200 mg/dL", "What if my cholesterol drops below 200?")]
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
