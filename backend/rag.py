"""Hybrid RAG pipeline for kira-rag-server (v0.1).

Flow:
  structure-aware parsing (PDF / MD / TXT)
    -> 1,200-char chunks with 200-char overlap
    -> BM25 keyword leg + dense leg (embed-bge-m3, OpenAI-compatible)
    -> Reciprocal Rank Fusion
    -> cross-encoder rerank (rerank-bge-m3, graceful skip if unavailable)
    -> strict-citation LLM answer (temperature 0.0-0.2, refusal contract)

v0.1 keeps the vector store in-process (numpy) with an on-disk snapshot in
`data/index/`. ChromaDB / Qdrant can be swapped in later by replacing only
`HybridIndex` — the retrieval interface stays the same.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import httpx
import numpy as np

try:
    from rank_bm25 import BM25Okapi
except ImportError:  # pragma: no cover
    BM25Okapi = None  # type: ignore[assignment]

from .config import settings

log = logging.getLogger("kira.rag")

REFUSAL = "I don't have enough information in the indexed documents to answer that."

SYSTEM_PROMPT = """You are Public Kira, an internal intranet assistant for company policies, procedures and forms.

Strict rules:
1. Answer ONLY from the provided CONTEXT. Never use outside knowledge or guess.
2. If the context does not contain enough information to answer, reply with exactly:
   "I don't have enough information in the indexed documents to answer that."
3. Cite every factual statement inline with the bracketed source number from the context, e.g. [1] or [2][3].
4. When the FORM ROUTING SIDECAR contains a matching form, reproduce its exact routing steps, approval chain and contacts.
5. Be concise, factual and professional."""


# ---------------------------------------------------------------------------
# Chunking & structure-aware parsing
# ---------------------------------------------------------------------------

def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def chunk_text(text: str, size: int | None = None, overlap: int | None = None) -> list[str]:
    """Sliding-window chunker: `size` chars per chunk, `overlap` chars shared."""
    size = size or settings.chunk_size
    overlap = overlap if overlap is not None else settings.chunk_overlap
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]
    step = max(1, size - overlap)
    chunks: list[str] = []
    start = 0
    while start < len(text):
        piece = text[start : start + size].strip()
        if piece:
            chunks.append(piece)
        start += step
    return chunks


def _md_sections(text: str) -> list[tuple[str, str]]:
    """Split markdown into (heading, body) pairs — heading-aware sections."""
    sections: list[tuple[str, str]] = []
    heading = "Introduction"
    buf: list[str] = []
    for line in text.splitlines():
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            sections.append((heading, "\n".join(buf)))
            heading = m.group(2).strip()
            buf = []
        else:
            buf.append(line)
    sections.append((heading, "\n".join(buf)))
    return [(h, b) for h, b in sections if b.strip()]


@dataclass
class Chunk:
    id: str
    document: str
    section: str
    page: int | None
    text: str


def parse_document(path: Path) -> list[Chunk]:
    """Structure-aware parse: PDF pages, Markdown headings, plain text."""
    suffix = path.suffix.lower()
    sections: list[tuple[str, int | None, str]] = []  # (section, page, body)

    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        for i, page in enumerate(reader.pages, start=1):
            sections.append((f"Page {i}", i, page.extract_text() or ""))
    else:
        text = path.read_text(encoding="utf-8", errors="replace")
        if suffix == ".md":
            sections = [(h, None, b) for h, b in _md_sections(text)]
        else:
            sections = [(path.stem, None, text)]

    doc_key = hashlib.sha1(str(path.resolve()).encode("utf-8")).hexdigest()[:12]
    chunks: list[Chunk] = []
    for section, page, body in sections:
        for j, piece in enumerate(chunk_text(body)):
            chunks.append(
                Chunk(
                    id=f"{doc_key}:{j}",
                    document=path.name,
                    section=section,
                    page=page,
                    text=piece,
                )
            )
    return chunks


# ---------------------------------------------------------------------------
# Hybrid index (BM25 + dense + RRF + rerank), persisted to data/index/
# ---------------------------------------------------------------------------

class HybridIndex:
    def __init__(self) -> None:
        self.chunks: list[Chunk] = []
        self.embeddings: np.ndarray | None = None  # (n, dim), row-aligned with chunks
        self._bm25 = None
        self._token_sets: list[set[str]] = []
        # Serializes index mutations: interleaved add/remove could otherwise
        # leave embeddings rows misaligned with chunks (silent wrong results).
        self._lock = asyncio.Lock()

    # -- persistence -------------------------------------------------------
    def save(self) -> None:
        settings.index_dir.mkdir(parents=True, exist_ok=True)
        (settings.index_dir / "chunks.json").write_text(
            json.dumps([asdict(c) for c in self.chunks], ensure_ascii=False), encoding="utf-8"
        )
        if self.embeddings is not None:
            np.save(settings.index_dir / "embeddings.npy", self.embeddings)

    def load(self) -> None:
        chunks_path = settings.index_dir / "chunks.json"
        emb_path = settings.index_dir / "embeddings.npy"
        if not chunks_path.exists():
            return
        try:
            self.chunks = [Chunk(**d) for d in json.loads(chunks_path.read_text(encoding="utf-8"))]
            if emb_path.exists():
                arr = np.load(emb_path)
                if arr.ndim == 2 and len(arr) == len(self.chunks):
                    self.embeddings = arr.astype("float32")
            self._rebuild_bm25()
            log.info("Loaded index: %d chunks", len(self.chunks))
        except Exception:
            log.exception("Failed to load index snapshot; starting empty")
            self.chunks = []
            self.embeddings = None

    # -- mutation ------------------------------------------------------------
    def _rebuild_bm25(self) -> None:
        self._token_sets = [set(tokenize(c.text)) for c in self.chunks]
        if BM25Okapi is None or not self.chunks:
            self._bm25 = None
            return
        self._bm25 = BM25Okapi([list(ts) for ts in self._token_sets])

    def _remove_document(self, name: str) -> bool:
        """Unlocked core — callers must hold self._lock."""
        keep = [i for i, c in enumerate(self.chunks) if c.document != name]
        if len(keep) == len(self.chunks):
            return False
        self.chunks = [self.chunks[i] for i in keep]
        if self.embeddings is not None:
            self.embeddings = self.embeddings[keep] if keep else None
        self._rebuild_bm25()
        self.save()
        return True

    async def remove_document(self, name: str) -> bool:
        async with self._lock:
            return self._remove_document(name)

    async def add_chunks(self, chunks: list[Chunk]) -> None:
        """Index chunks, replacing any previous version of the same document.

        Serialized by self._lock so overlapping uploads / drop-folder events
        can't interleave chunks and embeddings out of alignment.
        """
        if not chunks:
            return
        async with self._lock:
            self._remove_document(chunks[0].document)
            self.chunks.extend(chunks)
            new_vecs = await self._embed([c.text for c in chunks])
            if new_vecs is None:
                # Embeddings endpoint down: keep BM25 usable, pad with zeros and
                # mask the dense leg until a re-index succeeds.
                new_vecs = np.zeros((len(chunks), settings.embeddings_dim), dtype="float32")
                log.warning("Indexed %s with BM25 only (embeddings unavailable)", chunks[0].document)
            self.embeddings = new_vecs if self.embeddings is None else np.vstack([self.embeddings, new_vecs])
            self._rebuild_bm25()
            self.save()

    # -- model endpoints -------------------------------------------------------
    async def _embed(self, texts: list[str]) -> np.ndarray | None:
        if not texts:
            return None
        url = settings.embeddings_base_url.rstrip("/") + "/embeddings"
        payload = {"model": settings.embeddings_model, "input": texts}
        headers = {"Authorization": f"Bearer {settings.embeddings_api_key}"}
        try:
            async with httpx.AsyncClient(timeout=120) as client:
                r = await client.post(url, json=payload, headers=headers)
                r.raise_for_status()
                data = sorted(r.json()["data"], key=lambda d: d.get("index", 0))
                return np.asarray([d["embedding"] for d in data], dtype="float32")
        except Exception as exc:
            log.warning("Embeddings endpoint unavailable (%s): %s", url, exc)
            return None

    async def _rerank(self, query: str, texts: list[str], top_n: int) -> list[int] | None:
        """Cross-encoder rerank. Returns reordered indices, or None to skip."""
        base = settings.reranker_base_url.rstrip("/")
        payload = {
            "model": settings.reranker_model,
            "query": query,
            "documents": texts,
            "top_n": top_n,
        }
        headers = {
            "Authorization": f"Bearer {settings.reranker_api_key}",
            "Content-Type": "application/json",
        }
        for path in ("/rerank", "/rerankings"):
            url = base + path
            try:
                async with httpx.AsyncClient(timeout=60) as client:
                    r = await client.post(url, json=payload, headers=headers)
                if r.status_code >= 400:
                    continue
                body = r.json()
                results = body.get("results") if isinstance(body, dict) else body
                if not results:
                    continue
                pairs = []
                for item in results:
                    idx = item.get("index")
                    score = item.get("relevance_score", item.get("score", 0.0))
                    if idx is not None:
                        pairs.append((int(idx), float(score)))
                pairs.sort(key=lambda p: p[1], reverse=True)
                return [i for i, _ in pairs]
            except Exception as exc:
                log.warning("Reranker endpoint %s unavailable: %s", url, exc)
        log.info("Reranker unavailable; falling back to RRF ordering")
        return None

    # -- retrieval -----------------------------------------------------------------
    async def retrieve(self, query: str, top_k: int | None = None) -> list[dict]:
        top_k = top_k or settings.top_k
        if not self.chunks:
            return []
        texts = [c.text for c in self.chunks]

        # Leg 1: BM25 keyword search.
        # NOTE: rank_bm25's raw IDF is 0 for terms appearing in half of a tiny
        # corpus, so candidates are gated on real query-token overlap instead
        # of a score threshold (unrelated queries still yield no candidates,
        # preserving the refusal contract).
        bm25_rank: list[int] = []
        if self._bm25 is not None:
            q_tokens = set(tokenize(query))
            if q_tokens:
                scores = np.asarray(self._bm25.get_scores(tokenize(query)), dtype="float64")
                order = np.argsort(scores)[::-1][: settings.bm25_candidates * 3]
                bm25_rank = [int(i) for i in order if q_tokens & self._token_sets[i]]
                bm25_rank = bm25_rank[: settings.bm25_candidates]

        # Leg 2: dense embeddings (skipped cleanly when endpoint is down)
        dense_rank: list[int] = []
        qvec = await self._embed([query])
        if qvec is not None and self.embeddings is not None and len(self.embeddings) == len(self.chunks):
            norms = np.linalg.norm(self.embeddings, axis=1)
            valid = norms > 0
            if valid.any():
                qn = float(np.linalg.norm(qvec[0])) + 1e-9
                sims = np.where(valid, (self.embeddings @ qvec[0]) / (norms * qn + 1e-9), -1.0)
                dense_rank = [int(i) for i in np.argsort(sims)[::-1][: settings.dense_candidates]]

        if not bm25_rank and not dense_rank:
            return []

        # Reciprocal Rank Fusion
        fused: dict[int, float] = {}
        for rank, idx in enumerate(bm25_rank):
            fused[idx] = fused.get(idx, 0.0) + 1.0 / (60 + rank + 1)
        for rank, idx in enumerate(dense_rank):
            fused[idx] = fused.get(idx, 0.0) + 1.0 / (60 + rank + 1)
        pool = sorted(fused, key=lambda i: fused[i], reverse=True)[: settings.rerank_pool]

        # Leg 3: cross-encoder rerank (graceful skip)
        ordered = await self._rerank(query, [texts[i] for i in pool], top_k)
        final = [pool[i] for i in ordered] if ordered is not None else pool[:top_k]

        results = []
        for rank, idx in enumerate(final):
            c = self.chunks[idx]
            results.append(
                {
                    "rank": rank + 1,
                    "document": c.document,
                    "section": c.section,
                    "page": c.page,
                    "text": c.text,
                    "score": round(fused[idx], 5),
                }
            )
        return results


index = HybridIndex()


# ---------------------------------------------------------------------------
# Answer generation with the strict citation & refusal contract
# ---------------------------------------------------------------------------

def build_context(contexts: list[dict], form_context: str = "") -> str:
    blocks = []
    for i, c in enumerate(contexts, start=1):
        loc = f"Document: {c['document']} | Section: {c['section']}"
        if c.get("page") is not None:
            loc += f" | Page: {c['page']}"
        blocks.append(f"[{i}] {loc}\n{c['text']}")
    ctx = "\n\n".join(blocks)
    if form_context:
        ctx += "\n\nFORM ROUTING SIDECAR (authoritative structured data):\n" + form_context
    return ctx


async def generate_answer(query: str, contexts: list[dict], form_context: str = "") -> str:
    """Call the OpenAI-compatible LLM. Raises on endpoint failure."""
    if not contexts and not form_context:
        return REFUSAL
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": f"CONTEXT:\n{build_context(contexts, form_context)}\n\nQUESTION: {query}",
        },
    ]
    payload = {
        "model": settings.llm_model,
        "messages": messages,
        "temperature": min(max(settings.llm_temperature, 0.0), 0.2),
        "stream": False,
    }
    url = settings.llm_base_url.rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {settings.llm_api_key}"}
    async with httpx.AsyncClient(timeout=300) as client:
        r = await client.post(url, json=payload, headers=headers)
        r.raise_for_status()
        body = r.json()
    return (body["choices"][0]["message"]["content"] or "").strip()


async def index_path(path: Path) -> int:
    """Parse + index one document; returns the number of chunks stored."""
    chunks = parse_document(path)
    if not chunks:
        raise ValueError(f"no text extracted from {path.name}")
    await index.add_chunks(chunks)
    return len(chunks)