from centinela_rag.chunking import (
    ChunkParams,
    approx_tokens,
    chunk_document,
    detect_lang,
    find_boilerplate,
    split_long,
    split_sentences,
)
from centinela_rag.models import Block, Document

LOREM = (
    "El cacao se cultiva bajo sombra de árboles maderables y frutales en fincas pequeñas. "
    "Los productores combinan musáceas, cítricos y especies forestales para diversificar ingresos. "
)


def para(i: int, n: int = 6) -> str:
    """Párrafo distinto por índice (el chunker descarta párrafos repetidos)."""
    return " ".join(f"Parcela {i}-{j}: {LOREM.strip()}" for j in range(n))


def make_doc(blocks, **kw):
    return Document(
        doc_id=kw.get("doc_id", "publicacion:x"),
        entry_id="x",
        source_type="publicacion",
        title="Cacao en Centroamérica",
        url="/recursos/publicaciones/x",
        blocks=blocks,
        year=2015,
    )


# -- lang -------------------------------------------------------------------------------------
def test_detect_lang():
    assert detect_lang(LOREM) == "es"
    assert detect_lang("The farmers of the region plant trees on their farms and in the pastures.") == "en"
    assert detect_lang("123 456") is None


# -- chunking -----------------------------------------------------------------------------------
def test_split_sentences_keeps_abbreviations():
    s = split_sentences("Según Somarriba et al. 2016 el cacao crece. Fig. 2 lo muestra. Fin.")
    assert s[0].startswith("Según Somarriba et al. 2016")
    assert len(s) == 3


def test_split_long_table_repeats_header():
    header = "| Especie | Densidad |\n|---|---|"
    rows = "\n".join(f"| Especie número {i} con nombre largo | {i * 10} árboles |" for i in range(80))
    pieces = split_long(f"{header}\n{rows}", target=100)
    assert len(pieces) > 1
    assert all(p.startswith(header) for p in pieces)


def test_chunks_respect_target_and_sections():
    text = "\n\n".join(
        ["# Resultados", *(para(i, 2) for i in range(5)), "## Discusión", para(5, 2), para(6, 2)]
    )
    chunks = chunk_document(make_doc([Block(text=text, page=1)]), ChunkParams(200, 40, 50))
    assert len(chunks) >= 3
    assert all(c.tokens <= 200 + 40 + 5 for c in chunks)
    assert chunks[0].section == "Resultados"
    assert chunks[-1].section == "Resultados > Discusión"
    # el texto vectorizado lleva título y sección, el texto citado no
    assert chunks[0].embed_text.startswith("Cacao en Centroamérica\nPublicación · 2015")
    assert not chunks[0].text.startswith("Cacao en Centroamérica")
    # sin overlap entre secciones distintas
    assert not chunks[-1].text.startswith(chunks[-2].text[-60:])


def test_overlap_within_section():
    sentences = [f"Oración número {i} sobre el manejo de sombra en cacaotales." for i in range(60)]
    chunks = chunk_document(
        make_doc([Block(text="\n\n".join(sentences), page=1)]), ChunkParams(120, 30, 20)
    )
    assert len(chunks) > 2
    first_sentence_of_second = chunks[1].text.split(". ")[0]
    assert first_sentence_of_second in chunks[0].text


def test_references_section_is_dropped_and_pages_tracked():
    blocks = [
        Block(text="## Introducción\n\n" + LOREM * 3 + "Los resultados muestran que la", page=1),
        Block(text="producción aumentó en las fincas evaluadas.\n\n" + LOREM * 2, page=2),
        Block(
            text="## Bibliografía\n\nSomarriba, E. 2016. Cacao bajo sombra. CATIE.\n\n"
            "Cerda, R. 2014. Productividad. Turrialba.",
            page=3,
        ),
        Block(text="## Anexos\n\n" + para(9, 2), page=4),
    ]
    chunks = chunk_document(make_doc(blocks), ChunkParams(400, 40, 30))
    joined = " ".join(c.text for c in chunks)
    assert "Somarriba, E. 2016" not in joined
    assert "la producción aumentó" in joined  # párrafo unido a través del salto de página
    assert chunks[0].page_start == 1 and chunks[0].page_end == 2
    assert any(c.section == "Anexos" and c.page_start == 4 for c in chunks)


def test_boilerplate_and_ids_are_deterministic():
    blurb = "CATIE combina ciencia, educación de posgrado e innovación para mejorar el bienestar humano."
    docs = [make_doc([Block(text=f"{blurb}\n\n{LOREM} documento {i}")], doc_id=f"d:{i}") for i in range(5)]
    bp = find_boilerplate(docs, min_docs=5)
    chunks = chunk_document(docs[0], ChunkParams(), bp)
    assert all(blurb not in c.text for c in chunks)
    again = chunk_document(docs[0], ChunkParams(), bp)
    assert [c.chunk_id for c in chunks] == [c.chunk_id for c in again]


def test_approx_tokens():
    assert approx_tokens("a" * 400) == 100


def test_toc_skip_ends_at_prose_even_when_heading_levels_are_wrong():
    # El PDF marcó "Contenido" como H1 y los capítulos como H2: antes se perdía todo el cuerpo
    blocks = [
        Block(
            text="# Contenido\n\n|Introducción ........ 5|\n|Resultados ........ 12|\n\n"
            "## Introducción\n\n" + para(1, 2),
            page=1,
        ),
        Block(text="## Resultados\n\n" + para(2, 2), page=2),
    ]
    chunks = chunk_document(make_doc(blocks), ChunkParams(400, 40, 30))
    joined = " ".join(c.text for c in chunks)
    assert "Parcela 1-0" in joined and "Parcela 2-0" in joined
    assert "........" not in joined


def test_reference_skip_ends_when_prose_returns():
    blocks = [
        Block(text="## Discusión\n\n" + para(1, 2), page=1),
        Block(
            text="# Bibliografía\n\nSomarriba, E. 2016. Cacao bajo sombra. CATIE.\n\n"
            "ANACAFE, (1997). Importancia de la sombra en el cafetal.\n\n" + para(3, 2),
            page=2,
        ),
    ]
    chunks = chunk_document(make_doc(blocks), ChunkParams(400, 40, 30))
    joined = " ".join(c.text for c in chunks)
    assert "Somarriba, E. 2016" not in joined and "ANACAFE" not in joined
    assert "Parcela 3-0" in joined


def test_unheaded_reference_runs_are_dropped_but_single_citations_stay():
    refs = "\n\n".join(
        f"- Autor{i} L, Otro A, Somarriba E (20{10 + i}) Título del trabajo {i}. Turrialba: CATIE. {i}0 p."
        for i in range(4)
    )
    blocks = [
        Block(
            text=para(1, 2) + "\n\nFAO (2010) estima que la cobertura arbórea aumentó en la región.\n\n"
            + para(3, 2) + "\n\n" + refs,
            page=1,
        ),
        Block(text="## Anexos\n\n" + para(2, 2), page=2),
    ]
    chunks = chunk_document(make_doc(blocks), ChunkParams(400, 40, 30))
    joined = " ".join(c.text for c in chunks)
    assert "FAO (2010) estima" in joined
    assert "Autor0 L" not in joined and "Autor3 L" not in joined
    assert "Parcela 2-0" in joined
