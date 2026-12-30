# Contributing to Public Kira

Thanks for your interest! Public Kira is an MIT-licensed, self-hosted intranet
RAG assistant, and contributions of all sizes are welcome.

## Ways to contribute

- 🐛 Report bugs (use the bug report template)
- 💡 Suggest features (use the feature request template)
- 📖 Improve docs, translations, or the user guides
- 🧪 Expand `eval/golden_set.json` with real-world Q&A patterns
- 🛠️ Pick up a [good first issue](#good-first-issues)

## Development setup

```bash
git clone https://github.com/<your-username>/kira-rag-server.git
cd kira-rag-server
python3.12 -m venv .venv            # Python 3.11+ required
.venv/bin/pip install -r requirements.txt   # or -r requirements.lock.txt for the exact verified set
cp .env.example .env
.venv/bin/python -m uvicorn backend.main:app --host 0.0.0.0 --port 8095
```

Open `http://localhost:8095`. **No GPU or model server needed to start** —
the system degrades gracefully to BM25-only retrieval when the embeddings /
reranker / LLM endpoints are unreachable. For the full pipeline, point the
`.env` URLs at any OpenAI-compatible server (llama-server, vLLM, SGLang,
llama-swap, or a cloud provider — the privacy badge will correctly flip to
"CLOUD API — EXCERPTS SENT").

## Before you open a PR

```bash
# 1. Everything compiles
.venv/bin/python -m compileall -q backend eval

# 2. Server boots and answers health checks
.venv/bin/python -m uvicorn backend.main:app --port 8095 &
sleep 3
curl -sf http://127.0.0.1:8095/health && curl -sfI http://127.0.0.1:8095/api/docs

# 3. Frontend parses
node --check frontend/app.js

# 4. Eval harness runs (with whatever corpus you have indexed)
.venv/bin/python eval/run_eval.py
```

## Code conventions

- **Python 3.11+** with type hints and a module docstring explaining *why*,
  not just *what*.
- **Lean dependencies**: the v0.1 dependency list is deliberately small
  (FastAPI, uvicorn, httpx, numpy, rank-bm25, pypdf). Justify any addition
  in your PR description.
- **Stable retrieval interface**: everything talks to `HybridIndex` through
  `retrieve()` / `add_chunks()` / `remove_document()`. Keep it that way so
  the vector store can be swapped (ChromaDB/Qdrant) without touching callers.
- **Frontend is vanilla** HTML/JS/CSS — no build step, no frameworks, no
  client-side installs (a hard project rule).
- **Privacy first**: never send document excerpts or queries off-LAN by
  default. Any new outbound call must be opt-in and reflected in the privacy
  badge logic (`backend/config.py::privacy_mode`).
- **Citation & refusal contract is sacred**: answers must come only from
  retrieved context, cite inline `[n]`, and refuse explicitly otherwise.
  Temperature stays clamped to 0.0–0.2.

## Project rules

- Scope: this repo is the public server + browser UI only.
- Stay self-contained — no coupling with unrelated projects.
- Public baseline documents only by default; user documents remain local.
- No client-side installs — the browser handles mic, speaker, and UI only.
- Zero heavy GPU load on the web server: all model work belongs to
  llama-swap/Ollama.

## Good first issues

- `docker-compose.yml` for turnkey hosting
- OCR ingestion path for scanned PDFs
- inotify/FSEvents instead of the 15 s drop-folder poll
- ChromaDB or Qdrant adapter behind `HybridIndex`
- Step 2 voice: Whisper STT + Piper TTS behind the existing `/ws/voice`
  protocol (see `docs/ROADMAP.md`)
- More golden-set entries + LLM-as-judge faithfulness scoring

## Pull requests

- One focused change per PR; describe the *why* and link related issues.
- Update `docs/` and `CHANGELOG.md` for any behavior change.
- Keep the privacy story intact — security-sensitive changes need extra care
  (see [SECURITY.md](SECURITY.md)).

By contributing, you agree that your contributions will be licensed under
the [MIT License](LICENSE).