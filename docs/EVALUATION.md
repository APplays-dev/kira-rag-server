# Evaluation

`eval/run_eval.py` scores the two things that matter for a RAG assistant:
**retrieval precision** (did the right documents come back?) and
**citation accuracy** (does the answer cite sources and contain the expected
facts?). It is a starter harness — extend it as the golden set grows.

## Running

```bash
.venv/bin/python eval/run_eval.py            # default top_k from .env (5)
.venv/bin/python eval/run_eval.py --top-k 3  # tighter
```

Results print to stdout and are saved to `eval/last_results.json`
(git-ignored). The index is loaded from `data/index/` — run it on a machine
with the corpus indexed (on the deployment server) for meaningful numbers.

## Golden set schema (`eval/golden_set.json`)

```json
{
  "version": "0.1",
  "entries": [
    {
      "id": "gs-001",
      "question": "What is the expense reimbursement deadline?",
      "expected_documents": ["policy-expenses.pdf"],
      "expected_answer_keywords": ["30 days"],
      "citation_required": true,
      "form_routing_expected": "STD 215"
    }
  ]
}
```

| Field | Required | Meaning |
|-------|----------|---------|
| `id` | yes | Stable identifier for diffing runs |
| `question` | yes | The user query, exactly as it would be typed |
| `expected_documents` | yes | Filenames that **must** appear in top-k retrieval |
| `expected_answer_keywords` | no | Lowercased substrings the answer must contain |
| `citation_required` | no | Whether the answer must carry `[n]` markers (or refuse) |
| `form_routing_expected` | no | Form ID the sidecar should match for this query |

> The three shipped entries are clearly-labeled **placeholders** — replace
> them with real intranet Q&A (and index those documents) before trusting
> any scores.

## Metrics

- **Retrieval precision** per entry:
  `|expected_documents ∩ retrieved_documents| / |expected_documents|`
  (retrieved = documents appearing anywhere in top-k).
- **Citation accuracy**: fraction of entries where the answer contains an
  inline `[n]` marker *or* is the exact refusal string. Entries where the
  LLM endpoint is unreachable are excluded (`null`), not counted as failures.
- **Keyword check**: all `expected_answer_keywords` present in the answer.

Output summary:

```json
{
  "top_k": 5,
  "entries": 3,
  "mean_retrieval_precision": 0.83,
  "citation_accuracy": 1.0,
  "results": [ ... per-entry detail ... ]
}
```

## Workflow

1. Write/extend entries in `eval/golden_set.json` from real user questions.
2. Index the referenced documents (upload or `docs/drop/`).
3. Run the harness; record `mean_retrieval_precision` and
   `citation_accuracy` as your baseline.
4. Tune one knob at a time — `KIRA_TOP_K`, `KIRA_CHUNK_SIZE/OVERLAP`,
   `KIRA_RERANK_POOL` — re-index after chunk changes, re-run, compare
   `last_results.json`.

## Ideas for later

- Faithfulness scoring (answer sentences vs. cited chunk text) via an
  LLM-as-judge pass.
- Refusal precision: add "should refuse" entries (questions whose answers
  are *not* in the corpus) and assert the exact refusal string.
- Forms-routing recall: assert `form_routing_expected` appears in the
  `/api/chat` response's `form_routes` for those entries.