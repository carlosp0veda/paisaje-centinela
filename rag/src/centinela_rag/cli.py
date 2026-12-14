"""CLI: `uv run centinela-rag <comando>`.

  extract   Contentful + PDFs -> .data/documents.jsonl   (descargas y extracción con caché)
  chunk     documents.jsonl   -> .data/chunks.jsonl + manifest.json
  index     chunks.jsonl      -> Qdrant (incremental)
  ingest    extract + chunk + index
  search    recuperación sola (sin LLM), para depurar
  ask       RAG completo con Claude
  stats     estado de la colección
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

from .config import settings as s
from .models import SOURCE_TYPES

TYPES = list(SOURCE_TYPES)


def _print(title: str, data: dict) -> None:
    print(f"\n== {title}")
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_extract(args) -> None:
    from .pipeline.extract import run_extract

    _print("extract", run_extract(s, only=args.only, ocr=args.ocr))


def cmd_chunk(args) -> None:
    from .pipeline.chunk import run_chunk

    _print("chunk", run_chunk(s))


def cmd_index(args) -> None:
    from .pipeline.index import run_index

    _print("index", run_index(s, rebuild=args.rebuild, prune=not args.no_prune))


def cmd_ingest(args) -> None:
    cmd_extract(args)
    cmd_chunk(args)
    cmd_index(args)


def _filters(args) -> dict:
    return {"source_types": args.type, "year_from": args.year_from, "k": args.k}


def cmd_search(args) -> None:
    from .rag.retrieval import retrieve, source_list

    hits = retrieve(args.question, s, **_filters(args))
    for h in hits:
        p = h.payload
        print(f"\n[{h.n}] {h.score:.3f}  {p['title']} — {h.label}")
        if p.get("section"):
            print(f"    § {p['section']}")
        snippet = p["text"].replace("\n", " ")
        print(f"    {snippet[:400]}{'…' if len(snippet) > 400 else ''}")
    if not hits:
        print("Sin resultados.")
    elif args.verbose:
        print("\n" + source_list(hits, s))


def cmd_ask(args) -> None:
    import anthropic

    from .rag.generation import answer
    from .rag.retrieval import retrieve, source_list

    hits = retrieve(args.question, s, **_filters(args))
    if not hits:
        print("No encontré fragmentos relevantes en la colección.")
        return
    try:
        answer(args.question, hits, s)
    except anthropic.AuthenticationError:
        sys.exit("\nClaude: credenciales inválidas. Define ANTHROPIC_API_KEY (o usa `ant auth login`).")
    except anthropic.APIConnectionError as e:
        sys.exit(f"\nClaude: no se pudo conectar ({e}).")
    except anthropic.APIStatusError as e:
        sys.exit(f"\nClaude: error {e.status_code}: {e.message}")
    except TypeError as e:  # sin ninguna credencial configurada
        if "authentication" in str(e).lower() or "api_key" in str(e).lower():
            sys.exit("\nClaude: falta ANTHROPIC_API_KEY (o un perfil de `ant auth login`).")
        raise
    print("\n\nFuentes:\n" + source_list(hits, s))


def cmd_stats(args) -> None:
    from .vectors.store import Store

    store = Store(s)
    if not store.exists():
        sys.exit(f"La colección '{s.collection}' no existe todavía. Corre: centinela-rag ingest")
    _print("stats", store.summary())


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    ap = argparse.ArgumentParser(prog="centinela-rag", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add_extract_args(p):
        p.add_argument("--only", nargs="+", choices=TYPES, help="extraer solo estos tipos")
        p.add_argument("--ocr", action="store_true",
                       help="OCR para PDFs escaneados (requiere `brew install tesseract tesseract-lang` "
                            "o `uv pip install rapidocr`)")

    def add_index_args(p):
        p.add_argument("--rebuild", action="store_true", help="borra y recrea la colección")
        p.add_argument("--no-prune", action="store_true",
                       help="no borrar documentos que ya no existen en Contentful")

    def add_query_args(p):
        p.add_argument("question")
        p.add_argument("-k", type=int, default=None, help=f"fragmentos a recuperar (def. {s.top_k})")
        p.add_argument("--type", nargs="+", choices=TYPES, help="filtrar por tipo de contenido")
        p.add_argument("--year-from", type=int, help="solo documentos desde este año")
        p.add_argument("-v", "--verbose", action="store_true")

    p = sub.add_parser("extract", help="Contentful + PDFs -> documents.jsonl")
    add_extract_args(p)
    p.set_defaults(fn=cmd_extract)

    sub.add_parser("chunk", help="documents.jsonl -> chunks.jsonl").set_defaults(fn=cmd_chunk)

    p = sub.add_parser("index", help="chunks.jsonl -> Qdrant")
    add_index_args(p)
    p.set_defaults(fn=cmd_index)

    p = sub.add_parser("ingest", help="extract + chunk + index")
    add_extract_args(p)
    add_index_args(p)
    p.set_defaults(fn=cmd_ingest)

    p = sub.add_parser("search", help="solo recuperación (sin LLM)")
    add_query_args(p)
    p.set_defaults(fn=cmd_search)

    p = sub.add_parser("ask", help="pregunta con RAG + Claude")
    add_query_args(p)
    p.set_defaults(fn=cmd_ask)

    sub.add_parser("stats", help="estado de la colección").set_defaults(fn=cmd_stats)

    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
