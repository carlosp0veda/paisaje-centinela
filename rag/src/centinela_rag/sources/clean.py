"""Normalización del texto extraído (PDF -> Markdown y texto enriquecido -> Markdown).

Objetivo: dejar Markdown "plano" con encabezados y tablas, sin ruido de maquetación,
para que los embeddings representen el contenido y no el formato.
"""

from __future__ import annotations

import re
import unicodedata

LIGATURES = {"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "ft", "ﬆ": "st"}
INVISIBLE = dict.fromkeys(map(ord, "­​‌‍﻿"), None)

PICTURE_TEXT = re.compile(
    r"<!--\s*Start of picture text\s*-->.*?<!--\s*End of picture text\s*-->", re.S | re.I
)
HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
SUP = re.compile(r"<sup>(.*?)</sup>", re.S | re.I)
BR = re.compile(r"<br\s*/?>", re.I)
TAG = re.compile(r"</?(?:mark|u|span|b|i|em|strong|sub|small|font)\b[^>]*>", re.I)
BOLD = re.compile(r"\*\*|__")
ITALIC = re.compile(r"(?<![\w*])[*_](?=\S)(.+?)(?<=\S)[*_](?![\w*])")
BLANK_LINE = re.compile(r"_{3,}")  # renglones de formularios "________"
TOC_LINE = re.compile(r"^.*(?:\.\s?){4,}\s*\d{1,4}\s*$|^.*…{2,}\s*\d{1,4}\s*$", re.M)
PAGE_NUMBER_LINE = re.compile(r"^\s*(?:p[áa]g(?:ina)?\.?\s*)?\d{1,4}\s*$", re.M | re.I)
# "intensi- ficación" / "intensi-\nficación" -> "intensificación". Solo entre minúsculas y
# con un espacio o salto tras el guion, para no unir compuestos ("costo-beneficio") ni
# "pre- y post-".
HYPHENATION = re.compile(
    r"([a-záéíóúüñ])-(?:[ \t]*\n[ \t]*|[ \t]+)(?![yoeu]\b)([a-záéíóúüñ])"
)
MULTI_SPACE = re.compile(r"[ \t ]+")
MULTI_NEWLINE = re.compile(r"\n{3,}")


def normalize_unicode(text: str) -> str:
    text = unicodedata.normalize("NFC", text).translate(INVISIBLE)
    for k, v in LIGATURES.items():
        text = text.replace(k, v)
    return text


def clean_markdown(text: str) -> str:
    text = normalize_unicode(text)
    text = PICTURE_TEXT.sub("", text)  # etiquetas sueltas de gráficos (ejes, leyendas)
    text = HTML_COMMENT.sub("", text)
    text = IMAGE.sub("", text)
    text = SUP.sub(r"^\1", text)
    text = BR.sub(" ", text)
    text = TAG.sub("", text)

    text = BLANK_LINE.sub("\x00", text)  # protege los renglones antes de quitar cursivas
    text = BOLD.sub("", text)
    text = ITALIC.sub(r"\1", text)
    text = text.replace("\x00", "___")

    text = TOC_LINE.sub("", text)
    text = PAGE_NUMBER_LINE.sub("", text)
    text = HYPHENATION.sub(r"\1\2", text)

    lines = [MULTI_SPACE.sub(" ", line).strip() for line in text.split("\n")]
    # Encabezados vacíos tras la limpieza ("## ") no aportan nada
    lines = [line for line in lines if not re.fullmatch(r"#{1,6}", line)]
    text = "\n".join(lines)
    return MULTI_NEWLINE.sub("\n\n", text).strip()

