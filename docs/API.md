# API Reference

Base URL: `http://<server-ip>:8095` · Interactive docs: `/api/docs` (Swagger UI) and `/api/redoc`.

All error responses use FastAPI's shape: `{"detail": "<message>"}`.

## Endpoint summary

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/health` | Liveness + status summary |
| GET | `/api/config` | Privacy mode + voice stub status |
| POST | `/api/chat` | RAG question answering |
| GET | `/api/forms?q=` | Forms routing lookup |
| POST | `/api/documents` | Upload + index a document |
| GET | `/api/documents` | List indexed documents |
| DELETE | `/api/documents/{name}` | Remove document from index |
| WS | `/ws/voice` | Voice hooks (stub in v0.1) |
| GET | `/api/docs` | Swagger UI |

---

## GET /health

```json
{
  "status": "ok",
  "version": "0.1.1",
  "privacy_mode": "local",
  "models": {
    "llm": "qwen4-35b-a3b",
    "embeddings": "embed-bge-m3",
    "reranker": "rerank-bge-m3"
  },
  "indexed_chunks": 42
}
```

## GET /api/config

```json
{
  "privacy_mode": "local",
  "voice": {
    "stt": "stub",
    "tts": "stub",
    "note": "Voice pipeline (Whisper STT / Piper TTS) lands in Step 2 — text chat and RAG are fully functional now."
  }
}
```

The frontend uses `privacy_mode` to render the badge: `local` → green
**LOCAL ONLY**, `cloud` → amber **CLOUD API — EXCERPTS SENT**.

## POST /api/chat

Request:

```json
{ "message": "How do I request facility repairs? Ask about STD 215." }
```

Response `200`:

```json
{
  "answer": "Submit STD 215 to your department coordinator [1]. ...",
  "citations": [
    {
      "rank": 1,
      "document": "facilities-guide.md",
      "section": "Service Requests",
      "page": null,
      "text": "Employees must submit STD 215 ...",
      "score": 0.03279
    }
  ],
  "form_routes": [
    { "form_id": "STD 215", "name": "...", "routing": ["..."], "contacts": [] }
  ]
}
```

- `citations` — the retrieved chunks actually offered to the LLM, in context
  order (`[n]` markers in `answer` map to this array, 1-based).
- `form_routes` — verbatim sidecar matches (empty array when the query
  matched no form).
- `400` empty message · `502` retrieval or LLM endpoint failure (generic
  detail — internals go to the server log).
- When the index is empty / nothing retrieved and no form matched, the server
  short-circuits to the refusal string without calling the LLM:
  `"I don't have enough information in the indexed documents to answer that."`

## GET /api/forms?q=

- `q` empty/omitted → all forms in the sidecar.
- Otherwise normalized exact lookup on `form_id` / `name` / `keywords`, with
  containment as fallback.

```json
{ "forms": [ { "form_id": "STD 215", "name": "...", "routing": [], "contacts": [] } ] }
```

## POST /api/documents

Multipart upload, field name `file`. Allowed: `.pdf`, `.md`, `.txt`.
The file is stored in `docs/drop/` and indexed immediately.

```json
{ "indexed": "policy-test.md", "chunks": 2 }
```

- `413` file exceeds `KIRA_MAX_UPLOAD_MB` (default 100 MB) · `415`
  unsupported file type · `422` extraction/indexing failure (a rejected file
  is removed from `docs/drop/`).
- Re-uploading the same filename replaces the previous version.

## GET /api/documents

```json
{ "documents": [ { "name": "policy-test.md", "chunks": 2 } ] }
```

## DELETE /api/documents/{name}

Removes all chunks for the document (and the file in `docs/drop/`).
`404` when no indexed document has that name.

```json
{ "deleted": "policy-test.md" }
```

---

## WebSocket: /ws/voice

JSON messages both ways. v0.1 is a **stub**: the protocol is final, the
backends (Whisper STT / Piper TTS) arrive in Step 2.

Client → server:

| Message | Meaning |
|---------|---------|
| `{"type": "hello"}` | Handshake |
| `{"type": "listen_start"}` | User began push-to-talk |
| `{"type": "audio_chunk", ...}` | Audio payload (Step 2: base64/frames to Whisper) |
| `{"type": "listen_stop"}` | User released push-to-talk |
| `{"type": "speak", "text": "..."}` | Request TTS playback of text |

Server → client:

| Message | Meaning |
|---------|---------|
| `{"type": "ready", "stub": true, ...}` | Connected; stub mode acknowledged |
| `{"type": "listening", "stub": true}` | listen_start acked |
| `{"type": "stt_result", "stub": true, "transcript": null, ...}` | STT outcome — Step 2 fills `transcript`; frontend then auto-sends it as a chat message |
| `{"type": "tts_begin"}` / `{"type": "tts_done", ...}` | TTS lifecycle — Step 2 adds `{"type": "tts_audio", "chunk_b64": ...}` frames |
| `{"type": "error", "message": "..."}` | Unknown message type |

**Step 2 integration points:** replace the stub branches in
`backend/main.py::voice_ws` — pipe `audio_chunk` frames to Whisper and emit
`stt_result` with a real transcript; on `speak`, stream Piper audio as
`tts_audio` frames and drive the frontend ring from playback amplitude.
No frontend changes required.