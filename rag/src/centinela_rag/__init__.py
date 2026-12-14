"""Pipeline de extracción, chunking y embeddings de Paisaje Centinela hacia Qdrant, con un RAG simple.

  sources/    Contentful + PDFs -> Document           (etapa 1)
  chunking/   Document -> Chunk                       (etapa 2)
  vectors/    embeddings (Ollama) y colección (Qdrant) (etapa 3 y consultas)
  rag/        recuperación + respuesta con Claude
  pipeline/   orquesta cada etapa: lee y escribe `.data/` vía artifacts.py
  cli.py      comandos `centinela-rag ...`
"""
