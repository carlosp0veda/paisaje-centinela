"""Cliente mínimo de la GraphQL Content API de Contentful con paginación.

Contentful limita la "complejidad" de cada consulta (11 000 por defecto): una colección
con limit=100 y una subcolección sin límite explícito cuesta 100 x 100. Por eso cada
tipo de contenido se pide por separado, con páginas pequeñas y límites explícitos en
las subcolecciones (pdfCollection, autoresCollection...).
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import httpx

from ..config import Settings

ASSET = "sys { id } url title fileName contentType size"
AUTHOR = "... on Autor { nombre slug }"
SYS = "sys { id publishedAt firstPublishedAt }"

# tipo -> (colección GraphQL, campos, tamaño de página)
QUERIES: dict[str, tuple[str, str, int]] = {
    "articulo": (
        "articuloCollection",
        f"{SYS} titulo slug contenido {{ json }} publicador {{ {AUTHOR} }}",
        25,
    ),
    "publicacion": (
        "publicacionesCollection",
        f"""{SYS} titulo slug categoria aoDePublicacin resumen {{ json }}
        pdfCollection(limit: 10) {{ items {{ {ASSET} }} }}
        autoresCollection(limit: 20) {{ items {{ {AUTHOR} }} }}""",
        20,
    ),
    "presentacion": (
        "presentacionesCollection",
        f"{SYS} tituloDePresentacion slug presentacion {{ {ASSET} }}",
        50,
    ),
    "base_de_datos": (
        "basesDeDatosCollection",
        f"{SYS} nombre descripcion aoDePublicacin archivoCollection(limit: 10) {{ items {{ {ASSET} }} }}",
        25,
    ),
    "investigador": (
        "autorCollection",
        f"{SYS} nombre slug organizacion rol descripcion {{ json }}",
        50,
    ),
    "paisaje": (
        "paisajeCentinelaCollection",
        f"{SYS} tipoDeContenido excerp desarrolloDelContenido {{ json }}",
        10,
    ),
}


class ContentfulError(RuntimeError):
    pass


class Contentful:
    def __init__(self, s: Settings):
        if not s.space_id or not s.cda_token:
            raise SystemExit(
                "Faltan SPACE_ID / CDA_TOKEN. Se leen del .env del sitio o de rag/.env."
            )
        self.url = (
            f"https://graphql.contentful.com/content/v1/spaces/{s.space_id}"
            f"/environments/{s.contentful_env}"
        )
        self.http = httpx.Client(
            timeout=60, headers={"Authorization": f"Bearer {s.cda_token}"}
        )

    def query(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        for attempt in range(6):
            r = self.http.post(self.url, json={"query": query, "variables": variables or {}})
            if r.status_code == 429 or r.status_code >= 500:
                wait = float(r.headers.get("X-Contentful-RateLimit-Reset", 2**attempt))
                time.sleep(min(wait, 30))
                continue
            body = r.json()
            if body.get("errors"):
                raise ContentfulError(body["errors"])
            r.raise_for_status()
            return body["data"]
        raise ContentfulError(f"Contentful no respondió tras varios intentos ({r.status_code})")

    def collection(self, source_type: str) -> Iterator[dict[str, Any]]:
        name, fields, page_size = QUERIES[source_type]
        q = (
            f"query($limit: Int!, $skip: Int!) {{ {name}(limit: $limit, skip: $skip, "
            f"order: sys_id_ASC) {{ total items {{ {fields} }} }} }}"
        )
        skip = 0
        while True:
            data = self.query(q, {"limit": page_size, "skip": skip})[name]
            # Entradas con enlaces rotos pueden llegar como null
            yield from (item for item in data["items"] if item)
            skip += page_size
            if skip >= data["total"]:
                break
