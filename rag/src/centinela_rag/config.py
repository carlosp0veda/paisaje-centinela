"""Configuración central, leída de variables de entorno.

Orden de carga: `rag/.env` primero y luego el `.env` del sitio (que ya trae
SPACE_ID y CDA_TOKEN). `load_dotenv` no sobrescribe variables ya definidas, así
que lo que exportes en la terminal siempre gana.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

RAG_DIR = Path(__file__).resolve().parents[2]  # rag/ (src/centinela_rag/config.py)
REPO_ROOT = RAG_DIR.parent

load_dotenv(RAG_DIR / ".env")
load_dotenv(REPO_ROOT / ".env")


def _int(name: str, default: int) -> int:
    return int(os.getenv(name, default))


@dataclass(frozen=True)
class Settings:
    # Contentful (mismas credenciales que usa el sitio)
    space_id: str = os.getenv("SPACE_ID", "")
    cda_token: str = os.getenv("CDA_TOKEN", "")
    contentful_env: str = os.getenv("CONTENTFUL_ENVIRONMENT", "master")
    # Prefijo para construir URLs absolutas del sitio; vacío = rutas relativas (/articulos/slug)
    site_url: str = os.getenv("SITE_URL", "").rstrip("/")

    # Artefactos intermedios (PDFs, texto extraído, JSONL de documentos y chunks)
    data_dir: Path = Path(os.getenv("RAG_DATA_DIR", str(RAG_DIR / ".data")))

    # Qdrant
    qdrant_url: str = os.getenv("QDRANT_URL", "http://localhost:6333")
    # Alternativa sin servidor: modo embebido de qdrant-client en una carpeta local
    # (útil para pruebas; para producción usa el servidor de docker-compose o Qdrant Cloud).
    qdrant_path: str | None = os.getenv("QDRANT_PATH") or None
    qdrant_api_key: str | None = os.getenv("QDRANT_API_KEY") or None
    collection: str = os.getenv("QDRANT_COLLECTION", "paisaje_centinela")

    # Embeddings (Ollama local). bge-m3: multilingüe, 1024 dims, contexto de 8k tokens.
    ollama_url: str = os.getenv("OLLAMA_URL", "http://localhost:11434")
    embed_model: str = os.getenv("EMBED_MODEL", "bge-m3")
    embed_batch: int = _int("EMBED_BATCH", 32)

    # Chunking (tokens aproximados, ver chunking.approx_tokens)
    chunk_target_tokens: int = _int("CHUNK_TARGET_TOKENS", 400)
    chunk_overlap_tokens: int = _int("CHUNK_OVERLAP_TOKENS", 60)
    chunk_min_tokens: int = _int("CHUNK_MIN_TOKENS", 80)
    # Un párrafo que aparece en al menos N documentos distintos se trata como texto repetido
    # (logos, pie institucional, avisos legales) y no se indexa.
    boilerplate_min_docs: int = _int("BOILERPLATE_MIN_DOCS", 5)

    # Recuperación y generación
    top_k: int = _int("RAG_TOP_K", 8)
    max_chunks_per_doc: int = _int("RAG_MAX_CHUNKS_PER_DOC", 3)
    claude_model: str = os.getenv("RAG_CLAUDE_MODEL", "claude-opus-5-5")
    claude_effort: str = os.getenv("RAG_CLAUDE_EFFORT", "medium")

    @property
    def pdf_dir(self) -> Path:
        return self.data_dir / "pdf"

    @property
    def extracted_dir(self) -> Path:
        return self.data_dir / "extracted"

    @property
    def documents_path(self) -> Path:
        return self.data_dir / "documents.jsonl"

    @property
    def chunks_path(self) -> Path:
        return self.data_dir / "chunks.jsonl"

    @property
    def report_path(self) -> Path:
        return self.data_dir / "extract_report.json"

    @property
    def manifest_path(self) -> Path:
        return self.data_dir / "manifest.json"


settings = Settings()
