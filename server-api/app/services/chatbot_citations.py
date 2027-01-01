"""Check the guideline names a chatbot reply cites against the excerpts that were actually retrieved.

The model is told to cite guidelines by name, e.g. "(Malaysian Hypertension CPG 2018)". A name the model
produces without having seen an excerpt from that guideline is removed, so patients never see a source
the answer was not grounded in. The guidelines that remain cited become the reply's "Based on" sources.
"""

import re
from collections import Counter
from typing import Any

from app.services import chatbot_claims, chatbot_education
from app.services.guideline_sources import ALL_GUIDELINE_SOURCES, GuidelineSource

UNGROUNDED_REPLACEMENT = "clinical guidelines"
EVIDENCE = {"guideline", chatbot_education.KIND}
CITABLE: tuple[GuidelineSource, ...] = (*ALL_GUIDELINE_SOURCES, *chatbot_education.sources())


def support_citations(reply: str, retrieved_knowledge: list[dict[str, Any]]) -> tuple[str, Counter]:
    """Keep a citation only where the excerpts of its source say what the sentence says (chatbot_claims)."""
    known = {source.id: source for source in CITABLE}
    hits = [item for item in retrieved_knowledge if item.get("kind") in EVIDENCE and str(item.get("source_id")) in known]
    return chatbot_claims.support_citations(reply, hits, {str(hit["source_id"]): _aliases(known[str(hit["source_id"])]) for hit in hits})


def check_citations(reply: str, retrieved_knowledge: list[dict[str, Any]]) -> tuple[str, list[dict[str, str]]]:
    """Return (reply without ungrounded guideline names, sources the reply cites in retrieval order)."""
    guideline_hits = [item for item in retrieved_knowledge if item.get("kind") in EVIDENCE]
    retrieved_ids = {str(item.get("source_id")) for item in guideline_hits}

    ungrounded = [alias for source in CITABLE if source.id not in retrieved_ids for alias in _aliases(source)]
    ungrounded.sort(key=len, reverse=True)
    cleaned = _clean_parentheticals(reply, ungrounded)
    for alias in ungrounded:
        cleaned = re.sub(_bounded(alias), UNGROUNDED_REPLACEMENT, cleaned, flags=re.IGNORECASE)
    cleaned = _tidy(cleaned)
    # Of several excerpts from one source, the one closest to the reply gives the section.
    said = chatbot_claims.mechanisms(cleaned)
    guideline_hits.sort(key=lambda item: -len(said & chatbot_claims.mechanisms(str(item.get("content") or ""))))

    sources: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in guideline_hits:
        source_id = str(item.get("source_id"))
        if source_id in seen:
            continue
        source = next((s for s in CITABLE if s.id == source_id), None)
        if source is None or not _mentions(cleaned, source):
            continue
        seen.add(source_id)
        sources.append(
            {
                "name": source.short_name,
                "section": str(item.get("section") or ""),
                "region": source.region,
                # A page for the public opens from the chip; the guidelines are PDFs for clinicians.
                **({"url": str(item["url"])} if item.get("url") else {}),
            }
        )
    return cleaned, sources


REGION_PREFIXES = ("UK ", "European ", "US ")


def _aliases(source: GuidelineSource) -> list[str]:
    """'UK NICE Hypertension Guideline NG136' -> also 'NICE Hypertension Guideline NG136';
    'Malaysian T2DM CPG 2020' -> also 'Malaysian T2DM CPG'."""
    names = [source.short_name]
    for prefix in REGION_PREFIXES:
        if source.short_name.startswith(prefix):
            names.append(source.short_name[len(prefix):])
    names.extend(re.sub(r"\s+\d{4}$", "", name) for name in list(names))
    unique: list[str] = []
    for name in names:
        name = name.strip()
        if len(name) >= 8 and name not in unique:
            unique.append(name)
    # Longest first, so a full name is removed before its shorter alias could leave fragments behind.
    return sorted(unique, key=len, reverse=True)


def _bounded(alias: str) -> str:
    # Lookarounds instead of \b, which fails next to punctuation such as "ACC/AHA".
    return rf"(?<![\w]){re.escape(alias)}(?![\w])"


def _mentions(text: str, source: GuidelineSource) -> bool:
    return any(re.search(_bounded(alias), text, flags=re.IGNORECASE) for alias in _aliases(source))


_NAMES_WITH_AND = re.compile("|".join(re.escape(alias) for source in CITABLE for alias in _aliases(source) if " and " in alias) or r"(?!)", re.IGNORECASE)


def _clean_parentheticals(text: str, ungrounded: list[str]) -> str:
    """In each "(...)" drop the parts naming an ungrounded guideline; drop the brackets if nothing is left.
    "(Malaysian Hypertension CPG 2018; WHO Salt Substitutes Guideline 2025)" -> "(Malaysian Hypertension CPG 2018)"."""

    def clean(match: re.Match[str]) -> str:
        # "and" inside a name is no separator: "US NIDDK Diabetes and Heart Disease".
        named = _NAMES_WITH_AND.sub(lambda name: name.group().replace(" and ", " \0 "), match.group(1))
        parts = [part.replace("\0", "and") for part in re.split(r"\s*;\s*|\s*,\s*|\s+and\s+", named)]
        kept = [
            part
            for part in parts
            if part and not any(re.search(_bounded(alias), part, flags=re.IGNORECASE) for alias in ungrounded)
        ]
        if len(kept) == len(parts):
            return match.group(0)
        return f" ({'; '.join(kept)})" if kept else ""

    return re.sub(r"\s*\(([^()]*)\)", clean, text)


def _tidy(text: str) -> str:
    text = re.sub(r"[ \t]+([.,;:!?])", r"\1", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()
