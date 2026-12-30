# Roadmap

## v0.1 (shipped)

- Text chat with hybrid RAG (BM25 + dense + RRF + rerank), inline citations,
  strict refusal contract.
- PDF/MD/TXT upload + watched `docs/drop/` ingestion.
- Forms routing sidecar (`data/forms_routing.json`, STD 215 public sample).
- Two-pane silent-by-default UI, privacy badge, push-to-talk scaffolding.
- Eval starter (golden set + precision/citation scorer).
- Voice stubs on a final WebSocket protocol.

## Step 2 — Voice (Whisper STT + Piper TTS)

The `/ws/voice` protocol and all frontend wiring already exist; only the
server branches are stubbed.

- **STT**: pipe `audio_chunk` frames from the browser (MediaRecorder /
  PCM chunks) to a Whisper endpoint; emit `stt_result` with a real
  `transcript`. The frontend already auto-sends transcripts as chat messages.
- **TTS**: on `speak`, stream Piper audio as `tts_audio` frames
  (`chunk_b64`); frontend plays them through Web Audio and feeds playback
  amplitude into the existing speaking-ring animation (currently a sine
  pulse stub).
- Suggested home: a small `backend/voice.py` module imported by `main.py`,
  keeping the WS handler thin.
- Portrait: swap the placeholder SVG for the approved static PNG (still
  100% client-side).
- **Security**: add an Origin allowlist check on `/ws/voice` (CSWSH) before
  real audio/transcripts flow — the v0.1 stub carries no secrets, but Step 2
  will.

## Step 3 — Hardening & scale (toward ~2,000 users / 20–50 concurrent)

- **Vector store**: migrate `HybridIndex` internals to ChromaDB or Qdrant
  (interface preserved); enables multi-worker uvicorn.
- **docker-compose.yml** + `.env` for turnkey hosting.
- **Auth/SSO**: v0.1 assumes LAN-only; add intranet auth before wider rollout.
- **Ingestion**: inotify instead of 15 s polling; OCR for scanned PDFs;
  per-user local document mode (user docs stay on the host server unless a
  cloud API is explicitly enabled).
- **Eval**: LLM-as-judge faithfulness, refusal-precision entries, CI hook.

## Standing constraints

- Stay self-contained: no coupling with unrelated projects; this repo must
  work standalone.
- Public baseline documents only by default; user documents remain local.
- No client-side installs — browser handles mic, speaker, UI only.
- Zero heavy GPU load on the web server: portrait/ring are client-side.