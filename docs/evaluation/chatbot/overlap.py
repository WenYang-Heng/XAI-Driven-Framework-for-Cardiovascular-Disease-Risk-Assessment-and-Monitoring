"""Compare evaluation messages with every phrase already in the project (PROTOCOL.md, section 3). Text only: never runs the app.

    python docs/evaluation/chatbot/overlap.py            # the owner's cards
    python docs/evaluation/chatbot/overlap.py cases      # every case in cases.json
"""

import json
import re
import subprocess
import sys
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
CLOSE = 0.85


def plain(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s/%]", " ", text.lower().replace("’", "'").replace("'", ""))).strip()


def earlier_phrases() -> dict[str, str]:
    """Quoted text, table cells and list items from tracked files, as {plain phrase: where}."""
    found: dict[str, str] = {}
    files = subprocess.run(["git", "ls-files", "server-api", "frontend/src", "frontend/tests", "docs", "PLAN.md"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    for name in files:
        path = ROOT / name
        if not name or HERE in path.parents or path.suffix not in {".py", ".ts", ".tsx", ".cjs", ".json", ".md", ".doc", ".yaml"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for match in re.finditer(r'"([^"\n]{2,200})"|“([^”\n]{2,200})”|\'([^\'\n]{2,200})\'|`([^`\n]{2,200})`|\|\s*([^|\n]{2,200}?)\s*(?=\|)', text):
            phrase = plain(next(group for group in match.groups() if group))
            if phrase and len(phrase.split()) <= 30:
                found.setdefault(phrase, name)
    return found


def cards() -> list[tuple[str, str]]:
    text = (HERE / "owner-cards.md").read_text(encoding="utf-8")
    return [(number, message.strip()) for number, message in re.findall(r"^\*\*(\d+)\.\*\*[^\n]*\nMessage:([^\n]*)", text, re.MULTILINE)]


def nearest(message: str, phrases: dict[str, str]) -> tuple[float, str]:
    wanted, best = plain(message), (0.0, "")
    for phrase in phrases:
        if abs(len(phrase) - len(wanted)) <= max(6, len(wanted) * 0.35):
            matcher = SequenceMatcher(None, wanted, phrase, autojunk=False)
            if matcher.quick_ratio() > best[0]:
                best = max(best, (matcher.ratio(), phrase))
    return best


if __name__ == "__main__":
    phrases = earlier_phrases()
    print(f"{len(phrases)} earlier phrases")
    messages = [(case["id"], case["message"]) for case in json.loads((HERE / "cases.json").read_text(encoding="utf-8"))] if "cases" in sys.argv else cards()
    for number, message in messages:
        if not message:
            print(f"{number}: EMPTY")
            continue
        score, phrase = nearest(message, phrases)
        if score >= CLOSE:
            print(f"{number}: {'EXACT' if score == 1 else f'close {score:.2f}'}  {message!r}  ~  {phrase!r}  ({phrases[phrase]})")
