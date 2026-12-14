"""Qué no se indexa: bibliografías, índices, listas de citas y texto repetido (boilerplate)."""

from __future__ import annotations

import hashlib
import re
from collections import Counter

from ..models import Document
from .units import HEADING

# -- Secciones que se saltan -----------------------------------------------------------------
_NUM = r"^(?:(?:\d+(?:\.\d+)*|[IVXLC]+)\.?\s+)?"  # "2.1 " o "VI. "
REFS_SECTION = re.compile(
    _NUM + r"(?:bibliograf[íi]a(?: citada| consultada| m[áa]s relevante)?|"
    r"referencias(?: bibliogr[áa]ficas| citadas| consultadas)?|literatura (?:citada|consultada)|"
    r"obras citadas|documentos (?:de )?consultados|fuentes consultadas|"
    r"references|bibliography|literature cited|works cited)\s*:?$",
    re.I,
)
TOC_SECTION = re.compile(
    _NUM + r"(?:contenido|[íi]ndice(?: general| de (?:cuadros|figuras|tablas))?|"
    r"tabla de contenidos?|table of contents|contents|lista de (?:cuadros|figuras|tablas))\s*:?$",
    re.I,
)
# Línea de índice: puntos guía, o termina en número de página (también dentro de una tabla)
TOC_ENTRY = re.compile(r"(?:\.\s?){3,}|…{2,}|\|\s*\d{1,4}\s*\|?\s*$|\s\d{1,4}\s*$")


def skip_kind(title: str) -> str | None:
    if REFS_SECTION.match(title):
        return "refs"
    if TOC_SECTION.match(title):
        return "toc"
    return None


# -- Forma de los párrafos -------------------------------------------------------------------
YEAR = re.compile(r"\b(?:19|20)\d{2}[a-z]?\b")
# Inicio de una entrada bibliográfica: "Somarriba, E." / "Orozco L, López A" / "FAO (2010)" /
# "CATIE. 2014." / "Edwards, D; Larsen, T", opcionalmente como ítem de lista.
REF_LINE_START = re.compile(
    r"^(?:[-•*>]\s*)?[A-ZÁÉÍÓÚÑ][\w'’.\-]*(?:,|;| [A-Z]{1,3}(?:[,;.]| y | and | &)| \(|\.)"
)


def is_reference_line(line: str) -> bool:
    return bool(REF_LINE_START.match(line.strip()) and YEAR.search(line[:200]))


def looks_like_references(text: str) -> bool:
    """Lista de referencias (APA, Vancouver, autor-año): la mayoría de sus líneas son entradas.

    Se mira la forma de las líneas y no la cantidad de años, porque la prosa científica
    también está llena de citas en el texto ("(Boshier et al. 2004)").
    """
    lines = [line for line in text.split("\n") if line.strip()]
    refs = sum(is_reference_line(line) for line in lines)
    return refs >= 3 and refs / len(lines) >= 0.5


def looks_like_toc(text: str) -> bool:
    lines = [line for line in text.split("\n") if line.strip()]
    if len(lines) == 1 and len(text) < 80:
        return True  # entrada suelta: "Introducción"
    return sum(bool(TOC_ENTRY.search(line)) for line in lines) / len(lines) >= 0.5


def looks_like_reference_entry(text: str) -> bool:
    return looks_like_references(text) or is_reference_line(text.split("\n", 1)[0])


def letter_ratio(text: str) -> float:
    chars = [c for c in text if not c.isspace() and c not in "|-:"]
    if not chars:
        return 0.0
    return sum(c.isalpha() for c in chars) / len(chars)


# -- Texto repetido --------------------------------------------------------------------------
def normalize_for_hash(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


def paragraph_hash(text: str) -> str:
    return hashlib.sha1(normalize_for_hash(text).encode()).hexdigest()


def find_boilerplate(docs: list[Document], min_docs: int) -> frozenset[str]:
    """Hashes de párrafos (>= 40 caracteres) presentes en >= min_docs documentos distintos."""
    counter: Counter[str] = Counter()
    for d in docs:
        hashes = set()
        for b in d.blocks:
            for para in re.split(r"\n\s*\n", b.text):
                para = para.strip()
                if len(para) >= 40 and not HEADING.match(para):
                    hashes.add(paragraph_hash(para))
        counter.update(hashes)
    return frozenset(h for h, n in counter.items() if n >= min_docs)
