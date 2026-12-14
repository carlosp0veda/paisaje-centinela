"""Bloques -> unidades: párrafos y encabezados Markdown en orden de lectura.

Un párrafo cortado por un salto de página (no termina en puntuación y la página
siguiente empieza en minúscula) se vuelve a unir y conserva el rango de páginas.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..models import Block

HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
TERMINAL = re.compile(r"[.!?…:;)\]»\"”]$")


@dataclass
class Unit:
    kind: str  # "heading" | "text"
    text: str
    page_start: int | None
    page_end: int | None
    level: int = 0


def to_units(blocks: list[Block]) -> list[Unit]:
    units: list[Unit] = []
    for block in blocks:
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", block.text) if p.strip()]
        first_in_block = True
        for para in paragraphs:
            # Un encabezado pegado a su primer párrafo sin línea en blanco
            lines = para.split("\n")
            pending: list[str] = []
            for line in lines:
                m = HEADING.match(line)
                if m:
                    if pending:
                        units.append(Unit("text", "\n".join(pending), block.page, block.page))
                        pending = []
                    units.append(
                        Unit("heading", m.group(2).strip(), block.page, block.page, len(m.group(1)))
                    )
                else:
                    pending.append(line)
            if not pending:
                first_in_block = False
                continue
            text = "\n".join(pending)
            prev = units[-1] if units else None
            if (
                first_in_block
                and prev is not None
                and prev.kind == "text"
                and block.page is not None
                and prev.page_end is not None
                and block.page == prev.page_end + 1
                and not TERMINAL.search(prev.text)
                and text[:1].islower()
            ):
                # Párrafo partido por el salto de página
                prev.text = f"{prev.text} {text}"
                prev.page_end = block.page
            else:
                units.append(Unit("text", text, block.page, block.page))
            first_in_block = False
    return units
