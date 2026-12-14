"""Modelo de datos compartido por las etapas extract -> chunk -> index."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

# Etiquetas legibles (se usan en el encabezado de contexto de cada chunk y en las citas)
SOURCE_LABELS = {
    "articulo": "Artículo",
    "publicacion": "Publicación",
    "presentacion": "Presentación",
    "base_de_datos": "Base de datos",
    "investigador": "Investigador",
    "paisaje": "Paisaje Centinela",
}
SOURCE_TYPES = tuple(SOURCE_LABELS)


@dataclass
class Block:
    """Un tramo de texto continuo de un documento (una página de PDF o un campo de texto)."""

    text: str  # Markdown limpio
    page: int | None = None  # página 1-based si viene de un PDF
    file_url: str | None = None
    file_name: str | None = None


@dataclass
class Document:
    """Unidad lógica de contenido: una entrada de Contentful con todo su texto (incl. sus PDFs)."""

    doc_id: str  # "<source_type>:<entry_id>"
    entry_id: str
    source_type: str
    title: str
    url: str  # página del sitio
    blocks: list[Block]
    year: int | None = None
    published_at: str | None = None
    authors: list[str] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    files: list[dict[str, Any]] = field(default_factory=list)  # PDFs/archivos asociados
    # True si algún PDF no se pudo descargar/extraer: el indexador conserva la versión previa.
    incomplete: bool = False
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Document:
        d = dict(d)
        d["blocks"] = [Block(**b) for b in d.get("blocks", [])]
        return cls(**d)


@dataclass
class Chunk:
    chunk_id: str  # UUIDv5 determinista (doc_id + índice) -> id del punto en Qdrant
    doc_id: str
    chunk_index: int
    text: str  # texto del chunk tal como se muestra/cita
    embed_text: str  # texto que se vectoriza (encabezado de contexto + text)
    section: str
    tokens: int
    page_start: int | None = None
    page_end: int | None = None
    file_url: str | None = None
    file_name: str | None = None
    lang: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
