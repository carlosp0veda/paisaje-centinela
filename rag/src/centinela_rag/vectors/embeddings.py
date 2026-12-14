"""Embeddings con Ollama (`/api/embed`).

bge-m3 es multilingüe (español/inglés en el mismo espacio vectorial), acepta hasta
8192 tokens y no necesita prefijos de consulta/pasaje. Ollama devuelve vectores
normalizados; en Qdrant se usa distancia coseno.
"""

from __future__ import annotations

import time

import httpx

from ..config import Settings


class Embedder:
    def __init__(self, s: Settings):
        self.url = s.ollama_url.rstrip("/")
        self.model = s.embed_model
        self.batch = s.embed_batch
        self.http = httpx.Client(timeout=600)
        self.tokens_seen = 0  # suma de prompt_eval_count (para calibrar el tamaño de chunk)

    def check(self) -> int:
        """Verifica que Ollama responda y el modelo esté descargado; devuelve la dimensión."""
        try:
            tags = self.http.get(f"{self.url}/api/tags").json()
        except httpx.HTTPError as e:
            raise SystemExit(f"Ollama no responde en {self.url} ({e}). ¿Está corriendo `ollama serve`?")
        names = {m["name"].split(":")[0] for m in tags.get("models", [])}
        if self.model.split(":")[0] not in names:
            raise SystemExit(f"Falta el modelo de embeddings. Corre: ollama pull {self.model}")
        return len(self.embed(["dimension probe"])[0])

    def _post(self, texts: list[str]) -> list[list[float]]:
        for attempt in range(4):
            try:
                r = self.http.post(
                    f"{self.url}/api/embed",
                    json={"model": self.model, "input": texts, "truncate": True},
                )
                r.raise_for_status()
                body = r.json()
                self.tokens_seen += body.get("prompt_eval_count", 0)
                return body["embeddings"]
            except httpx.HTTPError:
                if attempt == 3:
                    raise
                time.sleep(2**attempt)
        raise RuntimeError("unreachable")

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch):
            out.extend(self._post(texts[i : i + self.batch]))
        return out
