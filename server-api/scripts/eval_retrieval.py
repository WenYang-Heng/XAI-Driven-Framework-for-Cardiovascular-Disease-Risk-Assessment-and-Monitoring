"""Measure the chatbot's guideline retrieval against tests/rag_eval/questions.json.

Usage (from server-api/, needs the built index and OPENAI_API_KEY for the embedding call):
    .venv/Scripts/python -m scripts.eval_retrieval
    .venv/Scripts/python -m scripts.eval_retrieval --label hybrid --out tests/rag_eval/results/hybrid.json

Metrics:
    hit@k  share of in-scope questions where any retrieved excerpt is from an expected source/page range
    MRR    mean reciprocal rank of the first expected excerpt (0 when none is retrieved)
    out-of-scope pass rate  share of out-of-scope questions with no excerpt strong enough to count as in scope
"""

import argparse
import inspect
import json
import sys
from collections import defaultdict
from pathlib import Path

from dotenv import load_dotenv

QUESTIONS_PATH = Path(__file__).resolve().parent.parent / "tests" / "rag_eval" / "questions.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--label", default="current", help="Name for this run in the output")
    parser.add_argument("--out", type=Path, help="Write per-question results as JSON")
    parser.add_argument("--verbose", action="store_true", help="Print every question's retrieved excerpts")
    args = parser.parse_args()
    load_dotenv()

    from app.services import chatbot_rag_service
    from app.services.guideline_sources import GUIDELINE_SOURCES

    indexed_sources = {chunk.get("source_id") for chunk in (chatbot_rag_service._load_guideline_index() or ([], None))[0]}
    if not indexed_sources:
        print("No guideline index found; build it first (scripts.build_guideline_index).")
        return 1
    accepts_context = "page_context" in inspect.signature(chatbot_rag_service.retrieve_guidelines).parameters

    questions = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))["questions"]
    results = []
    for item in questions:
        kwargs = {"previous_user_message": item.get("previous_user_message")}
        if accepts_context:
            kwargs["page_context"] = item.get("page_context") or {}
        hits = chatbot_rag_service.retrieve_guidelines(item["question"], **kwargs)
        expected = [tuple(entry) for entry in item["expected"]]
        rank = next(
            (position for position, hit in enumerate(hits, start=1) if _matches(hit, expected)),
            None,
        )
        answerable = any(source_id in indexed_sources for source_id, _, _ in expected)
        results.append(
            {
                "id": item["id"],
                "category": item["category"],
                "question": item["question"],
                "answerable": answerable,
                "rank": rank,
                "in_scope_signal": chatbot_rag_service.has_relevant_guideline(hits),
                "retrieved": [f"{hit.get('source_id')}:p{hit.get('page')}:{hit.get('match')}:{hit.get('score')}" for hit in hits],
            }
        )

    summary = _summarise(results)
    _print_report(args.label, summary, results, args.verbose, sorted(s.id for s in GUIDELINE_SOURCES if s.id in indexed_sources))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({"label": args.label, "summary": summary, "results": results}, indent=2), encoding="utf-8")
    return 0


def _matches(hit: dict, expected: list[tuple[str, int, int]]) -> bool:
    page = hit.get("page")
    return any(hit.get("source_id") == source_id and page is not None and start <= int(page) <= end for source_id, start, end in expected)


def _summarise(results: list[dict]) -> dict:
    by_category: dict[str, list[dict]] = defaultdict(list)
    for result in results:
        by_category[result["category"]].append(result)

    summary: dict = {"categories": {}}
    in_scope = [r for r in results if r["category"] != "out_of_scope"]
    summary["overall"] = _metrics(in_scope)
    summary["overall_answerable"] = _metrics([r for r in in_scope if r["answerable"]])
    for category, items in by_category.items():
        if category == "out_of_scope":
            passed = sum(1 for r in items if not r["in_scope_signal"])
            summary["categories"][category] = {"n": len(items), "pass_rate": round(passed / len(items), 3)}
        else:
            summary["categories"][category] = _metrics(items)
    return summary


def _metrics(items: list[dict]) -> dict:
    if not items:
        return {"n": 0, "hit_at_k": 0.0, "mrr": 0.0}
    hits = sum(1 for r in items if r["rank"])
    mrr = sum(1 / r["rank"] for r in items if r["rank"]) / len(items)
    return {"n": len(items), "hit_at_k": round(hits / len(items), 3), "mrr": round(mrr, 3)}


def _print_report(label: str, summary: dict, results: list[dict], verbose: bool, sources: list[str]) -> None:
    print(f"== Retrieval evaluation: {label}")
    print(f"Indexed sources: {', '.join(sources)}")
    overall, answerable = summary["overall"], summary["overall_answerable"]
    print(f"All in-scope questions  n={overall['n']:>2}  hit@k={overall['hit_at_k']:.3f}  MRR={overall['mrr']:.3f}")
    print(f"Answerable from index   n={answerable['n']:>2}  hit@k={answerable['hit_at_k']:.3f}  MRR={answerable['mrr']:.3f}")
    for category, metrics in summary["categories"].items():
        if "pass_rate" in metrics:
            print(f"  {category:<14} n={metrics['n']:>2}  pass rate={metrics['pass_rate']:.3f}")
        else:
            print(f"  {category:<14} n={metrics['n']:>2}  hit@k={metrics['hit_at_k']:.3f}  MRR={metrics['mrr']:.3f}")
    misses = [r for r in results if r["category"] != "out_of_scope" and not r["rank"]]
    if misses:
        print("Misses: " + ", ".join(f"{r['id']}{'' if r['answerable'] else '*'}" for r in misses) + "  (* = expected source not indexed)")
    if verbose:
        for r in results:
            print(f"{r['id']} rank={r['rank']} scope={r['in_scope_signal']} {r['question']}")
            for line in r["retrieved"]:
                print(f"    {line}")


if __name__ == "__main__":
    sys.exit(main())
