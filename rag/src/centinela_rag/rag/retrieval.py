"""Recuperación: pregunta -> embedding -> top-k en Qdrant, con tope de fragmentos por documento."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any

from ..config import Settings
from ..models import SOURCE_LABELS
from ..vectors.embeddings import Embedder
from ..vectors.store import Store


@dataclass
class Hit:
    n: int
    score: float
    payload: dict[str, Any]

    @property
    def pages(self) -> str:
        a, b = self.payload.get("page_start"), self.payload.get("page_end")
        if a is None:
            return ""
        return f"p. {a}" if a == b or b is None else f"pp. {a}-{b}"

    @property
    def label(self) -> str:
        p = self.payload
        parts = [SOURCE_LABELS.get(p["source_type"], p["source_type"])]
        if p.get("year"):
            parts.append(str(p["year"]))
        if self.pages:
            parts.append(self.pages)
        return " · ".join(parts)


def retrieve(
    question: str,
    s: Settings,
    *,
    k: int | None = None,
    source_types: list[str] | None = None,
    year_from: int | None = None,
    store: Store | None = None,
    embedder: Embedder | None = None,
) -> list[Hit]:
    k = k or s.top_k
    store = store or Store(s)
    embedder = embedder or Embedder(s)
    vector = embedder.embed([question])[0]
    # Se piden más candidatos y se limita cuántos aporta cada documento, para que un PDF
    # largo no acapare todo el contexto.
    candidates = store.search(vector, k * 4, source_types=source_types, year_from=year_from)
    per_doc: Counter[str] = Counter()
    hits: list[Hit] = []
    for pt in candidates:
        doc_id = pt.payload["doc_id"]
        if per_doc[doc_id] >= s.max_chunks_per_doc:
            continue
        per_doc[doc_id] += 1
        hits.append(Hit(len(hits) + 1, pt.score, pt.payload))
        if len(hits) == k:
            break
    return hits


def source_list(hits: list[Hit], s: Settings) -> str:
    """Lista de fuentes para mostrar al final: [n] título — etiqueta, con enlace a la página."""
    lines = []
    for h in hits:
        p = h.payload
        link = p.get("url")
        if p.get("file_url"):  # enlace directo a la página del PDF
            link = p["file_url"] + (f"#page={p['page_start']}" if p.get("page_start") else "")
        lines.append(f"[{h.n}] {p['title']} — {h.label}  ({h.score:.3f})\n    {link}")
    return "\n".join(lines)
