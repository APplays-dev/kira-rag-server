# Deployment (single-node LAN server)

## Requirements

- Python **3.11+** (tested on 3.12)
- llama-swap (or any OpenAI-compatible server) on the server, serving:
  - `qwen4-35b-a3b` at `/v1/chat/completions`
  - `embed-bge-m3` at `/v1/embeddings`
  - `rerank-bge-m3` at `/v1/rerank` (or `/v1/rerankings`)
  - Default base URL: `http://127.0.0.1:11434/v1`
- Port **8095** free on the LAN

## Install

```bash
ssh <user>@<your-server>
git clone <repo> kira-rag-server && cd kira-rag-server
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env        # edit only if endpoints/models differ
```

## Run (foreground / dev)

```bash
.venv/bin/python -m uvicorn backend.main:app --host 0.0.0.0 --port 8095
```

Open `http://<server-ip>:8095` from any LAN browser. Smoke test:

```bash
curl -s http://127.0.0.1:8095/health
curl -sI http://127.0.0.1:8095/api/docs | head -1
```

## Run as a service

### systemd (Linux)

`/etc/systemd/system/kira-rag.service`:

```ini
[Unit]
Description=Public Kira RAG server
After=network-online.target

[Service]
Type=simple
User=kira
WorkingDirectory=/opt/kira-rag-server
ExecStart=/opt/kira-rag-server/.venv/bin/python -m uvicorn backend.main:app --host 0.0.0.0 --port 8095
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now kira-rag
journalctl -u kira-rag -f
```

### launchd (macOS dev box)

`~/Library/LaunchAgents/com.kira.rag.plist` with `ProgramArguments` pointing
at the same uvicorn command, `WorkingDirectory` at the project root, then
`launchctl load ~/Library/LaunchAgents/com.kira.rag.plist`.

## Firewall / LAN access

- Linux: `sudo ufw allow 8095/tcp` (or your distro equivalent).
- macOS: System Settings → Network → Firewall → allow Python, or disable.
- Verify from another machine: `curl http://<server-ip>:8095/health`.

## Data & backups

Persist these directories; everything else is reproducible:

| Path | Contents |
|------|----------|
| `data/forms_routing.json` | Forms routing sidecar (hand-maintained — back up!) |
| `data/index/` | Vector-store snapshot (deletable; re-index from `docs/drop/`) |
| `docs/drop/` | Source documents (authoritative copies recommended) |
| `.env` | Local configuration |

Re-index everything after a fresh start: drop the files back into
`docs/drop/` (auto-indexed within ~15 s) or re-POST them to
`/api/documents`.

## Updating

```bash
git pull
.venv/bin/pip install -r requirements.txt
sudo systemctl restart kira-rag     # or relaunch
```

Chunk-size/config changes require re-indexing documents (see
[CONFIGURATION.md](CONFIGURATION.md#retrieval-tuning)).

## Troubleshooting

| Symptom | Check |
|---------|-------|
| `/api/chat` → 502 "LLM endpoint unreachable" | `curl http://127.0.0.1:11434/v1/models` on the server; llama-swap up? model name matches `KIRA_LLM_MODEL`? |
| Answers ignore semantics, keyword-only | Embeddings endpoint down — server log shows `Embeddings endpoint unavailable`; re-upload docs once it's back. |
| Badge says CLOUD API | One of the three `KIRA_*_BASE_URL` values is non-LAN. |
| Upload → 422 | Scanned PDF (no text layer) — OCR first; log shows extraction error. |
| Port busy | `lsof -iTCP:8095 -sTCP:LISTEN`; change `KIRA_PORT`. |
| Empty answers everywhere | Index empty — check `/health` `indexed_chunks` and the right-pane Documents list. |

## Scaling notes (beyond v0.1)

- Target load is 20–50 concurrent requests. A single uvicorn worker handles
  this fine when the LLM is the bottleneck (all GPU work is on llama-swap).
- Run multiple workers only after moving the index to ChromaDB/Qdrant —
  the in-process numpy store is per-worker and would diverge.
- A `docker-compose.yml` for turnkey hosting is planned; add it when the
  deployment target is finalized (image: `python:3.12-slim`, same
  uvicorn command, volume-mount `data/` and `docs/`).