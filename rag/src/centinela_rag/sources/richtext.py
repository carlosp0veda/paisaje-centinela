"""Convierte documentos de texto enriquecido de Contentful (JSON) a Markdown.

Se conservan los encabezados (para el chunking por secciones), listas y tablas.
Los recursos incrustados (imágenes) se omiten; los enlaces quedan como su texto.
"""

from __future__ import annotations

from typing import Any

Node = dict[str, Any]


def _inline(node: Node) -> str:
    t = node.get("nodeType")
    if t == "text":
        return node.get("value", "")
    if t in ("embedded-entry-inline", "embedded-asset-block", "embedded-entry-block"):
        return ""
    return "".join(_inline(c) for c in node.get("content", []))


def _cell_text(node: Node) -> str:
    return " ".join(_inline(c).strip() for c in node.get("content", [])).replace("|", "/")


def _block(node: Node, depth: int = 0) -> list[str]:
    t = node.get("nodeType", "")
    content = node.get("content", [])

    if t == "document":
        out: list[str] = []
        for c in content:
            out.extend(_block(c, depth))
        return out
    if t == "paragraph":
        text = _inline(node).strip()
        return [text] if text else []
    if t.startswith("heading-"):
        level = int(t.rsplit("-", 1)[1])
        text = _inline(node).strip()
        return [f"{'#' * level} {text}"] if text else []
    if t in ("unordered-list", "ordered-list"):
        lines = []
        for i, item in enumerate(content, 1):
            bullet = f"{i}." if t == "ordered-list" else "-"
            parts = []
            for c in item.get("content", []):
                parts.extend(_block(c, depth + 1))
            first, *rest = parts or [""]
            lines.append(f"{'  ' * depth}{bullet} {first}")
            lines.extend(f"{'  ' * (depth + 1)}{r}" for r in rest)
        return ["\n".join(lines)]
    if t == "blockquote":
        inner = [line for c in content for line in _block(c, depth)]
        return ["\n".join(f"> {line}" for line in inner)]
    if t == "table":
        rows = []
        for i, row in enumerate(content):
            cells = [_cell_text(c) for c in row.get("content", [])]
            rows.append("| " + " | ".join(cells) + " |")
            if i == 0:
                rows.append("|" + "---|" * len(cells))
        return ["\n".join(rows)]
    if t in ("embedded-asset-block", "embedded-entry-block", "hr"):
        return []
    # Nodo desconocido: rescatar su texto
    text = _inline(node).strip()
    return [text] if text else []


def to_markdown(doc: Node | None) -> str:
    if not doc:
        return ""
    return "\n\n".join(_block(doc))
