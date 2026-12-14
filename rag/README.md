# centinela-rag — extracción, chunking y embeddings hacia Qdrant

Pipeline que toma **todo el contenido de Paisaje Centinela en Contentful** (artículos,
publicaciones y sus PDFs, presentaciones, bases de datos, investigadores y la página
"¿Qué es un paisaje centinela?"), lo convierte en fragmentos (chunks) con contexto, los
vectoriza con **bge-m3** (Ollama) y los guarda en **Qdrant**. Encima hay un **RAG simple**:
la pregunta se vectoriza, se recuperan los fragmentos más cercanos y **Claude** responde
citando las fuentes.

```
Contentful GraphQL ──► extract ──► documents.jsonl ──► chunk ──► chunks.jsonl ──► index ──► Qdrant
        │                 │                                                       ▲          │
        └── PDFs (assets) ┘ descarga + PyMuPDF4LLM (Markdown por página)          │          │
                                                                    Ollama bge-m3 ┘          ▼
                                                              pregunta ──► embed ──► top-k ──► Claude ──► respuesta + citas
```

## Inicio rápido

Requisitos: [uv](https://docs.astral.sh/uv/), Docker, [Ollama](https://ollama.com).

```bash
cd rag
docker compose up -d          # Qdrant en http://localhost:6333 (dashboard: /dashboard)
ollama pull bge-m3            # modelo de embeddings (~1.2 GB)
uv sync                       # dependencias de Python
uv run centinela-rag ingest   # extract + chunk + index
uv run centinela-rag search "rendimiento del cacao bajo sombra en Centroamérica"
export ANTHROPIC_API_KEY=...  # solo para `ask`
uv run centinela-rag ask "¿Qué especies maderables se usan como sombra en cacaotales?"
```

`SPACE_ID` y `CDA_TOKEN` se leen del `.env` del sitio (la raíz del repo). Para cambiar
cualquier otro valor copia `.env.example` a `rag/.env`.

**Sin Docker**: `QDRANT_PATH=.data/qdrant_local uv run centinela-rag ingest` usa el modo
embebido de `qdrant-client` (los datos quedan en una carpeta, sin servidor). Sirve para
probar; para uso real usa el servidor (`docker compose`) o Qdrant Cloud (`QDRANT_URL` +
`QDRANT_API_KEY`). El modo embebido no admite dos procesos a la vez.

## Estructura del código

```
rag/
├── src/centinela_rag/
│   ├── cli.py          comandos: solo argumentos y salida
│   ├── config.py       Settings: variables de entorno y rutas de .data/
│   ├── models.py       Block, Document, Chunk y tipos de contenido
│   ├── artifacts.py    lectura/escritura de .data/ (el contrato entre etapas)
│   ├── pipeline/       una etapa por módulo: extract.py, chunk.py, index.py
│   ├── sources/        etapa 1: Contentful, PDFs, texto enriquecido, limpieza
│   ├── chunking/       etapa 2: unidades, filtros, división y empaquetado
│   ├── vectors/        embeddings (Ollama) y colección (Qdrant)
│   └── rag/            recuperación y respuesta con Claude
└── tests/              test_sources.py, test_chunking.py
```

Las dependencias van en un solo sentido: `cli` → `pipeline` / `rag` → `sources`,
`chunking`, `vectors` → `models`, `config`. Las etapas solo se comunican por los archivos
de `.data/` (todos pasan por `artifacts.py`), así que cada una se corre, se inspecciona y
se prueba por separado. La limpieza y el chunking no hacen I/O: son lo que cubren las pruebas.

## Qué se indexa

| Tipo (`source_type`) | Fuente en Contentful | Texto que se extrae | Enlace en la cita |
|---|---|---|---|
| `articulo` | `articulo` | autor + `contenido` (texto enriquecido) | `/articulos/<slug>` |
| `publicacion` | `publicaciones` | ficha (autores, categoría, año) + `resumen` + **todas las páginas de cada PDF** | PDF con `#page=N` |
| `presentacion` | `presentaciones` | páginas del PDF | PDF con `#page=N` |
| `base_de_datos` | `basesDeDatos` | ficha (nombre, año, descripción, nombres de archivo) + PDFs adjuntos | PDF o `/recursos/bases-de-datos` |
| `investigador` | `autor` | nombre, organización, rol, `descripcion` | `/investigadores/<slug>` |
| `paisaje` | `paisajeCentinela` | `excerp` + `desarrolloDelContenido` | `/acerca` |

No se vectoriza el contenido de las hojas de cálculo (`.xls/.xlsx`) de las bases de
datos: son tablas de datos crudos. Se indexan su nombre y la descripción del conjunto,
así que una pregunta como "¿hay datos de plagas en Masatepe?" sí las encuentra. Tampoco
se indexa el correo de los investigadores, y los perfiles que solo tienen el nombre (sin
organización, rol ni biografía) no generan chunks: un vector de dos palabras solo mete
ruido en la búsqueda.

## Etapa 1 — Extracción (`extract`)

`sources/` (`documents.py`, `contentful.py`, `pdf.py`, `richtext.py`, `clean.py`) · `pipeline/extract.py`

1. **Contentful GraphQL, un tipo por consulta y paginado** (`limit/skip`, orden por
   `sys_id`). La API limita la complejidad de cada consulta a 11 000; las subcolecciones
   llevan límite explícito (`pdfCollection(limit: 10)`, `autoresCollection(limit: 20)`) y
   el tamaño de página de cada tipo está en `contentful.QUERIES`. Reintenta 429/5xx.
2. **Texto enriquecido → Markdown** (`richtext.py`): conserva encabezados (`##`), listas
   y tablas; descarta imágenes incrustadas; los enlaces quedan como su texto.
3. **PDFs** (`pdf.py`):
   - Descarga a `.data/pdf/<asset_id>-<hash(url)>.pdf`. Contentful cambia la URL cuando se
     reemplaza el archivo, así que un PDF nuevo invalida la caché solo.
   - Extracción con **PyMuPDF4LLM en modo layout**: Markdown por página con encabezados
     detectados, orden de lectura correcto en documentos a dos columnas, tablas en Markdown,
     y **sin encabezados ni pies de página repetidos** (`header=False, footer=False`).
   - Se guarda el resultado limpio en `.data/extracted/<clave>.json` (versionado con
     `EXTRACTOR_VERSION`): las corridas siguientes no vuelven a procesar PDFs.
   - Páginas con < 80 caracteres se reportan como posibles escaneos en
     `extract_report.json` (`low_text`). Casi siempre son portadas o páginas de figuras,
     pero hay **8 PDFs completamente escaneados** (la serie técnica de CATIE `ST226`,
     `ST233`, `ST264`, `ST276`, `ST289`, `ST301` y dos "Descripción del ensayo", adjuntos a
     bases de datos de cacao) que hoy no aportan texto. Para incluirlos:
     `brew install tesseract tesseract-lang` (o `uv pip install rapidocr`) y luego
     `uv run centinela-rag ingest --ocr`; solo se re-extraen los PDFs con páginas sin texto.
4. **Limpieza** (`clean.py`), igual para PDFs y texto enriquecido:
   Unicode NFC y ligaduras (`ﬁ`→`fi`), caracteres invisibles, texto suelto de gráficos
   (etiquetas de ejes/leyendas), imágenes, `<sup>` → `^`, negritas/cursivas, líneas de
   índice con puntos guía (`Introducción ...... 12`), números de página sueltos, palabras
   cortadas por guion al final de línea (`intensi- ficación` → `intensificación`, sin
   tocar compuestos como `costo-beneficio`), renglones de formularios y espacios.
5. Cada entrada queda como un `Document` (`models.py`) con `Block`s (una página de PDF o
   un campo de texto) que conservan **página y archivo de origen**. Si un PDF falla, el
   documento se marca `incomplete` y el indexador conserva la versión anterior en Qdrant.

Salida: `.data/documents.jsonl` y `.data/extract_report.json` (conteos, errores de PDF,
páginas sin texto, documentos vacíos/incompletos).

## Etapa 2 — Chunking (`chunk`)

`chunking/` (`units.py`, `filters.py`, `splitting.py`, `lang.py`, `chunker.py`) · `pipeline/chunk.py`.
Estructura primero, tamaño después:

1. **Unidades**: los bloques se parten en párrafos y encabezados Markdown. Un párrafo
   cortado por un salto de página (no termina en puntuación y la página siguiente empieza
   en minúscula) se vuelve a unir y conserva el rango de páginas.
2. **Secciones**: los encabezados forman una ruta (`Resultados > Cadenas de valor`) que
   acompaña a cada chunk. Se omiten secciones que no responden preguntas:
   *Bibliografía/Referencias/Literatura citada o consultada* y *Contenido/Índice/Lista
   de cuadros* (también numeradas, "VI. Literatura consultada", o como línea en negrita
   sin `#`). Los niveles de encabezado que infiere un PDF no son confiables, así que el
   salto no espera solo al siguiente encabezado del mismo nivel: un índice termina en
   cualquier encabezado o en el primer párrafo de prosa, y una bibliografía cuando las
   líneas dejan de parecer citas. (La primera versión confiaba en los niveles y borró
   las páginas 3–33 de un informe; ver la prueba `test_toc_skip_ends_at_prose…`.)
   Tres o más párrafos seguidos con forma de cita, aunque no tengan encabezado, también
   se descartan.
3. **Ruido**: párrafos presentes en ≥ `BOILERPLATE_MIN_DOCS` documentos (texto
   institucional repetido, avisos), párrafos duplicados dentro del mismo documento,
   fragmentos que son casi solo números/símbolos, y bloques con forma de lista de
   referencias.
4. **Empaquetado** a ~`CHUNK_TARGET_TOKENS` (400):
   - un encabezado cierra el chunk en curso si ya tiene `CHUNK_MIN_TOKENS` (80), para que
     los chunks no mezclen secciones salvo que la anterior sea diminuta;
   - al cortar por tamaño dentro de una sección, el chunk siguiente arranca con las
     últimas oraciones completas del anterior (`CHUNK_OVERLAP_TOKENS`, 60);
   - un párrafo más largo que el objetivo se divide por oraciones (respetando
     abreviaturas como *et al.*, *Fig.*, *p. ej.*); las tablas por filas, repitiendo la
     fila de encabezado en cada pieza;
   - un chunk nunca cruza de un PDF a otro; un último chunk diminuto se fusiona con el
     anterior.
5. **Encabezado de contexto**: lo que se vectoriza (`embed_text`) es
   ```
   El sector cacao en Centroamérica: Estado de desarrollo en el año 2007
   Publicación · Cacao · 2015
   Sección: Resultados regionales > Las organizaciones de productores

   <texto del chunk>
   ```
   mientras que en Qdrant se guarda el texto sin encabezado (`text`) para mostrarlo y
   citarlo. Así un fragmento como "los rendimientos fueron bajos…" queda anclado a su
   documento y tema.
6. **Ids deterministas**: `UUIDv5(doc_id#índice)`, de modo que re-indexar sobrescribe.

Los tokens se estiman como `caracteres / 4` (`CHARS_PER_TOKEN`). `index` imprime
`chars_per_token_observed` con el conteo real de Ollama para recalibrarlo.

Salida: `.data/chunks.jsonl` (un registro por chunk, listo para inspeccionar con `jq`) y
`.data/manifest.json` (por documento: `doc_hash`, nº de chunks, si está incompleto).
`chunk` imprime además `removed`: cuántas secciones, párrafos y chunks descartó cada
regla, para notar enseguida si una regla empieza a comerse contenido.

## Etapa 3 — Embeddings e indexación (`index`)

`vectors/` (`embeddings.py`, `store.py`) · `pipeline/index.py`

- **Modelo**: `bge-m3` vía Ollama (`/api/embed`, lotes de `EMBED_BATCH`). Multilingüe
  (español e inglés en el mismo espacio: una pregunta en español encuentra informes en
  inglés), 1024 dimensiones, contexto de 8192 tokens, sin prefijos de consulta/pasaje.
  Corre local y gratis; el mismo modelo existe en Workers AI (`@cf/baai/bge-m3`) por si
  la consulta se lleva al sitio en Cloudflare (verifica antes que los vectores coincidan
  con los de Ollama, la cuantización puede diferir).
- **Colección** `paisaje_centinela`: vector nombrado `dense`, distancia coseno. Índices
  de payload: `doc_id`, `entry_id`, `source_type`, `categories`, `lang`, `authors`
  (keyword) y `year` (integer) para filtrar.
- **Payload por punto**: `doc_id`, `doc_hash`, `entry_id`, `source_type`, `title`, `url`,
  `year`, `published_at`, `authors`, `categories`, `section`, `page_start`, `page_end`,
  `file_url`, `file_name`, `chunk_index`, `chunk_count`, `tokens`, `lang`, `text`,
  `embed_model`.
- **Incremental**: `doc_hash` resume los `embed_text` de un documento y el modelo.
  En cada corrida, por documento:

  | Situación | Acción |
  |---|---|
  | mismo `doc_hash` en Qdrant | se omite (no se llama al modelo) |
  | nuevo o cambiado | embeddings → upsert → se borran los puntos de la versión anterior |
  | ya no existe en Contentful | se borran sus puntos (`--no-prune` lo evita) |
  | incompleto (falló un PDF) | se conserva lo ya indexado |
  | cambió el chunking o el modelo | cambia el hash → se re-vectoriza solo |

  El upsert va antes del borrado, así el documento nunca desaparece de la búsqueda.
  `--rebuild` recrea la colección desde cero.

## RAG (`search` / `ask`)

`rag/` (`retrieval.py`, `generation.py`)

1. Se vectoriza la pregunta con el mismo `bge-m3`.
2. Qdrant devuelve `k × 4` candidatos (filtros opcionales `--type`, `--year-from`) y se
   quedan los `RAG_TOP_K` (8) mejores con máximo `RAG_MAX_CHUNKS_PER_DOC` (3) por
   documento, para que un PDF largo no acapare el contexto.
3. Los fragmentos van a Claude como `<fuentes><fuente id="1" titulo=… tipo=… año=…
   seccion=… paginas=…>texto</fuente>…</fuentes>`, seguidos de la pregunta. El prompt de
   sistema pide responder solo con esas fuentes, citar `[n]`, decir cuándo no alcanzan,
   avisar si hay contradicciones y responder en el idioma de la pregunta.
4. La respuesta se transmite por streaming y al final se listan las fuentes con enlace
   (al PDF en la página exacta: `…pdf#page=12`).

Modelo: `claude-opus-5-5` (`RAG_CLAUDE_MODEL`), esfuerzo `RAG_CLAUDE_EFFORT=medium`. Las
peticiones usan *fallbacks* del lado del servidor (`fallbacks="default"`): si un
filtro de seguridad rechaza una consulta, la API la reintenta en el modelo de respaldo
recomendado en lugar de devolver el rechazo.

`search` hace solo la recuperación y no necesita clave de Anthropic: úsalo para evaluar
y ajustar el chunking.

## Números de la primera corrida (30 nov 2026)

| | |
|---|---|
| Documentos | 227 (13 artículos, 88 publicaciones, 3 presentaciones, 21 bases de datos, 101 investigadores, 1 página) |
| PDFs | 102 archivos, 3 205 páginas, 243 MB, 0 errores; extracción inicial ≈ 9,5 min en un Mac M-series (luego, caché) |
| Chunks | 5 295 (97 % de publicaciones) de 148 documentos; mediana 307 tokens, máximo 664 |
| Descartado | 66 bibliografías, 54 índices, 889 párrafos de cita sin encabezado, 320 párrafos duplicados, 47 copias de 7 párrafos repetidos, 69 chunks casi solo numéricos (≈ 105 000 tokens de bibliografía e índices, 6,7 %) |
| Embeddings | 1,78 M tokens reales (≈ 3,86 caracteres/token); ≈ 14 min con Ollama en GPU Apple; re-indexar sin cambios: 2 s |
| Idiomas | ≈ 74 % español, 26 % inglés |
| Texto repetido descartado | 7 párrafos presentes en ≥ 5 documentos |

## Comandos

```bash
uv run centinela-rag extract [--only publicacion articulo ...] [--ocr]
uv run centinela-rag chunk
uv run centinela-rag index [--rebuild] [--no-prune]
uv run centinela-rag ingest [--only ...] [--rebuild]       # las tres etapas
uv run centinela-rag search "pregunta" [-k 8] [--type publicacion] [--year-from 2018] [-v]
uv run centinela-rag ask "pregunta" [-k 8] [--type ...] [--year-from ...]
uv run centinela-rag stats
uv run --group dev pytest                                  # pruebas unitarias
```

`extract --only` reemplaza solo esos tipos en `documents.jsonl` y conserva el resto, así
que el `index` siguiente no borra lo que no se volvió a extraer.

## Configuración

Todas por variable de entorno (ver `.env.example`):

| Variable | Default | Para qué |
|---|---|---|
| `SPACE_ID`, `CDA_TOKEN` | del `.env` del sitio | Contentful |
| `SITE_URL` | vacío | prefijo para enlaces absolutos en las citas |
| `QDRANT_URL`, `QDRANT_API_KEY`, `QDRANT_COLLECTION` | `http://localhost:6333`, –, `paisaje_centinela` | Qdrant local o Qdrant Cloud |
| `OLLAMA_URL`, `EMBED_MODEL`, `EMBED_BATCH` | `http://localhost:11434`, `bge-m3`, `32` | embeddings |
| `CHUNK_TARGET_TOKENS`, `CHUNK_OVERLAP_TOKENS`, `CHUNK_MIN_TOKENS` | `400`, `60`, `80` | tamaño de chunk |
| `BOILERPLATE_MIN_DOCS` | `5` | umbral de texto repetido |
| `RAG_TOP_K`, `RAG_MAX_CHUNKS_PER_DOC` | `8`, `3` | recuperación |
| `RAG_CLAUDE_MODEL`, `RAG_CLAUDE_EFFORT`, `ANTHROPIC_API_KEY` | `claude-opus-5-5`, `medium`, – | generación |

Si cambias `EMBED_MODEL` por uno de otra dimensión, usa otra `QDRANT_COLLECTION` o
`index --rebuild`.

## Mantenimiento

- **Contenido nuevo en Contentful**: `uv run centinela-rag ingest`. Solo se descargan
  PDFs nuevos y solo se vectorizan documentos que cambiaron.
- **Cambias la limpieza o la extracción de PDFs**: sube `EXTRACTOR_VERSION` en `sources/pdf.py`.
- **Cambias el chunking**: `chunk` + `index`; el hash detecta los cambios.
- **Inspeccionar**: `jq -c 'select(.doc_id|startswith("publicacion")) | {title, section, page_start, tokens}' .data/chunks.jsonl | head`
  y el dashboard de Qdrant en http://localhost:6333/dashboard.

## Mejoras posibles

- Búsqueda híbrida: sumar un vector disperso (BM25 o el modo *sparse* de bge-m3) a la
  colección y fusionar con RRF; ayuda con nombres propios y siglas (Waslala, NAMA, PCC).
- Re-ranking de los candidatos con un cross-encoder (p. ej. `bge-reranker-v2-m3`).
- Resumen de hojas de cálculo (nombres de hojas y columnas) para las bases de datos.
- Endpoint `/api/ask` en el sitio (Workers + Workers AI `bge-m3` + Qdrant Cloud).

## Nota de licencia

PyMuPDF / PyMuPDF4LLM se distribuyen bajo AGPL-3.0 (o licencia comercial de Artifex).
Aquí se usan solo en un script de ingesta que no se distribuye ni se sirve en el sitio;
revisa la licencia si eso cambia.
