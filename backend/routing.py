"""Structured forms-routing sidecar for kira-rag-server.

Loads `data/forms_routing.json` and exposes exact lookup + injection into
the RAG context. This is deliberately separate from unstructured PDF RAG:
form distributions, approval steps and contacts must come back verbatim.
"""
from __future__ import annotations

import json
import logging
import re
import unicodedata
from pathlib import Path

from .config import settings

log = logging.getLogger("kira.routing")


class FormsRouter:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or settings.forms_routing_path
        self.forms: list[dict] = []
        self.reload()

    def reload(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.forms = data.get("forms", [])
        except FileNotFoundError:
            log.warning("forms_routing.json not found at %s", self.path)
            self.forms = []
        except json.JSONDecodeError as exc:
            log.error("forms_routing.json is invalid JSON: %s", exc)
            self.forms = []

    @staticmethod
    def _norm(text: str) -> str:
        text = unicodedata.normalize("NFKD", text or "")
        return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()

    def lookup(self, query: str) -> list[dict]:
        """Exact-first lookup on form_id / name / keywords, then containment.

        'STD 215', 'STD-215' and 'std215' all normalize to the same key.
        """
        q = self._norm(query)
        if not q:
            return []
        exact: list[dict] = []
        partial: list[dict] = []
        q_tokens = set(q.split())
        for form in self.forms:
            needles = [form.get("form_id", ""), form.get("name", ""), *(form.get("keywords") or [])]
            norms = [self._norm(n) for n in needles if n and n.strip()]
            if q in norms:
                exact.append(form)
            elif any(n in q or q in n for n in norms):
                partial.append(form)
            elif q_tokens and q_tokens.issubset(set(" ".join(norms).split())):
                partial.append(form)
        return exact or partial

    @staticmethod
    def format_for_context(entries: list[dict]) -> str:
        """Render matched form entries as an authoritative context block."""
        if not entries:
            return ""
        blocks: list[str] = []
        for f in entries:
            lines = [f"FORM: {f.get('form_id', '?')} — {f.get('name', '')}"]
            if f.get("department"):
                lines.append(f"Department: {f['department']}")
            steps = f.get("routing") or f.get("approval_steps") or []
            if steps:
                lines.append("Routing / approval steps:")
                lines.extend(f"  {i + 1}. {s}" for i, s in enumerate(steps))
            for c in f.get("contacts", []) or []:
                name = c.get("name", "")
                role = c.get("role", "")
                email = c.get("email", "")
                contact = " ".join(x for x in (role, name) if x)
                lines.append(f"Contact: {contact} <{email}>" if email else f"Contact: {contact}")
            if f.get("notes"):
                lines.append(f"Notes: {f['notes']}")
            blocks.append("\n".join(lines))
        return "\n\n".join(blocks)


router = FormsRouter()


def lookup_forms(query: str) -> list[dict]:
    return router.lookup(query)


def form_context_for(query: str) -> str:
    return router.format_for_context(router.lookup(query))