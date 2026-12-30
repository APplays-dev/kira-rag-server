"""Central configuration for kira-rag-server.

Reads settings from a `.env` file at the project root (see `.env.example`).
Defaults point at a local llama-swap instance:

    LLM         http://127.0.0.1:11434/v1   (qwen4-35b-a3b)
    Embeddings  http://127.0.0.1:11434/v1   (embed-bge-m3)
    Reranker    http://127.0.0.1:11434/v1   (rerank-bge-m3)

Any OpenAI-compatible server works (llama-server, vLLM, SGLang, gateways).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")

_LOCAL_HOSTS = {"127.0.0.1", "localhost", "0.0.0.0", "::1"}


def _is_local_url(url: str) -> bool:
    """True for loopback / RFC1918 hosts — used for the privacy badge."""
    host = (urlparse(url).hostname or "").lower()
    return (
        host in _LOCAL_HOSTS
        or host.startswith("192.168.")
        or host.startswith("10.")
        or host.startswith("172.")
    )


def _env(name: str, default: str) -> str:
    value = os.getenv(name, default)
    value = (value or "").strip()
    return value if value else default


@dataclass(frozen=True)
class Settings:
    # --- server ---------------------------------------------------------
    host: str = _env("KIRA_HOST", "0.0.0.0")
    port: int = int(_env("KIRA_PORT", "8095"))

    # --- LLM (OpenAI-compatible chat completions) ------------------------
    llm_base_url: str = _env("KIRA_LLM_BASE_URL", "http://127.0.0.1:11434/v1")
    llm_api_key: str = _env("KIRA_LLM_API_KEY", "local")
    llm_model: str = _env("KIRA_LLM_MODEL", "qwen4-35b-a3b")
    llm_temperature: float = float(_env("KIRA_LLM_TEMPERATURE", "0.1"))

    # --- embeddings (embed-bge-m3, 1024-dim) ------------------------------
    embeddings_base_url: str = _env("KIRA_EMBEDDINGS_BASE_URL", "http://127.0.0.1:11434/v1")
    embeddings_api_key: str = _env("KIRA_EMBEDDINGS_API_KEY", "local")
    embeddings_model: str = _env("KIRA_EMBEDDINGS_MODEL", "embed-bge-m3")
    embeddings_dim: int = int(_env("KIRA_EMBEDDINGS_DIM", "1024"))

    # --- reranker (rerank-bge-m3) ------------------------------------------
    reranker_base_url: str = _env("KIRA_RERANKER_BASE_URL", "http://127.0.0.1:11434/v1")
    reranker_api_key: str = _env("KIRA_RERANKER_API_KEY", "local")
    reranker_model: str = _env("KIRA_RERANKER_MODEL", "rerank-bge-m3")

    # --- retrieval tuning ---------------------------------------------------
    chunk_size: int = int(_env("KIRA_CHUNK_SIZE", "1200"))
    chunk_overlap: int = int(_env("KIRA_CHUNK_OVERLAP", "200"))
    bm25_candidates: int = int(_env("KIRA_BM25_CANDIDATES", "20"))
    dense_candidates: int = int(_env("KIRA_DENSE_CANDIDATES", "20"))
    rerank_pool: int = int(_env("KIRA_RERANK_POOL", "12"))
    top_k: int = int(_env("KIRA_TOP_K", "5"))

    # --- paths ---------------------------------------------------------------
    base_dir: Path = BASE_DIR
    frontend_dir: Path = BASE_DIR / "frontend"
    data_dir: Path = BASE_DIR / "data"
    docs_drop_dir: Path = BASE_DIR / "docs" / "drop"
    index_dir: Path = BASE_DIR / "data" / "index"
    forms_routing_path: Path = BASE_DIR / "data" / "forms_routing.json"

    @property
    def privacy_mode(self) -> str:
        """'local' when every model endpoint stays on the LAN/loopback."""
        urls = (self.llm_base_url, self.embeddings_base_url, self.reranker_base_url)
        return "local" if all(_is_local_url(u) for u in urls) else "cloud"


settings = Settings()