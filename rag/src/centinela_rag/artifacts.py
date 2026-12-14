"""Archivos intermedios en `.data/`: el contrato entre etapas.

  extract  escribe  documents.jsonl + extract_report.json
  chunk    lee documents.jsonl, escribe chunks.jsonl + manifest.json
  index    lee chunks.jsonl + manifest.json

Toda lectura y escritura de estos archivos pasa por aquí; las rutas salen de `Settings`.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from .config import Settings
from .models import Document


def _write_jsonl(path, records: Iterable[dict[str, Any]]) -> None:
    with path.open("w") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


# -- documents.jsonl + extract_report.json (extract) -------------------------------------------
def write_documents(docs: list[Document], s: Settings, report: dict[str, Any]) -> dict[str, Any]:
    """Guarda los documentos y el reporte de extracción; devuelve el reporte final."""
    s.data_dir.mkdir(parents=True, exist_ok=True)
    _write_jsonl(s.documents_path, (d.to_dict() for d in docs))
    report = {**report, "counts": dict(report["counts"])}
    report["empty_documents"] = [d.doc_id for d in docs if not any(b.text for b in d.blocks)]
    report["incomplete_documents"] = [d.doc_id for d in docs if d.incomplete]
    s.report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def read_documents(s: Settings) -> list[Document]:
    if not s.documents_path.exists():
        raise SystemExit(f"No existe {s.documents_path}. Corre primero: centinela-rag extract")
    with s.documents_path.open() as f:
        return [Document.from_dict(json.loads(line)) for line in f if line.strip()]


# -- chunks.jsonl + manifest.json (chunk -> index) ---------------------------------------------
def write_chunks(records: Iterable[dict[str, Any]], manifest: dict[str, dict[str, Any]], s: Settings) -> None:
    """`records`: un dict por chunk (Chunk + campos del documento). `manifest`: uno por documento."""
    _write_jsonl(s.chunks_path, records)
    s.manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1))


def read_manifest(s: Settings) -> dict[str, dict[str, Any]]:
    if not s.manifest_path.exists():
        raise SystemExit("No hay chunks. Corre primero: centinela-rag chunk")
    return json.loads(s.manifest_path.read_text())


def read_chunks_by_doc(s: Settings) -> dict[str, list[dict[str, Any]]]:
    by_doc: dict[str, list[dict[str, Any]]] = defaultdict(list)
    with s.chunks_path.open() as f:
        for line in f:
            rec = json.loads(line)
            by_doc[rec["doc_id"]].append(rec)
    return by_doc
