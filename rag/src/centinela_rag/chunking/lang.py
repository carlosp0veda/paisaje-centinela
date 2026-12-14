"""Idioma de un chunk (es/en) por conteo de palabras frecuentes; se guarda como `lang`."""

from __future__ import annotations

import re

ES_WORDS = frozenset(
    "el la los las de del que y en un una por para con se es su al como más pero sus "
    "este esta entre sobre también fue son lo ha".split()
)
EN_WORDS = frozenset(
    "the and of to in is for that with on as are by this from be an or was were "
    "which have has their its".split()
)
WORD = re.compile(r"[a-záéíóúüñ]+")


def detect_lang(text: str) -> str | None:
    words = WORD.findall(text[:20_000].lower())
    es = sum(w in ES_WORDS for w in words)
    en = sum(w in EN_WORDS for w in words)
    if es + en < 5:
        return None
    return "es" if es >= en else "en"
