"""Etapa 2 — chunk: documents.jsonl -> chunks.jsonl + manifest.json."""

from __future__ import annotations

from collections import Counter
from statistics import mean, median
from typing import Any

from tqdm import tqdm

from ..artifacts import read_documents, write_chunks
from ..chunking import ChunkParams, chunk_document, doc_hash, find_boilerplate
from ..config import Settings

# Campos del documento que se copian en cada punto de Qdrant (filtros y citas)
DOC_FIELDS = ("entry_id", "source_type", "title", "url", "year", "published_at", "authors", "categories")


def run_chunk(s: Settings) -> dict[str, Any]:
    docs = read_documents(s)
    params = ChunkParams(s.chunk_target_tokens, s.chunk_overlap_tokens, s.chunk_min_tokens)
    boilerplate = find_boilerplate(docs, s.boilerplate_min_docs)
    records: list[dict[str, Any]] = []
    manifest: dict[str, dict[str, Any]] = {}
    sizes: list[int] = []
    per_type: Counter[str] = Counter()
    removed: Counter[str] = Counter()

    for doc in tqdm(docs, desc="chunk", unit="doc"):
        chunks = chunk_document(doc, params, boilerplate, removed)
        h = doc_hash(chunks, s.embed_model)
        manifest[doc.doc_id] = {
            "doc_hash": h,
            "chunks": len(chunks),
            "incomplete": doc.incomplete,
            "source_type": doc.source_type,
            "title": doc.title,
        }
        meta = {k: getattr(doc, k) for k in DOC_FIELDS}
        for c in chunks:
            records.append({**c.to_dict(), **meta, "doc_hash": h, "chunk_count": len(chunks)})
            sizes.append(c.tokens)
        per_type[doc.source_type] += len(chunks)

    write_chunks(records, manifest, s)
    return {
        "documents": len(docs),
        "documents_without_chunks": [d for d, m in manifest.items() if not m["chunks"]],
        "chunks": len(sizes),
        "chunks_by_type": dict(per_type),
        "tokens_mean": round(mean(sizes)) if sizes else 0,
        "tokens_median": round(median(sizes)) if sizes else 0,
        "tokens_max": max(sizes, default=0),
        "boilerplate_paragraphs": len(boilerplate),
        "tokens_extracted": sum(len(b.text) for d in docs for b in d.blocks) // 4,
        "removed": dict(sorted(removed.items())),
    }
