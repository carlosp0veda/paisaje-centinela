"""Etapa 1 — de dónde sale el contenido: Contentful y los PDFs adjuntos, normalizados a `Document`.

  contentful.py  cliente GraphQL paginado + una consulta por tipo de contenido
  documents.py   `Extractor`: una función por tipo que arma el `Document` (ficha + texto + PDFs)
  pdf.py         descarga y extracción con PyMuPDF4LLM, con caché en `.data/`
  richtext.py    texto enriquecido de Contentful (JSON) -> Markdown
  clean.py       limpieza común del Markdown (ligaduras, guiones, ruido de maquetación)
"""
