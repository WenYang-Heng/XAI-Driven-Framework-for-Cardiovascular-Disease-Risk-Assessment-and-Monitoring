"""Does the cited source say what the sentence says? (stage 8, commit 15)

A guideline's name next to a sentence is a promise. The AI often puts the right name next to a sentence the excerpts do not
contain. Here each cited sentence is compared with the excerpts of its source, by the things it states (a clot, damage to the
lining, less salt) and its numbers. A source that says none of it goes; if the ones left do not say all of it, the sentence
stays and the citation goes. No other source is put in its place: tried, and it named worse ones than the AI had. It checks that
the subject is there, not that the meaning is the same.
"""

import re
from collections import Counter
from typing import Any

# What a sentence can state, in the patient's words and the guidelines'.
_STATES = {name: re.compile(pattern, re.IGNORECASE) for name, pattern in {
    "clot": r"\bclot|thromb",
    "breaks open": r"\bbreaks? (?:open|up)|\bbreaking (?:open|up)|burst|ruptur|\bcracks?\b|\bcracking\b|\bcracked\b|\btear(?:s|ing)?\b|unstable",
    "damage": r"damag|injur|irritat|\blining\b|inner layers?|endotheli|inflam|\bharms?\b",
    "narrow": r"narrow|stenos|\bclog|less (?:room|space)",
    "stiff": r"stiff|flexib|harden|arterioscler",
    "plaque": r"plaque|atheroscl|deposit|build-? ?up|\bbuilds? up\b|fatty material",
    "heart attack": r"heart attack|infarct|coronary|heart disease|\b(?:CHD|ACS|CVD|IHD)\b|cardiovascular",
    "stroke": r"\bstrokes?\b|cerebrovasc|\bbrain\b|\bCVD\b|cardiovascular",
    "heart failure": r"heart failure",
    "strain": r"\bstrain|works? (?:too )?hard|greater force|hypertroph|\bthick",
    "salt": r"\bsalt|sodium", "saturated fat": r"saturated|\bSFA\b|\bfried\b", "fibre": r"\bfib(?:re|er)\b|vegetable|fruit|whole ?grain|\boats?\b", "activity": r"exercis|physical activity|\bactive\b|\bwalk|sedentary",
    "weight": r"\bweight|\bBMI\b|obes|overweight", "alcohol": r"alcohol|drinking", "smoking": r"smok|tobacco|cigarette", "quitting": r"\bquit|cessation|\bstop(?:ping)? smoking",
    "LDL": r"\bLDL", "HDL": r"\bHDL", "blood pressure": r"blood pressure|\bBP\b|hypertens", "blood sugar": r"blood (?:sugar|glucose)|diabet|glyc",
}.items()}
# Where every explanation ends. Nearly every source names them, so they say little about whether it supports the sentence.
_OUTCOMES = {"heart attack", "stroke"}
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_SENTENCE_START = re.compile(r"(?<=[.!?])\s+|(?<=[.!?]\*\*)\s+|\n+")  # also after a sentence in bold
_BRACKETS = re.compile(r"[ \t]*\(([^()]*)\)")


def stated(text: str) -> set[str]:
    return {name for name, pattern in _STATES.items() if pattern.search(text)}


def mechanisms(text: str) -> set[str]:
    return stated(text) - _OUTCOMES


def support_citations(reply: str, hits: list[dict[str, Any]], names: dict[str, list[str]]) -> tuple[str, Counter]:
    """(the reply with each citation kept, trimmed or taken out, how often each happened). `names`: the ways to write each source,
    by id. Excerpts without text are taken on trust."""
    content: dict[str, str] = {}
    for hit in hits:
        content[str(hit.get("source_id"))] = f"{content.get(str(hit.get('source_id')), '')} {hit.get('content') or ''}"
    count: Counter = Counter()

    def is_named(source_id: str, text: str) -> bool:
        return any(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE) for name in names[source_id])

    def checked(match: re.Match[str]) -> str:
        cited = [source_id for source_id in content if is_named(source_id, match.group(1))]
        if not cited or any(not content[source_id].strip() for source_id in cited):
            return match.group()
        claims, numbers = _said_before(reply[: match.start()])
        if not (claims or numbers):
            return match.group()
        useful = [source_id for source_id in cited if claims & stated(content[source_id])] or cited
        text = " ".join(content[source_id] for source_id in useful)
        if not (claims <= stated(text) and numbers <= set(_NUMBER.findall(text))):
            count["removed"] += 1
            return ""
        if useful == cited:
            count["kept"] += 1
            return match.group()
        count["trimmed"] += 1
        parts = [part.strip() for part in match.group(1).split(";")]
        return f" ({'; '.join(part for part in parts if any(is_named(source_id, part) for source_id in useful))})"

    return _BRACKETS.sub(checked, reply), count


def _said_before(text: str) -> tuple[set[str], set[str]]:
    """What the sentence before a citation states, and its numbers. "That can lead to a stroke." only names where it ends: then what
    leads there, in the sentence before it, has to be in the source."""
    sentences = [part for part in _SENTENCE_START.split(_BRACKETS.sub("", text).rstrip()) if part.strip()]
    last = sentences[-1] if sentences else ""
    claims = mechanisms(last) or mechanisms(sentences[-2] if len(sentences) > 1 else "") or stated(last)
    return claims, set(_NUMBER.findall(last)) - {"10"}
