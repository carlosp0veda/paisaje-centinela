"""Colección de Qdrant: creación, reemplazo por documento, búsqueda y conteos.

- Colección con un vector nombrado `dense` (coseno). Usar un nombre deja la puerta
  abierta a sumar un vector disperso (BM25/SPLADE) para búsqueda híbrida más adelante.
- Ids de punto = UUIDv5(doc_id#índice) -> re-indexar sobrescribe en lugar de duplicar.
- Cada punto guarda `doc_hash`; la lógica incremental vive en `pipeline/index.py`.
- Servidor (`QDRANT_URL`, + `QDRANT_API_KEY` para Qdrant Cloud) o modo embebido (`QDRANT_PATH`).
"""

from __future__ import annotations

import logging
from collections import defaultdict
from typing import Any

from qdrant_client import QdrantClient, models

from ..config import Settings
from ..models import SOURCE_LABELS

log = logging.getLogger(__name__)

VECTOR = "dense"
KEYWORD_FIELDS = ("doc_id", "entry_id", "source_type", "categories", "lang", "authors")
INTEGER_FIELDS = ("year",)


def _eq(key: str, value: Any) -> models.FieldCondition:
    return models.FieldCondition(key=key, match=models.MatchValue(value=value))


class Store:
    def __init__(self, s: Settings):
        self.s = s
        self.name = s.collection
        if s.qdrant_path:
            self.client = QdrantClient(path=s.qdrant_path)
        else:
            self.client = QdrantClient(url=s.qdrant_url, api_key=s.qdrant_api_key, timeout=120)

    def ensure_collection(self, dim: int, *, recreate: bool = False) -> None:
        exists = self.client.collection_exists(self.name)
        if exists and recreate:
            self.client.delete_collection(self.name)
            exists = False
        if exists:
            vectors = self.client.get_collection(self.name).config.params.vectors
            current = vectors.get(VECTOR) if isinstance(vectors, dict) else None
            if current is None or current.size != dim:
                raise SystemExit(
                    f"La colección '{self.name}' tiene otra configuración de vectores "
                    f"({current}); cambia QDRANT_COLLECTION o usa --rebuild."
                )
            return
        self.client.create_collection(
            self.name,
            vectors_config={VECTOR: models.VectorParams(size=dim, distance=models.Distance.COSINE)},
        )
        if self.s.qdrant_path:
            return  # el modo embebido no usa índices de payload
        for f in KEYWORD_FIELDS:
            self.client.create_payload_index(self.name, f, models.PayloadSchemaType.KEYWORD)
        for f in INTEGER_FIELDS:
            self.client.create_payload_index(self.name, f, models.PayloadSchemaType.INTEGER)

    def indexed_hashes(self) -> dict[str, set[str]]:
        """doc_id -> {doc_hash} de lo que hay hoy en la colección."""
        found: dict[str, set[str]] = defaultdict(set)
        offset = None
        while True:
            points, offset = self.client.scroll(
                self.name,
                limit=1000,
                offset=offset,
                with_payload=["doc_id", "doc_hash"],
                with_vectors=False,
            )
            for p in points:
                found[p.payload["doc_id"]].add(p.payload.get("doc_hash", ""))
            if offset is None:
                return found

    def replace_document(self, doc_id: str, doc_hash: str, points: list[models.PointStruct]) -> None:
        # Primero upsert (los ids coinciden, se sobrescriben) y luego se borran los sobrantes
        # de la versión anterior: el documento nunca desaparece de la búsqueda.
        for i in range(0, len(points), 256):
            self.client.upsert(self.name, points=points[i : i + 256], wait=True)
        self.client.delete(
            self.name,
            points_selector=models.FilterSelector(
                filter=models.Filter(must=[_eq("doc_id", doc_id)], must_not=[_eq("doc_hash", doc_hash)])
            ),
            wait=True,
        )

    def delete_document(self, doc_id: str) -> None:
        self.client.delete(
            self.name,
            points_selector=models.FilterSelector(filter=models.Filter(must=[_eq("doc_id", doc_id)])),
            wait=True,
        )

    def search(
        self,
        vector: list[float],
        limit: int,
        *,
        source_types: list[str] | None = None,
        year_from: int | None = None,
        lang: str | None = None,
    ) -> list[models.ScoredPoint]:
        must: list[models.Condition] = []
        if source_types:
            must.append(models.FieldCondition(key="source_type", match=models.MatchAny(any=source_types)))
        if year_from:
            must.append(models.FieldCondition(key="year", range=models.Range(gte=year_from)))
        if lang:
            must.append(_eq("lang", lang))
        return self.client.query_points(
            self.name,
            query=vector,
            using=VECTOR,
            limit=limit,
            query_filter=models.Filter(must=must) if must else None,
            with_payload=True,
        ).points

    def exists(self) -> bool:
        return self.client.collection_exists(self.name)

    def summary(self) -> dict[str, Any]:
        info = self.client.get_collection(self.name)
        return {
            "collection": self.name,
            "points": self.client.count(self.name).count,
            "status": str(info.status),
            "by_type": self.counts_by_type(),
            "embed_model": self.s.embed_model,
        }

    def counts_by_type(self) -> dict[str, int]:
        return {
            t: self.client.count(self.name, count_filter=models.Filter(must=[_eq("source_type", t)])).count
            for t in SOURCE_LABELS
        }
