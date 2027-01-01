"""Questions that ask for a decision: "which matters more?", "is it good or bad?", "X or Y?".

A GP who tried the chat found it too careful: asked whether HDL or LDL is more important, it described both. Here such a question
is recognised, the AI is told to decide first and explain after, and where the guidelines settle the matter it gets the settled
answer with its source (knowledge/positions.json), which is also what the patient sees when the AI is not available. Being firm is
about evidence only: nothing here decides on a medicine, a diagnosis or a number.
"""

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.services import chatbot_education
from app.services.chatbot_teaching import about_their_own
from app.services.chatbot_text import normalise
from app.services.guideline_sources import SOURCES_BY_ID

PATH = Path(__file__).resolve().parent.parent / "knowledge" / "positions.json"

# ---------- does it ask for a decision? ----------

_MORE = r"(?:(?:more|most|less|least) (?:important|dangerous|harmful|serious|risky|effective|useful|helpful|damaging|healthy)|(?:matters?|counts?|helps?|harms?) (?:the )?(?:more|most)|better|worse|best|worst|healthier|healthiest|safer|safest|riskier|(?:worry|care) (?:more|most))"
_CHOICE = r"(?:\b(?:or|than|versus|vs|which|between)\b)"
_COMPARES = re.compile(rf"{_CHOICE}.*\b{_MORE}\b|\b{_MORE}\b.*{_CHOICE}|\bwhat(?:'s| is| are| matters| counts| helps)\b.*\b(?:most|best|worst)\b|\bshould i\b.*\bor\b.*\bfirst\b|\bwhich\b.*\bfirst\b")
_JUDGES = re.compile(
    r"^(?:so |and |but |ok(?:ay)? )?(?:is|are|does|do|can)\b(?! (?:i|my|you|we|it|this|that|they|these|those)\b).*\b(?:good|bad|safe|ok|okay|healthy|unhealthy|harmful|dangerous|worth|enough|useful|works?|helps?|lowers?|reduces?|raises?|prevents?)\b"
)
_ONE_THING = re.compile(r"\b(?:one|first|single|main) thing\b.*\bi\b|\b(?:what|which)\b.*\bi (?:change|fix|tackle|work on|focus on|do|start with) first\b")
# Not ours to decide.
_MEDICINE = re.compile(r"\b(?:medicines?|medications?|meds|drugs?|pills?|tablets?|\w*statins?|insulin|metformin|aspirin|paracetamol|ibuprofen|\w+(?:pril|sartan|dipine|olol)|prescriptions?|dos(?:e|es|age)|ubat|surgery|stents?|bypass)\b")


def compares(message: str) -> bool:
    """Asks to choose between things, or for the most important one."""
    text = normalise(message)
    return not _MEDICINE.search(text) and bool(_COMPARES.search(text) or _ONE_THING.search(text))


def wants_a_decision(message: str) -> bool:
    text = normalise(message)
    return compares(text) or (not _MEDICINE.search(text) and bool(_JUDGES.search(text)))


def about_them(message: str) -> bool:
    text = normalise(message)
    return about_their_own(text) or bool(re.search(r"\b(?:for me|in my case)\b", text) or _ONE_THING.search(text))


# ---------- what the guidelines settle ----------

# Every pattern has to be in the question; none of `but_not` may be.
_MATCH: dict[str, tuple[tuple[str, ...], str | None]] = {
    "ldl_or_hdl": ((r"\bldl\b|\bbad cholesterol\b", r"\bhdl\b|\bgood cholesterol\b"), r"\bdifference\b|\btriglycerides?\b"),
    "top_or_bottom_number": ((r"\bsystolic\b|\b(?:top|upper|first)\b", r"\bdiastolic\b|\bbottom\b|\b(?:lower|second) (?:one|number|reading|figure|value)\b", r"\bblood pressure\b|\bbp\b|\b(?:sys|dia)tolic\b|\bnumbers?\b"), None),
    "eggs": ((r"\beggs?\b",), r"\b(?:or|than|versus|vs)\b|\bwhites?\b"),
    "coconut_or_olive_oil": ((r"\bcoconut oil\b",), r"\bhair\b|\bskin\b"),
    "vaping": ((r"\bvap(?:e|es|ing)\b|\be-?cig\w*",), r"\bshisha\b"),
    "red_wine": ((r"\bwine\b|\balcohol\b|\bbeer\b", r"\bheart\b|\bhealth\w*\b|\bcholesterol\b"), r"\b(?:or|than|versus|vs)\b"),
    "waist_or_bmi": ((r"\bwaist\b|\bbelly\b|\btummy\b", r"\bbmi\b|\bweight\b"), r"\blose\b|\blosing\b"),
    "walking_or_weights": ((r"\bwalk\w*|\bjog\w*|\brunning\b|\bcardio\b|\baerobic\w*|\bcycling\b|\bswimming\b", r"\bweights\b|\bweight ?-?(?:lifting|training)\b|\blifting\b|\bstrength\b|\bresistance\b"), None),
    "short_activity": ((r"\bwalk\w*|\bexercis\w*|\bactivity\b", r"\bshort\b|\b(?:a few|five|ten|5|10|15) ?-?min\w*|\ba little\b"), r"\benough\b|\b(?:or|than|versus|vs)\b"),
    "supplements_for_pressure": ((r"\bgarlic\b|\bfish oil\b|\bsupplements?\b", r"\bblood pressure\b|\bbp\b|\bhypertens\w*"), None),
    "quit_or_cut_down": ((r"\bsmok\w*|\bcigarettes?\b|\bquit\w*", r"\bcut(?:ting)? (?:down|back)\b|\bfewer\b|\b(?:a few|one|two|1|2) (?:cigarettes?|sticks?|a day)\b|\bsmoking less\b|\boccasional\w*\b|\bsocial\w*\b"), r"\bvap\w*"),
}
_MATCH["smoking_or_pressure"] = ((r"\bsmok\w*|\bcigarettes?\b", r"\bblood pressure\b|\bbp\b|\bhypertens\w*", rf"{_CHOICE}"), r"\bvap\w*|\bcholesterol\b|\bdiabetes\b|\bsugar\b|\bweight\b")
_WHY_HDL = re.compile(r"\bwhy\b(?=.*\bhdl\b)(?=.*\bldl\b)(?=.*\b(?:app|ask\w*|uses?|using|form|check-?in|assessment|need\w*|estimate)\b)")


@lru_cache(maxsize=1)
def positions() -> dict[str, dict[str, Any]]:
    return {item["id"]: item for item in json.loads(PATH.read_text(encoding="utf-8"))["positions"]}


def find(message: str, before: str = "") -> dict[str, Any] | None:
    """The settled answer to this question. `before`: the earlier question, for one that names no subject itself ("which is better?")."""
    if not wants_a_decision(message):
        return None
    text = f"{normalise(before)} {normalise(message)}".strip()
    for name, (needed, but_not) in _MATCH.items():
        if name == "smoking_or_pressure" and about_them(message):
            continue  # what weighs more for this person is in their own estimate
        if all(re.search(pattern, text) for pattern in needed) and not (but_not and re.search(but_not, text)):
            return positions()[name]
    return None


def reply(position: dict[str, Any]) -> str:
    """The settled answer as the patient reads it when the AI does not write one."""
    rest = " ".join(part for part in (position["exception"], position["so"]) if part)
    return f"**{position['verdict']}** {position['why']}\n\n{rest}"


def about_the_form(message: str) -> str | None:
    """"Why does the app ask for HDL and not LDL?": always the same answer, so no AI."""
    return reply(positions()["why_hdl_not_ldl"]) if _WHY_HDL.search(normalise(message)) else None


def for_ai(position: dict[str, Any]) -> dict[str, str]:
    found = {"verdict": position["verdict"], "main_reason": position["why"], "one_exception": position["exception"], "what_to_do": position["so"]}
    return {name: text for name, text in found.items() if text}


def excerpts(position: dict[str, Any]) -> list[dict[str, Any]]:
    """Its sources, in the form of search results, so that they are cited and checked like any other."""
    public = {source.id: source for source in chatbot_education.sources()}
    found = []
    for number, item in enumerate(position["evidence"]):
        education = public.get(item["source_id"])
        source = education or SOURCES_BY_ID[item["source_id"]]
        found.append({
            "id": f"position:{position['id']}:{number}", "kind": chatbot_education.KIND if education else "guideline", "source_id": source.id, "source_name": source.short_name,
            "region": source.region, "topic": item["section"], "section": item["section"], "content": item["text"], "page": item.get("page"), **({"url": source.source_url} if education else {}),
        })
    return found


# ---------- how to answer ----------


def first_to_change(message: str, factors: list[dict[str, Any]]) -> str | None:
    """"What one thing should I change first?" without the AI: the factor that adds most to their estimate and can change."""
    if not _ONE_THING.search(normalise(message)):
        return None
    factor = next((item["factor"] for item in factors if item["can_change"]), None)
    return factor and f"**Start with {factor[0].lower()}{factor[1:]}.** Of the things you can change, it adds most to your estimate."


def guidance(message: str, position: dict[str, Any] | None) -> str:
    """For the AI. No figures in here: the number check would take them for figures the reply may use."""
    lines = ["They want a decision, so decide. The first sentence is the answer: name the one that matters more, or say plainly that it is good, bad, better or worse."]
    if position is not None:
        lines.append("\"settled_answer\" holds what the guidelines conclude. Give that verdict, in your own words, and do not soften it. Use only what it and the excerpts say: no health claim, food or tip of your own.")
    elif about_them(message):
        lines.append("Choose for this person: if the context lists what raises their estimate, biggest first, the one highest on that list that they asked about and can change is the answer. Name it with their value if it is given, and say that it weighs most in their estimate. Otherwise choose the value furthest from normal.")
    else:
        lines.append("Judge from the excerpts and well-established knowledge. If it turns on something, such as age or what it replaces, say which way it goes for most people and what would change that. Only if there is truly no clear winner, say so in the first sentence and name the one to act on first, with the reason. If the excerpts do not compare the two, say in a few words that no guideline here ranks them and that this is the more likely answer.")
    lines.append("Then the main reason, then at most one exception that would change the answer, then what follows from it. Stop there.")
    lines.append("Never open with \"both\", \"neither\", \"it depends\" or a description of each side, and do not end by sending them to a doctor or to another page unless a value in the context calls for it. A line in \"limits\" matters only if you suggest that kind of exercise or food: otherwise leave the subject out. Short: four or five sentences.")
    if not about_them(message):
        lines.append("This is a general question. Do not mention this person's check-in, values, estimate or plan, and do not bring up the app or what it measures.")
    return " ".join(lines)
