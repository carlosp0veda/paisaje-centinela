"""Una etapa por módulo; cada `run_*` recibe `Settings` y devuelve un resumen para la CLI.

  extract.py  run_extract  Contentful + PDFs -> documents.jsonl
  chunk.py    run_chunk    documents.jsonl -> chunks.jsonl + manifest.json
  index.py    run_index    chunks.jsonl -> Qdrant (incremental)
"""
