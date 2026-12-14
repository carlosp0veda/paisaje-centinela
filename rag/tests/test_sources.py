from centinela_rag.sources import richtext
from centinela_rag.sources.clean import clean_markdown


# -- richtext -----------------------------------------------------------------------------------
def test_richtext_headings_lists_and_embeds():
    doc = {
        "nodeType": "document",
        "content": [
            {"nodeType": "heading-2", "content": [{"nodeType": "text", "value": "Métodos"}]},
            {
                "nodeType": "paragraph",
                "content": [
                    {"nodeType": "text", "value": "Ver "},
                    {
                        "nodeType": "hyperlink",
                        "data": {"uri": "https://x"},
                        "content": [{"nodeType": "text", "value": "el protocolo"}],
                    },
                ],
            },
            {"nodeType": "embedded-asset-block", "data": {}, "content": []},
            {
                "nodeType": "unordered-list",
                "content": [
                    {"nodeType": "list-item", "content": [
                        {"nodeType": "paragraph", "content": [{"nodeType": "text", "value": "suelos"}]}
                    ]},
                    {"nodeType": "list-item", "content": [
                        {"nodeType": "paragraph", "content": [{"nodeType": "text", "value": "carbono"}]}
                    ]},
                ],
            },
        ],
    }
    assert richtext.to_markdown(doc) == "## Métodos\n\nVer el protocolo\n\n- suelos\n- carbono"


# -- clean --------------------------------------------------------------------------------------
def test_clean_markdown_strips_layout_noise():
    raw = (
        "## **Introducción** \n\n"
        "La intensi- ficación del uso del suelo y el análisis costo-beneficio.\n\n"
        "<!-- Start of picture text -->\nEje X<br>Eje Y<!-- End of picture text -->\n\n"
        "Densidad de 128 árboles ha<sup>-1</sup> en _Theobroma cacao_.\n\n"
        "Nombre:________________\n\n"
        "Contenido ........................ 12\n\n"
        "42\n"
    )
    out = clean_markdown(raw)
    assert "## Introducción" in out
    assert "intensificación" in out
    assert "costo-beneficio" in out  # compuestos intactos
    assert "Eje X" not in out
    assert "ha^-1" in out and "Theobroma cacao" in out and "_Theobroma" not in out
    assert "Nombre:___" in out
    assert "......" not in out
    assert "\n42" not in out
