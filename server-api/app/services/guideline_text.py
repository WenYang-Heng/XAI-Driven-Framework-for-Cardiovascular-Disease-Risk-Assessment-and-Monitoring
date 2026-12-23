"""PDF text extraction, cleaning and chunking for the guideline knowledge index.

Used only by scripts/build_guideline_index.py; the API never reads the PDFs at runtime.
"""

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from app.services.guideline_sources import GuidelineSource

TARGET_CHUNK_CHARS = 900
MIN_CHUNK_CHARS = 200
OVERLAP_SENTENCES = 1
BOILERPLATE_PAGE_SHARE = 0.25

# "7.1 Hypertension and Diabetes Mellitus" / "4. NON-PHARMACOLOGICAL MANAGEMENT": a dotted number, then a short title.
SECTION_HEADING = re.compile(r"^(\d{1,2}\.(?:\d{1,2}\.?){0,3})\s+([A-Z][^.:;]{2,70})$")
MAX_HEADING_WORDS = 9
MIN_DEDUPE_LINE_CHARS = 40
PAGE_NUMBER_LINE = re.compile(r"^\d{1,3}$")
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z(•])")

DOSE_PATTERN = re.compile(r"\b\d+(?:\.\d+)?\s?(?:mg|mcg|µg|ug|mmol/day|mg/day|g/day|units?)\b", re.IGNORECASE)
# One mention of a specific drug or drug class drops a chunk; generic treatment words need two mentions.
DRUG_TERMS = (
    "acei", "ace inhibitor", "angiotensin", "arb", "ccb", "calcium channel", "beta-blocker", "ß-blocker",
    "β-blocker", "diuretic", "thiazide", "spironolactone", "amlodipine", "nifedipine", "perindopril",
    "lisinopril", "enalapril", "captopril", "ramipril", "losartan", "valsartan", "telmisartan", "irbesartan",
    "candesartan", "atenolol", "bisoprolol", "metoprolol", "carvedilol", "labetalol", "methyldopa",
    "hydralazine", "indapamide", "hydrochlorothiazide", "statin", "atorvastatin", "rosuvastatin",
    "simvastatin", "pravastatin", "ezetimibe", "fenofibrate", "fibrate", "pcsk", "inclisiran", "evolocumab",
    "alirocumab", "bempedoic", "niacin", "aspirin", "clopidogrel", "ticagrelor", "warfarin", "anticoagula",
    "antiplatelet", "metformin", "sglt2", "glp-1", "sulphonylurea", "sulfonylurea", "nicotine replacement",
    "varenicline", "bupropion", "cytisine", "nrt", "orlistat", "insulin", "dpp-4", "pioglitazone",
)
TREATMENT_TERMS = ("pharmacological", "pharmacotherap", "monotherapy", "combination therapy", "prescrib", "drug")
TREATMENT_TERM_LIMIT = 2
PREFIX_TERMS = {"prescrib", "anticoagula", "pcsk", "glp-1", "sglt2", "pharmacotherap"}
MIN_KEEP_CHARS = 120
PAGE_RANGE_SUFFIX = re.compile(r"\d+(?:\s*-\s*\d+)?$")


@dataclass
class GuidelineChunk:
    id: str
    source_id: str
    page: int
    section: str
    text: str


def extract_chunks(source: GuidelineSource, pdf_path: Path) -> tuple[list[GuidelineChunk], int]:
    """Return (kept chunks, number of chunks dropped by the drug filter)."""
    from pypdf import PdfReader

    reader = PdfReader(str(pdf_path))
    page_lines = [_lines(page.extract_text() or "") for page in reader.pages]
    boilerplate = _boilerplate_lines(page_lines)

    kept: list[GuidelineChunk] = []
    dropped = 0
    section = ""
    seen_lines: set[str] = set()
    for start, end in source.include_pages:
        section = ""  # don't carry a heading across an excluded gap
        for printed_page in range(start, end + 1):
            index = printed_page + source.page_offset - 1
            if index < 0 or index >= len(page_lines):
                continue
            lines = []
            for line in page_lines[index]:
                if line in boilerplate or PAGE_NUMBER_LINE.match(line):
                    continue
                # Some PDFs repeat earlier pages' text as hidden layers; keep only the first occurrence.
                if len(line) >= MIN_DEDUPE_LINE_CHARS:
                    if line in seen_lines:
                        continue
                    seen_lines.add(line)
                lines.append(line)
            for section, text in _chunk_page(lines, section):
                if len(text) < MIN_KEEP_CHARS:
                    continue
                if is_drug_content(text):
                    dropped += 1
                    continue
                kept.append(
                    GuidelineChunk(
                        id=f"{source.id}:p{printed_page}:{len(kept)}",
                        source_id=source.id,
                        page=printed_page,
                        section=section,
                        text=text,
                    )
                )
    for printed_page, table_section, text in source.table_passages:
        kept.append(
            GuidelineChunk(
                id=f"{source.id}:p{printed_page}:table{len(kept)}",
                source_id=source.id,
                page=printed_page,
                section=table_section,
                text=text,
            )
        )
    return kept, dropped


def is_drug_content(text: str) -> bool:
    lowered = text.lower()
    if any(re.search(_term_pattern(term), lowered) for term in DRUG_TERMS):
        return True
    treatment_hits = len({term for term in TREATMENT_TERMS if re.search(_term_pattern(term), lowered)})
    # Amounts alone are common in diet advice ("<2 g/day of sodium"); they only count alongside treatment wording.
    if DOSE_PATTERN.search(text):
        treatment_hits += 1
    return treatment_hits >= TREATMENT_TERM_LIMIT


def _term_pattern(term: str) -> str:
    # Prefix terms ("prescrib", "anticoagula", "pcsk") match word starts; the rest must be whole words (plural ok).
    if term in PREFIX_TERMS:
        return rf"\b{re.escape(term)}"
    return rf"\b{re.escape(term)}s?\b"


def _lines(text: str) -> list[str]:
    return [re.sub(r"\s+", " ", line).strip() for line in text.splitlines() if line.strip()]


def _boilerplate_lines(page_lines: list[list[str]]) -> set[str]:
    """Running headers/footers: lines that repeat on a large share of pages."""
    counts = Counter(line for lines in page_lines for line in set(lines))
    threshold = max(3, int(len(page_lines) * BOILERPLATE_PAGE_SHARE))
    return {line for line, count in counts.items() if count >= threshold}


def _heading(line: str) -> str | None:
    match = SECTION_HEADING.match(line)
    if not match:
        return None
    number, title = match.group(1), match.group(2).strip()
    if len(title.split()) > MAX_HEADING_WORDS or PAGE_RANGE_SUFFIX.search(title):
        return None  # long numbered list items, or contents-page lines ending in page numbers
    if number.count(".") == 1 and number.endswith(".") and not title.isupper():
        return None  # "8. In patients with..." is a list item; chapter headings like "4. LIFESTYLE" are upper case
    return f"{match.group(1).rstrip('.')} {match.group(2).strip()}"


def _chunk_page(lines: list[str], section: str) -> list[tuple[str, str]]:
    """Split a page into (section, chunk) pairs, starting a new segment at each section heading.

    The last pair always carries the page's final section (possibly with empty text) so the
    caller can continue that section on the next page.
    """
    segments: list[tuple[str, list[str]]] = [(section, [])]
    for line in lines:
        heading = _heading(line)
        if heading:
            segments.append((heading, [line]))
        else:
            segments[-1][1].append(line)

    chunks: list[tuple[str, str]] = []
    for segment_section, segment_lines in segments:
        chunks.extend((segment_section, text) for text in _chunk_text(segment_lines))
    chunks.append((segments[-1][0], ""))
    return chunks


def _chunk_text(lines: list[str]) -> list[str]:
    text = " ".join(lines)
    text = re.sub(r"(\w)- (\w)", r"\1\2", text)  # re-join words hyphenated across lines
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) < MIN_CHUNK_CHARS:
        return [text] if len(text) >= 80 else []

    sentences = [sentence.strip() for sentence in SENTENCE_SPLIT.split(text) if sentence.strip()]
    chunks: list[str] = []
    current: list[str] = []
    for sentence in sentences:
        current_length = len(" ".join(current))
        if current_length >= MIN_CHUNK_CHARS and current_length + len(sentence) > TARGET_CHUNK_CHARS:
            chunks.append(" ".join(current))
            current = current[-OVERLAP_SENTENCES:] if OVERLAP_SENTENCES else []
        current.append(sentence)
    if current:
        tail = " ".join(current)
        if chunks and len(tail) < MIN_CHUNK_CHARS:
            chunks[-1] = f"{chunks[-1]} {tail}"
        else:
            chunks.append(tail)
    return chunks
