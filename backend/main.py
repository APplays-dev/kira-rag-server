"""FastAPI entry point for kira-rag-server v0.1.

Serves the JSON API and the static frontend (no client installs required).

Run:
    .venv/bin/python -m uvicorn backend.main:app --host 0.0.0.0 --port 8095
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import rag, routing
from .config import settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("kira.main")

ALLOWED_SUFFIXES = {".pdf", ".md", ".txt"}

VOICE_STUB_MESSAGE = (
    "Voice pipeline (Whisper STT / Piper TTS) lands in Step 2 — "
    "text chat and RAG are fully functional now."
)

# Shared between uploads and the drop-folder watcher so nothing indexes twice.
_DROP_SEEN: set[str] = set()


async def _drop_folder_watcher() -> None:
    """Watched ingestion folder: any PDF/MD/TXT dropped in gets indexed."""
    while True:
        try:
            for f in sorted(settings.docs_drop_dir.glob("*")):
                if f.suffix.lower() in ALLOWED_SUFFIXES and f.name not in _DROP_SEEN:
                    _DROP_SEEN.add(f.name)
                    try:
                        n = await rag.index_path(f)
                        log.info("drop-folder: indexed %s (%d chunks)", f.name, n)
                    except Exception:
                        log.exception("drop-folder: failed to index %s", f.name)
        except Exception:
            log.exception("drop-folder watcher error")
        await asyncio.sleep(15)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.docs_drop_dir.mkdir(parents=True, exist_ok=True)
    rag.index.load()
    for f in sorted(settings.docs_drop_dir.glob("*")):
        if f.suffix.lower() in ALLOWED_SUFFIXES:
            _DROP_SEEN.add(f.name)
    task = asyncio.create_task(_drop_folder_watcher())
    log.info("Public Kira v0.1 ready — privacy mode: %s", settings.privacy_mode)
    yield
    task.cancel()


app = FastAPI(
    title="Public Kira — Intranet RAG Server",
    version="0.1.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)


# ---------------------------------------------------------------------------
# Health & config
# ---------------------------------------------------------------------------

@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "version": "0.1.0",
        "privacy_mode": settings.privacy_mode,
        "models": {
            "llm": settings.llm_model,
            "embeddings": settings.embeddings_model,
            "reranker": settings.reranker_model,
        },
        "indexed_chunks": len(rag.index.chunks),
    }


@app.get("/api/config")
def api_config() -> dict:
    return {
        "privacy_mode": settings.privacy_mode,
        "voice": {"stt": "stub", "tts": "stub", "note": VOICE_STUB_MESSAGE},
    }


# ---------------------------------------------------------------------------
# Chat (hybrid RAG + forms routing injection)
# ---------------------------------------------------------------------------

class ChatRequest(BaseModel):
    message: str


@app.post("/api/chat")
async def chat(req: ChatRequest) -> dict:
    message = (req.message or "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="message is required")

    form_matches = routing.router.lookup(message)
    form_context = routing.router.format_for_context(form_matches)

    try:
        contexts = await rag.index.retrieve(message)
    except Exception as exc:
        log.exception("retrieval failed")
        raise HTTPException(status_code=502, detail=f"retrieval failed: {exc}")

    try:
        answer = await rag.generate_answer(message, contexts, form_context)
    except Exception as exc:
        log.exception("llm call failed")
        raise HTTPException(status_code=502, detail=f"LLM endpoint unreachable: {exc}")

    return {"answer": answer, "citations": contexts, "form_routes": form_matches}


# ---------------------------------------------------------------------------
# Forms routing sidecar
# ---------------------------------------------------------------------------

@app.get("/api/forms")
def forms(q: str = "") -> dict:
    if not q.strip():
        return {"forms": routing.router.forms}
    return {"forms": routing.router.lookup(q)}


# ---------------------------------------------------------------------------
# Documents: upload / list / delete + watched drop folder
# ---------------------------------------------------------------------------

@app.post("/api/documents")
async def upload_document(file: UploadFile = File(...)) -> dict:
    filename = Path(file.filename or "").name
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(
            status_code=415,
            detail=f"unsupported file type '{suffix}'. Allowed: {', '.join(sorted(ALLOWED_SUFFIXES))}",
        )
    settings.docs_drop_dir.mkdir(parents=True, exist_ok=True)
    dest = settings.docs_drop_dir / filename
    dest.write_bytes(await file.read())
    _DROP_SEEN.add(dest.name)
    try:
        n = await rag.index_path(dest)
    except Exception as exc:
        log.exception("indexing failed")
        raise HTTPException(status_code=422, detail=f"could not index {dest.name}: {exc}")
    return {"indexed": dest.name, "chunks": n}


@app.get("/api/documents")
def list_documents() -> dict:
    docs: dict[str, int] = {}
    for c in rag.index.chunks:
        docs[c.document] = docs.get(c.document, 0) + 1
    return {"documents": [{"name": k, "chunks": v} for k, v in sorted(docs.items())]}


@app.delete("/api/documents/{name}")
def delete_document(name: str) -> dict:
    if not rag.index.remove_document(name):
        raise HTTPException(status_code=404, detail=f"no indexed document named '{name}'")
    _DROP_SEEN.discard(name)
    drop_file = settings.docs_drop_dir / name
    if drop_file.exists():
        drop_file.unlink()
    return {"deleted": name}


# ---------------------------------------------------------------------------
# Voice WebSocket — clean stub hooks for Step 2 (Whisper STT + Piper TTS)
#
# Protocol (JSON messages):
#   client -> {"type": "hello"}
#   server -> {"type": "ready", "stub": true, ...}
#   client -> {"type": "listen_start"} / {"type": "audio_chunk", ...} / {"type": "listen_stop"}
#   server -> {"type": "stt_result", "stub": true, "transcript": null, ...}  (Step 2: real Whisper text)
#   client -> {"type": "speak", "text": "..."}
#   server -> {"type": "tts_begin"} / {"type": "tts_audio", "chunk_b64": ...} / {"type": "tts_done"}
# ---------------------------------------------------------------------------

@app.websocket("/ws/voice")
async def voice_ws(ws: WebSocket) -> None:
    await ws.accept()
    await ws.send_json({"type": "ready", "stub": True, "message": VOICE_STUB_MESSAGE})
    try:
        while True:
            msg = await ws.receive_json()
            mtype = msg.get("type")
            if mtype in ("hello", "listen_start"):
                await ws.send_json({"type": "listening", "stub": True})
            elif mtype in ("audio_chunk", "audio_end"):
                pass  # Step 2: pipe audio to Whisper STT and emit stt_result
            elif mtype == "listen_stop":
                await ws.send_json(
                    {"type": "stt_result", "stub": True, "transcript": None, "message": VOICE_STUB_MESSAGE}
                )
            elif mtype == "speak":
                await ws.send_json({"type": "tts_begin", "stub": True})
                await ws.send_json({"type": "tts_done", "stub": True, "message": VOICE_STUB_MESSAGE})
            else:
                await ws.send_json({"type": "error", "message": f"unknown message type: {mtype}"})
    except WebSocketDisconnect:
        pass
    except Exception:
        log.exception("voice websocket error")


# Static frontend last so it never shadows the API routes.
app.mount("/", StaticFiles(directory=settings.frontend_dir, html=True), name="frontend")