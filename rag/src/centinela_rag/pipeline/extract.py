"""Etapa 1 — extract: Contentful + PDFs -> documents.jsonl + extract_report.json."""

from __future__ import annotations

from typing import Any

from ..artifacts import read_documents, write_documents
from ..config import Settings
from ..sources.documents import Extractor


def run_extract(s: Settings, *, only: list[str] | None = None, ocr: bool = False) -> dict[str, Any]:
    ex = Extractor(s, ocr=ocr)
    docs = ex.run(only)
    if only and s.documents_path.exists():
        # Extracción parcial: se reemplazan solo los tipos pedidos y se conservan los demás,
        # para que `index` no borre (prune) lo que no se volvió a extraer.
        keep = [d for d in read_documents(s) if d.source_type not in only]
        docs = keep + docs
    report = write_documents(docs, s, ex.report)
    return {
        "documents": len(docs),
        **report["counts"],
        "pdf_errors": len(report["pdf_errors"]),
        "files_with_low_text_pages": len(report["low_text"]),
        "incomplete_documents": report["incomplete_documents"],
        "report": str(s.report_path),
    }
