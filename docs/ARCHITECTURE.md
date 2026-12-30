# Architecture

Public Kira (`kira-rag-server`) is a standalone, server-hosted RAG web app for
intranet use. Browsers render the UI only; all reasoning happens server-side.

```
Browser (any LAN device)
   │  http://<server-ip>:8095
   ▼
FastAPI (backend/main.py) ── static mount ──► frontend/ (HTML/JS/CSS)
   │
   ├── POST /api/chat ──► routing.py (forms sidecar) ─┐
   │                    └► rag.py (hybrid retrieval) ─┤──► context ──► LLM
   ├── POST /api/documents ─► parse ─► chunk ─► index │
   ├── docs/drop/ watcher (15 s poll) ─► same path ───┘
   └── WS /ws/voice ─► stub hooks (Step 2: Whisper/Piper)
                              │
              llama-swap on the server :11434/v1
              ├─ /chat/completions  (qwen4-35b-a3b)
              ├─ /embeddings        (embed-bge-m3)
              └─ /rerank            (rerank-bge-m3)
```

## Backend components

| File             | Responsibility |
|------------------|----------------|
| `backend/main.py`    | FastAPI app: HTTP/WS routes, static frontend mount, `docs/drop/` watcher, lifespan (index load + watcher task). |
| `backend/rag.py`     | Parsing, chunking, `HybridIndex` (BM25 + dense + RRF + rerank), persistence, LLM answer generation with the citation/refusal contract. |
| `backend/routing.py` | `FormsRouter`: loads `data/forms_routing.json`, normalized exact lookup, verbatim context rendering. |
| `backend/config.py`  | Frozen `Settings` dataclass loaded from `.env`; privacy-mode detection; all paths. |

## Chat request lifecycle (`POST /api/chat`)

1. **Forms routing lookup** runs *first*. The query is normalized
   (lowercased, non-alphanumerics collapsed — `STD-215`, `std 215`, `std215`
   all become `std 215`) and matched exactly against each form's `form_id`,
   `name`, and `keywords`. Containment matches are a fallback. Matches are
   rendered verbatim into an authoritative context block — form answers never
   come from fuzzy PDF retrieval.
2. **Hybrid retrieval** (`HybridIndex.retrieve`):
   - **BM25 leg** — keyword scores over all chunks. Candidates are gated on
     real query-token overlap with each chunk, *not* on a score threshold:
     `rank_bm25`'s raw IDF is 0 for terms appearing in half of a tiny corpus,
     so a `score > 0` gate silently drops everything on small indexes. The
     overlap gate keeps unrelated queries candidate-free (protecting the
     refusal contract) while working at any corpus size.
   - **Dense leg** — query embedded via `embed-bge-m3`; cosine similarity
     against the in-memory numpy matrix (zero-norm rows masked).
   - **RRF fusion** — both ranked lists merged with Reciprocal Rank Fusion,
     `score(i) = Σ 1/(60 + rank + 1)`; top `KIRA_RERANK_POOL` (12) pooled.
   - **Rerank leg** — pool sent to `rerank-bge-m3` (cross-encoder); final
     top `KIRA_TOP_K` (5) returned with `document / section / page / text`.
3. **Answer generation** — contexts become numbered blocks:
   ```
   [1] Document: policy.pdf | Section: Reimbursement | Page: 2
   Employees must submit expense reports within 30 days...

   FORM ROUTING SIDECAR (authoritative structured data):
   FORM: STD 215 — Standard Service Request ...
   ```
   The system prompt enforces: answer only from context, cite inline `[1]`,
   and reply with the exact refusal sentence when context is insufficient.
   Temperature is clamped to 0.0–0.2 regardless of `.env`.
4. **Response** — `{answer, citations, form_routes}`.

## Document ingestion

Two paths into the same pipeline (`parse_document → chunk_text → add_chunks`):

- **Upload** — UI button or `POST /api/documents` (multipart, `.pdf/.md/.txt`).
- **Watched drop folder** — asyncio task polls `docs/drop/` every 15 s.
  A shared `_DROP_SEEN` set prevents double-indexing uploads.

Parsing is structure-aware:

| Type | Section strategy | Page numbers |
|------|------------------|--------------|
| PDF | one section per page | yes (citations show `p.N`) |
| MD | split on `#` headings | no |
| TXT | single section (stem) | no |

Each section is chunked with a **1,200-char sliding window / 200-char overlap**
(configurable). Re-uploading the same filename replaces the old version
(`remove_document` first). Whitespace is normalized before chunking.

## Storage & persistence

v0.1 keeps the vector store **in-process (numpy)** with an on-disk snapshot:

- `data/index/chunks.json` — chunk metadata + verbatim text
- `data/index/embeddings.npy` — `(n, dim)` float32 matrix, row-aligned

Loaded at startup; written after every mutation. For larger corpora or
multi-process deployments, swap in ChromaDB/Qdrant by replacing only
`HybridIndex` — all callers use `retrieve()` / `add_chunks()` /
`remove_document()` / `load()` / `save()`.

## Failure & degradation matrix

| Failure | Behavior |
|---------|----------|
| Embeddings endpoint down (index time) | Chunks indexed with zero-padded vectors; BM25-only; dense leg masked until re-index. |
| Embeddings endpoint down (query time) | Dense leg skipped; BM25 + rerank (if up) still run. |
| Reranker endpoint down | RRF ordering used; final ordering degrades gracefully. |
| LLM endpoint down | `POST /api/chat` returns 502 with a clear detail message. |
| Empty index / no candidates | Deterministic refusal string, no LLM call. |
| Malformed `forms_routing.json` | Logged; router starts empty; RAG unaffected. |
| Corrupt index snapshot | Logged; server starts with empty index. |

## Privacy model

`config.py` checks whether all three model base URLs resolve to loopback or
RFC1918 hosts (`127.0.0.1`, `localhost`, `192.168.*`, `10.*`, `172.*`).
All-local → `privacy_mode = "local"` (green **LOCAL ONLY** badge). Any public
host → `"cloud"` (amber **CLOUD API — EXCERPTS SENT** badge). The frontend
reads `/api/config` on load; the badge flips automatically with `.env`.

## Frontend

Vanilla HTML/JS/CSS, no build step, no dependencies:

- **Left pane** — static SVG portrait (placeholder; swap for a PNG asset),
  canvas speaking ring animated from a Web Audio `AnalyserNode` (mic level
  while listening, sine pulse while "speaking", idle breath when voice on),
  chat log, composer. Answers are scanned for `[n]` markers and rendered as
  clickable citation buttons.
- **Right pane** — Citations drawer (click a card to expand verbatim source;
  `openCitation(n)` from chat links scrolls + expands), Form Routing drawer
  (debounced live search against `/api/forms?q=`), Indexed Documents
  (upload / list / delete).
- **Push-to-talk** — hold Spacebar (ignored while typing in inputs) or hold
  the mic button; gated behind the Voice toggle; mic feed is local-only and
  drives the ring.
- **Silent by default** — text + clickable citations need no audio; voice is
  a one-click toggle (open-plan-office safe).

## Voice stub protocol

`/ws/voice` speaks a stable JSON protocol so Step 2 (Whisper STT + Piper TTS)
drops in without UI changes. See [API.md](API.md#websocket-wsvoice) for the
message contract.