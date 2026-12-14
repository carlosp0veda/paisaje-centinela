"""Descarga y extracción de PDFs con caché en disco.

- Descarga: `.data/pdf/<asset_id>-<hash(url)>.pdf`. Contentful cambia la URL cuando se
  sube un archivo nuevo al mismo asset, así que el hash de la URL invalida la caché.
- Extracción: PyMuPDF4LLM (modo layout) produce Markdown por página con encabezados,
  orden de lectura en columnas y tablas, y descarta encabezados/pies de página repetidos.
  El resultado limpio se guarda en `.data/extracted/<misma clave>.json`.
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

import httpx

from ..config import Settings
from .clean import clean_markdown

log = logging.getLogger(__name__)

# Súbelo si cambias la limpieza o la extracción: fuerza re-extraer la caché.
EXTRACTOR_VERSION = 1
# Página con menos caracteres que esto: probablemente escaneada (sin capa de texto).
LOW_TEXT_CHARS = 80


def cache_key(asset_id: str, url: str) -> str:
    return f"{asset_id}-{hashlib.sha1(url.encode()).hexdigest()[:10]}"


def absolute_url(url: str) -> str:
    return f"https:{url}" if url.startswith("//") else url


def download(url: str, dest: Path, http: httpx.Client) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    with http.stream("GET", absolute_url(url), follow_redirects=True) as r:
        r.raise_for_status()
        with tmp.open("wb") as f:
            for chunk in r.iter_bytes(1 << 16):
                f.write(chunk)
    tmp.rename(dest)
    return dest


def extract_pages(path: Path, *, ocr: bool = False) -> list[dict[str, Any]]:
    """Devuelve [{page, text, chars}] con el Markdown ya limpio de cada página."""
    import pymupdf4llm  # import diferido: carga el modelo de layout (lento)

    pages = pymupdf4llm.to_markdown(
        str(path),
        page_chunks=True,
        header=False,  # sin encabezados de página repetidos
        footer=False,  # sin pies de página / numeración
        ignore_images=True,
        ignore_graphics=True,
        use_ocr=ocr,
        ocr_language="spa+eng",
        show_progress=False,
    )
    out = []
    for i, p in enumerate(pages, 1):
        text = clean_markdown(p.get("text", ""))
        page_no = p.get("metadata", {}).get("page_number") or i
        out.append({"page": page_no, "text": text, "chars": len(text)})
    return out


def get_pdf_pages(
    asset: dict[str, Any], s: Settings, http: httpx.Client, *, ocr: bool = False
) -> dict[str, Any]:
    """Descarga + extrae (con caché). Devuelve {pages, low_text_pages, error}."""
    key = cache_key(asset["sys"]["id"], asset["url"])
    cached = s.extracted_dir / f"{key}.json"
    if cached.exists():
        data = json.loads(cached.read_text())
        # Con --ocr solo se re-extraen los PDFs que tenían páginas sin texto
        needs_ocr = ocr and not data.get("ocr") and data.get("low_text_pages")
        if data.get("extractor_version") == EXTRACTOR_VERSION and not needs_ocr:
            return data

    pdf_path = download(asset["url"], s.pdf_dir / f"{key}.pdf", http)
    pages = extract_pages(pdf_path, ocr=ocr)
    data = {
        "extractor_version": EXTRACTOR_VERSION,
        "ocr": ocr,
        "asset_id": asset["sys"]["id"],
        "file_name": asset.get("fileName"),
        "pages": pages,
        "low_text_pages": [p["page"] for p in pages if p["chars"] < LOW_TEXT_CHARS],
    }
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_text(json.dumps(data, ensure_ascii=False))
    return data
