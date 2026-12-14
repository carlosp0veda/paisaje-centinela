"""Etapa 2 — Chunking: `Document` -> `Chunk`s.

Estrategia (estructura primero, tamaño después):

1. Se recorren los bloques de cada archivo en orden y se parten en *unidades*: párrafos
   (separados por línea en blanco) y encabezados Markdown (`#`..`######`).
   - Un párrafo cortado por un salto de página (no termina en puntuación y la página
     siguiente empieza en minúscula) se vuelve a unir, conservando el rango de páginas.
   - Los encabezados mantienen una pila -> ruta de sección ("Introducción > Antecedentes").
   - Se omiten secciones sin valor para responder preguntas: bibliografía/referencias e
     índices/tablas de contenido; también párrafos repetidos en muchos documentos
     (boilerplate institucional) y párrafos duplicados dentro del mismo documento.
2. Las unidades se empaquetan en chunks de ~`target` tokens:
   - Un encabezado cierra el chunk actual si ya tiene al menos `min` tokens (los
     chunks no mezclan secciones salvo que la sección anterior sea diminuta).
   - Al cortar por tamaño dentro de una sección, el siguiente chunk arranca con las
     últimas oraciones del anterior (`overlap` tokens) para no perder contexto.
   - Un párrafo más largo que `target` se divide por oraciones (tablas: por filas,
     repitiendo la fila de encabezado; texto sin puntuación: por palabras).
   - Un último chunk menor que `min` se fusiona con el anterior.
3. Cada chunk lleva un encabezado de contexto (título, tipo, año/categoría, sección)
   que se antepone **solo al texto que se vectoriza** (`embed_text`), de modo que un
   fragmento como "Los rendimientos fueron bajos..." quede anclado a su documento.

Módulos:
  units.py      bloques -> párrafos y encabezados (paso 1)
  filters.py    qué se descarta: bibliografías, índices, citas, boilerplate
  splitting.py  tokens aproximados y división de textos largos
  lang.py       detección de idioma (es/en) por palabras frecuentes
  chunker.py    empaquetado por secciones, encabezado de contexto, ids y hash (pasos 2-3)
"""

from .chunker import ChunkParams, chunk_document, doc_hash
from .filters import find_boilerplate
from .lang import detect_lang
from .splitting import approx_tokens, split_long, split_sentences

__all__ = [
    "ChunkParams",
    "approx_tokens",
    "chunk_document",
    "detect_lang",
    "doc_hash",
    "find_boilerplate",
    "split_long",
    "split_sentences",
]
