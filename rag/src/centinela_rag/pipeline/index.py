"""Etapa 3 — index: chunks.jsonl -> embeddings (Ollama) -> Qdrant, de forma incremental.

Por documento, comparando su `doc_hash` con el que ya está en Qdrant:
    hash igual            -> se omite (sin llamar al modelo de embeddings)
    hash distinto / nuevo -> embeddings + upsert, luego se borran los puntos viejos del doc
    ya no existe          -> se borran sus puntos (--no-prune lo desactiva)
    incompleto (PDF caído)-> se conserva lo que ya estaba indexado
"""

from __future__ import annotations

import logging
from collections import Counter
from typing import Any

from qdrant_client import models
from tqdm import tqdm

from ..artifacts import read_chunks_by_doc, read_manifest
from ..config import Settings
from ..vectors.embeddings import Embedder
from ..vectors.store import VECTOR, Store

log = logging.getLogger(__name__)


def run_index(s: Settings, *, rebuild: bool = False, prune: bool = True) -> dict[str, Any]:
    manifest = read_manifest(s)
    by_doc = read_chunks_by_doc(s)

    embedder = Embedder(s)
    dim = embedder.check()
    store = Store(s)
    store.ensure_collection(dim, recreate=rebuild)
    existing = store.indexed_hashes()
    stats: Counter[str] = Counter()

    for doc_id, info in tqdm(manifest.items(), desc="index", unit="doc"):
        chunks = by_doc.get(doc_id, [])
        if info["incomplete"] and doc_id in existing:
            stats["kept_previous_incomplete"] += 1
            log.warning("%s incompleto (PDF no extraído): se conserva la versión indexada", doc_id)
            continue
        if not chunks:
            if doc_id in existing:
                store.delete_document(doc_id)
                stats["deleted_now_empty"] += 1
            continue
        if existing.get(doc_id) == {info["doc_hash"]}:
            stats["unchanged"] += 1
            continue

        vectors = embedder.embed([c["embed_text"] for c in chunks])
        points = [
            models.PointStruct(
                id=c["chunk_id"],
                vector={VECTOR: v},
                payload={k: val for k, val in c.items() if k not in ("chunk_id", "embed_text")}
                | {"embed_model": s.embed_model},
            )
            for c, v in zip(chunks, vectors, strict=True)
        ]
        store.replace_document(doc_id, info["doc_hash"], points)
        stats["updated" if doc_id in existing else "added"] += 1
        stats["chunks_embedded"] += len(points)
        stats["chars_embedded"] += sum(len(c["embed_text"]) for c in chunks)

    if prune:
        for doc_id in set(existing) - set(manifest):
            store.delete_document(doc_id)
            stats["pruned"] += 1

    result = dict(stats)
    if stats["chars_embedded"]:
        # Tokens reales que contó Ollama: sirve para calibrar chunking.splitting.CHARS_PER_TOKEN
        result["ollama_tokens"] = embedder.tokens_seen
        result["chars_per_token_observed"] = round(stats["chars_embedded"] / embedder.tokens_seen, 2)
    result["points_total"] = store.client.count(s.collection).count
    return result
