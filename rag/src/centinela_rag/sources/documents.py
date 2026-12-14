"""Entradas de Contentful (+ sus PDFs) -> `Document`s.

Cada entrada de Contentful se normaliza a un `Document` con una lista de `Block`s:
  - artículos, investigadores, "qué es un paisaje centinela": texto enriquecido -> Markdown
  - publicaciones: ficha (autores/categoría/año) + resumen + todas las páginas de sus PDFs
  - presentaciones: título + páginas del PDF
  - bases de datos: ficha (nombre, descripción, archivos) + páginas de sus PDFs
    (las hojas de cálculo se citan por nombre de archivo, su contenido no se vectoriza)
"""

from __future__ import annotations

import logging
from collections import Counter
from typing import Any

import httpx
from tqdm import tqdm

from ..config import Settings
from ..models import Block, Document
from . import richtext
from .clean import clean_markdown
from .contentful import QUERIES, Contentful
from .pdf import absolute_url, get_pdf_pages

log = logging.getLogger(__name__)

PDF_TYPES = {"application/pdf"}


def _year(value: str | None) -> int | None:
    try:
        return int(value[:4]) if value else None
    except ValueError:
        return None


def _authors(items: list[dict[str, Any]] | None) -> list[str]:
    return [a["nombre"].strip() for a in items or [] if a and a.get("nombre")]


def _clean_list(values: list[str] | None) -> list[str]:
    # Las categorías vienen con espacios y variantes ("Ganaderia", "Ganadería ")
    return sorted({v.strip() for v in values or [] if v and v.strip()})


def _url(s: Settings, path: str) -> str:
    return f"{s.site_url}{path}"


class Extractor:
    def __init__(self, s: Settings, *, ocr: bool = False):
        self.s = s
        self.ocr = ocr
        self.cf = Contentful(s)
        self.http = httpx.Client(timeout=120)
        self.report: dict[str, Any] = {"counts": Counter(), "pdf_errors": [], "low_text": []}

    # -- PDFs -----------------------------------------------------------------------------
    def _pdf_blocks(self, doc: Document, assets: list[dict[str, Any]]) -> list[Block]:
        blocks: list[Block] = []
        for asset in assets:
            if not asset or not asset.get("url"):
                continue
            doc.files.append(
                {
                    "name": asset.get("fileName"),
                    "url": absolute_url(asset["url"]),
                    "content_type": asset.get("contentType"),
                    "size": asset.get("size"),
                }
            )
            if asset.get("contentType") not in PDF_TYPES:
                continue
            try:
                data = get_pdf_pages(asset, self.s, self.http, ocr=self.ocr)
            except Exception as e:  # descarga o PDF corrupto: no frenar el lote
                log.warning("PDF %s (%s): %s", asset.get("fileName"), doc.doc_id, e)
                self.report["pdf_errors"].append(
                    {"doc_id": doc.doc_id, "file": asset.get("fileName"), "error": str(e)}
                )
                doc.incomplete = True
                doc.warnings.append(f"PDF no extraído: {asset.get('fileName')}")
                continue
            self.report["counts"]["pdf_files"] += 1
            self.report["counts"]["pdf_pages"] += len(data["pages"])
            if data["low_text_pages"]:
                self.report["low_text"].append(
                    {
                        "doc_id": doc.doc_id,
                        "file": asset.get("fileName"),
                        "pages": data["low_text_pages"],
                        "total_pages": len(data["pages"]),
                    }
                )
            for p in data["pages"]:
                if p["text"]:
                    blocks.append(
                        Block(
                            text=p["text"],
                            page=p["page"],
                            file_url=absolute_url(asset["url"]),
                            file_name=asset.get("fileName"),
                        )
                    )
        return blocks

    # -- Builders por tipo -------------------------------------------------------------------
    def articulo(self, it: dict[str, Any]) -> Document:
        autor = (it.get("publicador") or {}).get("nombre")
        doc = Document(
            doc_id=f"articulo:{it['sys']['id']}",
            entry_id=it["sys"]["id"],
            source_type="articulo",
            title=it["titulo"].strip(),
            url=_url(self.s, f"/articulos/{it['slug']}"),
            blocks=[],
            year=_year(it["sys"].get("firstPublishedAt")),
            published_at=it["sys"].get("firstPublishedAt"),
            authors=[autor.strip()] if autor else [],
        )
        ficha = f"Autor: {autor}" if autor else ""
        body = clean_markdown(richtext.to_markdown((it.get("contenido") or {}).get("json")))
        doc.blocks = [Block(text=t) for t in (ficha, body) if t]
        return doc

    def publicacion(self, it: dict[str, Any]) -> Document:
        doc = Document(
            doc_id=f"publicacion:{it['sys']['id']}",
            entry_id=it["sys"]["id"],
            source_type="publicacion",
            title=it["titulo"].strip(),
            url=_url(self.s, f"/recursos/publicaciones/{it['slug']}"),
            blocks=[],
            year=_year(it.get("aoDePublicacin")) or _year(it["sys"].get("firstPublishedAt")),
            published_at=it["sys"].get("firstPublishedAt"),
            authors=_authors((it.get("autoresCollection") or {}).get("items")),
            categories=_clean_list(it.get("categoria")),
        )
        ficha = "\n".join(
            line
            for line in (
                f"Autores: {', '.join(doc.authors)}" if doc.authors else "",
                f"Categoría: {', '.join(doc.categories)}" if doc.categories else "",
                f"Año: {doc.year}" if doc.year else "",
            )
            if line
        )
        resumen = clean_markdown(richtext.to_markdown((it.get("resumen") or {}).get("json")))
        doc.blocks = [Block(text=t) for t in (ficha, resumen) if t]
        doc.blocks += self._pdf_blocks(doc, (it.get("pdfCollection") or {}).get("items", []))
        return doc

    def presentacion(self, it: dict[str, Any]) -> Document:
        doc = Document(
            doc_id=f"presentacion:{it['sys']['id']}",
            entry_id=it["sys"]["id"],
            source_type="presentacion",
            title=it["tituloDePresentacion"].strip(),
            url=_url(self.s, f"/recursos/presentaciones/{it['slug']}"),
            blocks=[],
            year=_year(it["sys"].get("firstPublishedAt")),
            published_at=it["sys"].get("firstPublishedAt"),
        )
        doc.blocks = self._pdf_blocks(doc, [it.get("presentacion")])
        return doc

    def base_de_datos(self, it: dict[str, Any]) -> Document:
        doc = Document(
            doc_id=f"base_de_datos:{it['sys']['id']}",
            entry_id=it["sys"]["id"],
            source_type="base_de_datos",
            title=it["nombre"].strip(),
            url=_url(self.s, "/recursos/bases-de-datos"),
            blocks=[],
            year=_year(it.get("aoDePublicacin")),
            published_at=it["sys"].get("firstPublishedAt"),
        )
        assets = (it.get("archivoCollection") or {}).get("items", [])
        pdf_blocks = self._pdf_blocks(doc, assets)
        archivos = ", ".join(f["name"] for f in doc.files if f.get("name"))
        ficha = "\n".join(
            line
            for line in (
                f"Base de datos: {doc.title}",
                f"Año: {doc.year}" if doc.year else "",
                f"Descripción: {it['descripcion'].strip()}" if it.get("descripcion") else "",
                f"Archivos: {archivos}" if archivos else "",
            )
            if line
        )
        doc.blocks = [Block(text=clean_markdown(ficha))] + pdf_blocks
        return doc

    def investigador(self, it: dict[str, Any]) -> Document:
        doc = Document(
            doc_id=f"investigador:{it['sys']['id']}",
            entry_id=it["sys"]["id"],
            source_type="investigador",
            title=it["nombre"].strip(),
            url=_url(self.s, f"/investigadores/{it['slug']}"),
            blocks=[],
        )
        # El correo se omite a propósito: no hace falta para responder preguntas.
        ficha = "\n".join(
            line
            for line in (
                f"Investigador: {doc.title}",
                f"Organización: {it['organizacion'].strip()}" if it.get("organizacion") else "",
                f"Rol: {it['rol'].strip()}" if it.get("rol") else "",
            )
            if line
        )
        bio = clean_markdown(richtext.to_markdown((it.get("descripcion") or {}).get("json")))
        doc.blocks = [Block(text=t) for t in (ficha, bio) if t]
        return doc

    def paisaje(self, it: dict[str, Any]) -> Document:
        doc = Document(
            doc_id=f"paisaje:{it['sys']['id']}",
            entry_id=it["sys"]["id"],
            source_type="paisaje",
            title=(it.get("tipoDeContenido") or "Paisaje Centinela").strip(),
            url=_url(self.s, "/acerca"),
            blocks=[],
        )
        body = clean_markdown(
            richtext.to_markdown((it.get("desarrolloDelContenido") or {}).get("json"))
        )
        doc.blocks = [Block(text=t) for t in (clean_markdown(it.get("excerp") or ""), body) if t]
        return doc

    # -- Orquestación ------------------------------------------------------------------------
    def run(self, only: list[str] | None = None) -> list[Document]:
        types = only or list(QUERIES)
        docs: list[Document] = []
        for t in types:
            items = list(self.cf.collection(t))
            builder = getattr(self, t)
            for it in tqdm(items, desc=f"extract {t}", unit="doc"):
                doc = builder(it)
                docs.append(doc)
                self.report["counts"][t] += 1
        return docs
