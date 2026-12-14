"""Tamaño: tokens aproximados y división de textos largos (oraciones, filas de tabla, palabras)."""

from __future__ import annotations

import re
from collections.abc import Iterable

# ~4 caracteres por token para español/inglés con el tokenizador de bge-m3 (XLM-R).
# Calibrado contra `prompt_eval_count` de Ollama (ver README).
CHARS_PER_TOKEN = 4.0

SENTENCE_END = re.compile(r"(?<=[.!?…;])\s+(?=[¿¡\"“«(\[A-ZÁÉÍÓÚÑ])")
ABBREVIATION = re.compile(
    r"\b(?:et al|Sr|Sra|Dr|Dra|Ing|Lic|Fig|fig|Figs|Tab|No|Nº|núm|vol|pág|págs|p|pp|ca|cf|"
    r"aprox|etc|e\.g|i\.e|p\. ej|Ej|Av|Depto|Dpto)\.$"
)


def approx_tokens(text: str) -> int:
    return max(1, round(len(text) / CHARS_PER_TOKEN))


def split_sentences(text: str) -> list[str]:
    raw = SENTENCE_END.split(text)
    out: list[str] = []
    for s in raw:
        if out and ABBREVIATION.search(out[-1]):
            out[-1] = f"{out[-1]} {s}"
        else:
            out.append(s)
    return [s.strip() for s in out if s.strip()]


def _pack(pieces: Iterable[str], target: int, sep: str, header: str = "") -> list[str]:
    out: list[str] = []
    cur: list[str] = []
    cur_tokens = approx_tokens(header) if header else 0
    for p in pieces:
        t = approx_tokens(p)
        if cur and cur_tokens + t > target:
            out.append(sep.join(([header] if header else []) + cur))
            cur, cur_tokens = [], approx_tokens(header) if header else 0
        cur.append(p)
        cur_tokens += t
    if cur:
        out.append(sep.join(([header] if header else []) + cur))
    return out


def split_long(text: str, target: int) -> list[str]:
    """Divide un párrafo > target: tabla por filas, prosa por oraciones, resto por palabras."""
    lines = text.split("\n")
    if len(lines) > 2 and lines[0].startswith("|"):
        header = "\n".join(lines[:2]) if re.match(r"^\|[\s:|-]+\|?$", lines[1]) else ""
        rows: list[str] = []
        for row in lines[2:] if header else lines:
            if approx_tokens(row) > target:
                # Fila gigante: casi siempre texto a varias columnas que el detector de
                # layout tomó por tabla. Se trata como prosa.
                cells = [c.strip() for c in row.strip().strip("|").split("|") if c.strip()]
                rows.extend(split_long(" ".join(cells), target))
            else:
                rows.append(row)
        return _pack(rows, target, "\n", header)

    pieces: list[str] = []
    for sentence in split_sentences(text):
        if approx_tokens(sentence) <= target:
            pieces.append(sentence)
        else:  # sin puntuación útil (listas largas, OCR): ventanas de palabras
            words = sentence.split()
            step = max(1, int(target * CHARS_PER_TOKEN / 6))  # ~6 caracteres por palabra
            pieces.extend(" ".join(words[i : i + step]) for i in range(0, len(words), step))
    return _pack(pieces, target, " ")


def tail_for_overlap(text: str, overlap_tokens: int) -> str:
    """Últimas oraciones completas del chunk anterior, hasta `overlap_tokens`."""
    if overlap_tokens <= 0:
        return ""
    sentences = split_sentences(text.replace("\n\n", " "))
    tail: list[str] = []
    total = 0
    for s in reversed(sentences):
        t = approx_tokens(s)
        if total + t > overlap_tokens:
            break
        tail.insert(0, s)
        total += t
    return " ".join(tail)
