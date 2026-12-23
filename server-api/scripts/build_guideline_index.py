"""Build the chatbot's guideline knowledge index from the clinical practice guideline PDFs.

Usage (from server-api/):
    .venv/Scripts/python -m scripts.build_guideline_index                       # PDFs in app/knowledge/guidelines/
    .venv/Scripts/python -m scripts.build_guideline_index --pdf-dir "<folder with the PDFs>"
    .venv/Scripts/python -m scripts.build_guideline_index --pdf-dir app/knowledge/guidelines --pdf-dir "<other folder>"
    .venv/Scripts/python -m scripts.build_guideline_index --pdf-dir "<folder>" --dry-run

Writes app/knowledge/index/guideline_chunks.json and guideline_embeddings.npy (both gitignored:
the guidelines are copyrighted, so the extracted text is not committed). Requires OPENAI_API_KEY
unless --dry-run is used.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from dotenv import load_dotenv

from app.services.guideline_sources import GUIDELINE_SOURCES
from app.services.guideline_text import extract_chunks
from app.services.chatbot_rag_service import INDEX_DIR, embedding_model

DEFAULT_PDF_DIR = Path(__file__).resolve().parent.parent / "app" / "knowledge" / "guidelines"

EMBED_BATCH_SIZE = 96


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--pdf-dir",
        action="append",
        type=Path,
        help="Folder containing guideline PDFs; repeat to search several folders (default: app/knowledge/guidelines/)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Extract and report chunks without embedding")
    args = parser.parse_args()
    load_dotenv()
    pdf_dirs = args.pdf_dir or [DEFAULT_PDF_DIR]

    chunks = []
    for source in GUIDELINE_SOURCES:
        if not source.include_pages and not source.table_passages:
            print(f"[todo] {source.short_name}: page ranges not set yet (app/services/guideline_sources.py)")
            continue
        pdf_path = next((folder / source.filename for folder in pdf_dirs if (folder / source.filename).exists()), None)
        if pdf_path is None:
            print(f"[skip] {source.filename} not found in {', '.join(str(folder) for folder in pdf_dirs)}")
            continue
        source_chunks, dropped = extract_chunks(source, pdf_path)
        print(f"[ok]   {source.short_name}: {len(source_chunks)} chunks kept, {dropped} dropped as drug content")
        chunks.extend(source_chunks)

    if not chunks:
        print("No chunks extracted; nothing written.")
        return 1
    if args.dry_run:
        print(f"Dry run: {len(chunks)} chunks, {sum(len(c.text) for c in chunks):,} characters.")
        return 0
    if not os.getenv("OPENAI_API_KEY"):
        print("OPENAI_API_KEY is not set; cannot embed.")
        return 1

    from openai import OpenAI

    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"), timeout=60)
    model = embedding_model()
    vectors: list[list[float]] = []
    for start in range(0, len(chunks), EMBED_BATCH_SIZE):
        batch = chunks[start : start + EMBED_BATCH_SIZE]
        response = client.embeddings.create(model=model, input=[_embedding_text(chunk) for chunk in batch])
        vectors.extend(item.embedding for item in response.data)
        print(f"embedded {min(start + EMBED_BATCH_SIZE, len(chunks))}/{len(chunks)}")

    matrix = np.asarray(vectors, dtype=np.float32)
    matrix /= np.linalg.norm(matrix, axis=1, keepdims=True)

    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    np.save(INDEX_DIR / "guideline_embeddings.npy", matrix)
    payload = {
        "embedding_model": model,
        "built_at": datetime.now(timezone.utc).isoformat(),
        "chunks": [chunk.__dict__ for chunk in chunks],
    }
    (INDEX_DIR / "guideline_chunks.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {len(chunks)} chunks to {INDEX_DIR}")
    return 0


def _embedding_text(chunk) -> str:
    # Section headings give short passages useful context for the embedding.
    return f"{chunk.section}\n{chunk.text}" if chunk.section else chunk.text


if __name__ == "__main__":
    sys.exit(main())
