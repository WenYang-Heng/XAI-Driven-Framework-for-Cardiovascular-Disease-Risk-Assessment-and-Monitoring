"""Evidence for explanations (stage 8, commit 15): short excerpts from US government health pages for the public.

The clinical guidelines say that smoking or high blood sugar raises the risk, but rarely how: clinicians know. These pages do.
They are used when the chat explains something, next to the guidelines and never for advice, targets or action plans. Chosen by
subject, so they need no embedding request. The file is app/knowledge/patient_education.json; its wording is the pages' own.
"""

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.services.guideline_sources import GuidelineSource

PATH = Path(__file__).resolve().parent.parent / "knowledge" / "patient_education.json"
KIND = "patient_education"
LIMIT = 3
_HEART_ATTACK = re.compile(r"\bheart attacks?\b|\bcoronary\b", re.IGNORECASE)
# How plaque narrows an artery and a clot blocks it: where all of these end up.
_LEADS_TO_PLAQUE = {"arteries", "cholesterol", "blood pressure", "blood sugar", "smoking", "heart attack"}


@lru_cache(maxsize=1)
def _load() -> dict[str, Any]:
    return json.loads(PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def sources() -> tuple[GuidelineSource, ...]:
    return tuple(
        GuidelineSource(id=item["id"], filename="", title=item["name"], short_name=item["name"], page_offset=0, include_pages=(), region=item["region"], source_url=item["url"])
        for item in _load()["sources"]
    )


def passages_for(question: str, subjects: set[str]) -> list[dict[str, Any]]:
    """The excerpts on these subjects, best first. The first subject of an excerpt is the one it is mainly about."""
    wanted = subjects | ({"heart attack"} if _HEART_ATTACK.search(question) else set())
    mainly = wanted - {"arteries"} or wanted  # "how does diabetes affect my blood vessels?" is about diabetes
    ranked = sorted(
        ((len(wanted & set(item["subjects"])) + 0.5 * (item["subjects"][0] in mainly), item) for item in _load()["passages"]), key=lambda pair: -pair[0]
    )
    chosen = [item for score, item in ranked if score >= 1][:LIMIT]
    plaque = _load()["passages"][0]
    if chosen and len(chosen) < LIMIT and plaque not in chosen and wanted & _LEADS_TO_PLAQUE:
        chosen.append(plaque)
    named = {source.id: source for source in sources()}
    return [
        {
            "id": item["id"], "kind": KIND, "source_id": item["source_id"], "source_name": named[item["source_id"]].short_name, "region": named[item["source_id"]].region,
            "topic": item["section"], "section": item["section"], "content": item["text"], "url": named[item["source_id"]].source_url,
        }
        for item in chosen
    ]
