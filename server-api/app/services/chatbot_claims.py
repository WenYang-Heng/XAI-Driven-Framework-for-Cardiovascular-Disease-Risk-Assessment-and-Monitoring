"""Does the cited source say what the sentence says? (stage 8, commit 15)

A guideline's name next to a sentence is a promise. The AI often puts the right name next to a sentence the excerpts do not
contain. Here each cited sentence is compared with the excerpts of its source, by the things it states (a clot, damage to the
lining, less salt) and its numbers. A source that says none of it goes. What is then still unsupported has to be in one single
excerpt, which is cited as well; if there is none, the sentence stays and the citation goes. It checks that the subject is there,
not that the meaning is the same.
"""

import re
from collections import Counter
from typing import Any

from app.services.guideline_sources import GuidelineSource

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
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_SENTENCE_START = re.compile(r"(?<=[.!?])\s+|\n+")
_BRACKETS = re.compile(r"[ \t]*\(([^()]*)\)")


def stated(text: str) -> set[str]:
    return {name for name, pattern in _STATES.items() if pattern.search(text)}


def support_citations(reply: str, hits: list[dict[str, Any]], names: dict[str, list[str]], sources: dict[str, GuidelineSource]) -> tuple[str, Counter]:
    """(the reply with each citation kept, replaced or taken out, how often each happened). `names`: the ways to write each source,
    by id. Excerpts without text are taken on trust."""
    content: dict[str, str] = {}
    for hit in hits:
        content[str(hit.get("source_id"))] = f"{content.get(str(hit.get('source_id')), '')} {hit.get('content') or ''}"
    count: Counter = Counter()

    def cited_in(text: str) -> list[str]:
        return [source_id for source_id in content if any(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE) for name in names[source_id])]

    def says(source_ids: list[str], claims: set[str], numbers: set[str]) -> bool:
        text = " ".join(content[source_id] for source_id in source_ids)
        return claims <= stated(text) and numbers <= set(_NUMBER.findall(text))

    def in_one_excerpt(claims: set[str], numbers: set[str]) -> list[str]:
        for hit in hits:
            text = str(hit.get("content") or "")
            if claims <= stated(text) and numbers <= set(_NUMBER.findall(text)):
                return [str(hit.get("source_id"))]
        return []

    def checked(match: re.Match[str]) -> str:
        cited = cited_in(match.group(1))
        before = _BRACKETS.sub("", reply[: match.start()]).rstrip()
        sentence = next((part for part in reversed(_SENTENCE_START.split(before)) if part.strip()), "")
        claims, numbers = stated(sentence), set(_NUMBER.findall(sentence)) - {"10"}
        if not cited or not (claims or numbers) or any(not content[source_id].strip() for source_id in cited):
            return match.group()
        useful = [source_id for source_id in cited if claims & stated(content[source_id])] or cited
        if says(useful, claims, numbers):
            count["kept" if useful == cited else "trimmed"] += 1
            chosen = useful
        else:
            chosen = in_one_excerpt(claims, numbers)
            if not chosen:
                text = " ".join(content[source_id] for source_id in useful)
                rest, figures = claims - stated(text), numbers - set(_NUMBER.findall(text))
                # A little of the sentence in each of two sources is not support: the cited ones must carry at least half.
                if len(rest) * 2 <= len(claims) and (more := in_one_excerpt(rest, figures)):
                    chosen = [*useful, *(source_id for source_id in more if source_id not in useful)]
            count["replaced" if chosen else "removed"] += 1
        return f" ({'; '.join(sources[source_id].short_name for source_id in chosen)})" if chosen else ""

    return _BRACKETS.sub(checked, reply), count
