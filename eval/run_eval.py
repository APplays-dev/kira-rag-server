"""Starter eval harness for kira-rag-server.

Scores, per golden-set entry:
  - retrieval precision: did the expected document(s) appear in top-k results?
  - citation accuracy:   does the generated answer contain inline [n] citation
    markers and the expected answer keywords? (skipped gracefully when the
    LLM endpoint is unreachable)

Usage:
    .venv/bin/python eval/run_eval.py [--top-k 5]

Results are printed to stdout and saved to eval/last_results.json.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path

# Make `backend` importable when run as a plain script.
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import rag  # noqa: E402
from backend.config import settings  # noqa: E402

GOLDEN_SET = ROOT / "eval" / "golden_set.json"
RESULTS_OUT = ROOT / "eval" / "last_results.json"
CITE_RE = re.compile(r"\[\d+\]")


async def score_entry(entry: dict, top_k: int) -> dict:
    question = entry["question"]
    expected_docs = set(entry.get("expected_documents", []))

    # --- retrieval leg (BM25 always; dense/rerank degrade gracefully) ---
    contexts = await rag.index.retrieve(question, top_k=top_k)
    retrieved_docs = {c["document"] for c in contexts}
    if expected_docs:
        precision = len(expected_docs & retrieved_docs) / len(expected_docs)
    else:
        precision = 1.0 if retrieved_docs else 0.0

    # --- generation + citation leg ---
    citation_ok: bool | None = None
    keywords_ok: bool | None = None
    answer = ""
    try:
        answer = await rag.generate_answer(question, contexts)
        citation_ok = bool(CITE_RE.search(answer)) or answer == rag.REFUSAL
        keywords = [k.lower() for k in entry.get("expected_answer_keywords", [])]
        keywords_ok = all(k in answer.lower() for k in keywords) if keywords else None
    except Exception as exc:
        answer = f"<skipped: {exc}>"

    return {
        "id": entry.get("id", "?"),
        "question": question,
        "retrieval_precision": round(precision, 3),
        "retrieved_documents": sorted(retrieved_docs),
        "citation_ok": citation_ok,
        "keywords_ok": keywords_ok,
        "answer_preview": answer[:200],
    }


async def main(top_k: int) -> int:
    entries = json.loads(GOLDEN_SET.read_text(encoding="utf-8"))["entries"]
    rag.index.load()
    print(f"Evaluating {len(entries)} golden-set entries (top_k={top_k}, "
          f"index has {len(rag.index.chunks)} chunks)\n")

    results = []
    for entry in entries:
        r = await score_entry(entry, top_k)
        results.append(r)
        print(f"  [{r['id']}] precision={r['retrieval_precision']:.2f} "
              f"citation={'n/a' if r['citation_ok'] is None else r['citation_ok']} "
              f"keywords={'n/a' if r['keywords_ok'] is None else r['keywords_ok']}")
        print(f"        Q: {r['question']}")
        print(f"        docs retrieved: {r['retrieved_documents'] or '—'}")

    precisions = [r["retrieval_precision"] for r in results]
    cite_scores = [r["citation_ok"] for r in results if r["citation_ok"] is not None]
    summary = {
        "top_k": top_k,
        "entries": len(results),
        "mean_retrieval_precision": round(sum(precisions) / len(precisions), 3) if precisions else None,
        "citation_accuracy": (round(sum(cite_scores) / len(cite_scores), 3) if cite_scores else None),
        "results": results,
    }
    RESULTS_OUT.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nMean retrieval precision: {summary['mean_retrieval_precision']}")
    print(f"Citation accuracy:        {summary['citation_accuracy']}")
    print(f"Saved -> {RESULTS_OUT}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=" kira-rag-server eval harness")
    parser.add_argument("--top-k", type=int, default=settings.top_k)
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main(args.top_k)))