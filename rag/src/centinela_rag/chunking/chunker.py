"""Empaquetado de unidades en chunks por sección, encabezado de contexto, ids y hash.

Ver la estrategia completa en el docstring del paquete (`chunking/__init__.py`).
"""

from __future__ import annotations

import hashlib
import uuid
from collections import Counter
from dataclasses import dataclass, field

from ..models import SOURCE_LABELS, Block, Chunk, Document
from .filters import (
    is_reference_line,
    letter_ratio,
    looks_like_reference_entry,
    looks_like_references,
    looks_like_toc,
    paragraph_hash,
    skip_kind,
)
from .lang import detect_lang
from .splitting import approx_tokens, split_long, tail_for_overlap
from .units import Unit, to_units

# Espacio de nombres fijo -> ids de punto deterministas (re-indexar = sobrescribir)
CHUNK_NAMESPACE = uuid.UUID("7c0f8a52-5a8e-4f43-9a51-3f6d1c2b9e10")


@dataclass
class ChunkParams:
    target_tokens: int = 400
    overlap_tokens: int = 60
    min_tokens: int = 80


@dataclass
class _Buffer:
    # (tipo, texto): "overlap" = cola del chunk anterior, "heading", "body"
    parts: list[tuple[str, str]] = field(default_factory=list)
    tokens: int = 0
    section: str = ""
    page_start: int | None = None
    page_end: int | None = None

    @property
    def has_body(self) -> bool:
        return any(kind == "body" for kind, _ in self.parts)

    def add(self, kind: str, text: str, page_start: int | None, page_end: int | None) -> None:
        self.parts.append((kind, text))
        self.tokens += approx_tokens(text)
        if self.page_start is None:
            self.page_start = page_start
        if page_end is not None:
            self.page_end = page_end

    def drop_overlap(self) -> None:
        """Al empezar una sección nueva, la cola de la sección anterior ya no aplica."""
        self.parts = [(k, t) for k, t in self.parts if k != "overlap"]
        self.tokens = sum(approx_tokens(t) for _, t in self.parts)
        if not self.parts:
            self.page_start = self.page_end = None

    @property
    def text(self) -> str:
        return "\n\n".join(t for _, t in self.parts)


def chunk_document(
    doc: Document,
    params: ChunkParams,
    boilerplate: frozenset[str] = frozenset(),
    stats: Counter | None = None,
) -> list[Chunk]:
    """`stats`, si se pasa, acumula qué se descartó y por qué (lo reporta `chunk`)."""
    stats = stats if stats is not None else Counter()
    # Agrupa bloques consecutivos del mismo archivo: un chunk nunca cruza archivos
    groups: list[list[Block]] = []
    for b in doc.blocks:
        if groups and groups[-1][-1].file_url == b.file_url:
            groups[-1].append(b)
        else:
            groups.append([b])

    raw: list[dict] = []
    seen: set[str] = set()
    for group in groups:
        raw.extend(_chunk_group(group, params, boilerplate, seen, stats))

    chunks: list[Chunk] = []
    meta = _meta_line(doc)
    for r in raw:
        text = r["text"].strip()
        if approx_tokens(text) < 12:
            stats["chunks_too_short"] += 1
            continue
        if letter_ratio(text) < 0.35:
            stats["chunks_mostly_numbers"] += 1
            continue
        if looks_like_references(text):
            stats["chunks_reference_lists"] += 1
            continue
        idx = len(chunks)
        section = r["section"] if r["section"] != doc.title else ""
        header = "\n".join(x for x in (doc.title, meta, f"Sección: {section}" if section else "") if x)
        chunks.append(
            Chunk(
                chunk_id=str(uuid.uuid5(CHUNK_NAMESPACE, f"{doc.doc_id}#{idx}")),
                doc_id=doc.doc_id,
                chunk_index=idx,
                text=text,
                embed_text=f"{header}\n\n{text}",
                section=section,
                tokens=approx_tokens(text),
                page_start=r["page_start"],
                page_end=r["page_end"],
                file_url=r["file_url"],
                file_name=r["file_name"],
                lang=detect_lang(text),
            )
        )
    return chunks


def _meta_line(doc: Document) -> str:
    parts = [SOURCE_LABELS.get(doc.source_type, doc.source_type)]
    if doc.categories:
        parts.append(", ".join(doc.categories))
    if doc.year:
        parts.append(str(doc.year))
    return " · ".join(parts)


def _chunk_group(
    blocks: list[Block],
    p: ChunkParams,
    boilerplate: frozenset[str],
    seen: set[str],
    stats: Counter,
) -> list[dict]:
    file_url, file_name = blocks[0].file_url, blocks[0].file_name
    out: list[dict] = []
    stack: list[tuple[int, str]] = []
    skip_level: int | None = None
    buf = _Buffer()

    def path() -> str:
        return " > ".join(t[:120] for _, t in stack)

    def flush(overlap: bool) -> None:
        nonlocal buf
        if buf.has_body:
            out.append(
                {
                    "text": buf.text,
                    "section": buf.section,
                    "page_start": buf.page_start,
                    "page_end": buf.page_end,
                    "file_url": file_url,
                    "file_name": file_name,
                }
            )
        tail = tail_for_overlap(buf.text, p.overlap_tokens) if (overlap and buf.has_body) else ""
        new = _Buffer(section=path())
        if tail:
            new.add("overlap", tail, buf.page_end, buf.page_end)
        buf = new

    skip: str | None = None  # "refs" | "toc": se está saltando esa sección
    # Párrafos con forma de cita en espera: 3+ seguidos son una lista de referencias sin
    # encabezado y se descartan; 1 o 2 sueltos se conservan ("FAO (2010) estima que...").
    pending_refs: list[Unit] = []

    def add_text(u: Unit) -> None:
        h = paragraph_hash(u.text)
        if len(u.text) >= 40 and h in boilerplate:
            stats["boilerplate_paragraphs"] += 1
            return
        if len(u.text) >= 40 and h in seen:
            stats["duplicate_paragraphs"] += 1
            return
        seen.add(h)
        pieces = split_long(u.text, p.target_tokens) if approx_tokens(u.text) > p.target_tokens else [u.text]
        for piece in pieces:
            if buf.has_body and buf.tokens + approx_tokens(piece) > p.target_tokens:
                flush(overlap=True)
            if not buf.section:
                buf.section = path()
            buf.add("body", piece, u.page_start, u.page_end)

    def settle_refs() -> None:
        if len(pending_refs) < 3:
            for r in pending_refs:
                add_text(r)
        else:
            stats["reference_paragraphs"] += len(pending_refs)
            stats["tokens_removed"] += sum(approx_tokens(r.text) for r in pending_refs)
        pending_refs.clear()

    for u in to_units(blocks):
        if u.kind == "heading" or (
            # "Bibliografía" en negrita suelta, sin '#', funciona como encabezado de sección
            u.kind == "text" and len(u.text) < 60 and skip_kind(u.text)
        ):
            settle_refs()
            level = u.level or 7
            title = u.text
            # Un índice termina en cualquier encabezado; una bibliografía, en uno de su
            # mismo nivel o superior (puede tener subtítulos: "Libros", "Artículos").
            if skip == "toc" or (skip == "refs" and level <= skip_level):
                skip = skip_level = None
            if kind := skip_kind(title):
                skip, skip_level = kind, level
                stats[f"skipped_sections_{kind}"] += 1
                continue
            if skip is not None:
                continue
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
            if buf.has_body and buf.tokens >= p.min_tokens:
                flush(overlap=False)
            if not buf.has_body:
                # Solo hay encabezados (y quizá cola de overlap): la sección pasa a ser la
                # más profunda y la cola de la sección anterior se descarta.
                buf.drop_overlap()
                buf.section = path()
            buf.add("heading", title, u.page_start, u.page_end)
            continue

        if skip is not None:
            # Los niveles de encabezado que infiere el PDF no son confiables: si aparece
            # prosa que no es índice ni referencia, la sección saltada ya terminó.
            still = looks_like_toc(u.text) if skip == "toc" else looks_like_reference_entry(u.text)
            if still or approx_tokens(u.text) < 25:
                stats["tokens_removed"] += approx_tokens(u.text)
                continue
            skip = skip_level = None

        if looks_like_references(u.text):
            stats["reference_paragraphs"] += 1
            stats["tokens_removed"] += approx_tokens(u.text)
            continue
        if is_reference_line(u.text) and approx_tokens(u.text) <= 120:
            pending_refs.append(u)
            continue
        settle_refs()
        add_text(u)

    settle_refs()
    flush(overlap=False)

    # Fusiona un último chunk diminuto con el anterior
    if len(out) >= 2 and approx_tokens(out[-1]["text"]) < p.min_tokens:
        last = out.pop()
        out[-1]["text"] += "\n\n" + last["text"]
        out[-1]["page_end"] = last["page_end"] or out[-1]["page_end"]
    return out


def doc_hash(chunks: list[Chunk], embed_model: str) -> str:
    """Huella de todo lo que determina los vectores de un documento."""
    h = hashlib.sha256(embed_model.encode())
    for c in chunks:
        h.update(c.embed_text.encode())
        h.update(b"\x00")
    return h.hexdigest()[:32]
