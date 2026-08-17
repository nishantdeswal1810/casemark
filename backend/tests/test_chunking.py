from app.chunking.hierarchical import chunk_pages


def test_chunks_preserve_provenance():
    pages = [
        (1, "ARTICLE I — DEFINITIONS\nThis is the first section text. " * 20, "pdf_text", False),
        (2, "ARTICLE II — TERMS\nThis is the second section text. " * 20, "tesseract", True),
    ]
    chunks = chunk_pages("doc-x", pages)
    assert chunks, "expected at least one chunk"
    section_paths = {c.section_path for c in chunks}
    assert any("ARTICLE I" in s for s in section_paths)
    assert any("ARTICLE II" in s for s in section_paths)
    # low_conf flag propagates from p2
    assert any(c.low_conf for c in chunks if c.page_no == 2)


def test_handles_empty_text():
    chunks = chunk_pages("doc-x", [(1, "", "pdf_text", False)])
    assert chunks == []
