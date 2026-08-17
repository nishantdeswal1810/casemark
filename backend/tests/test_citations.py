from app.generation.citations import parse_markers, resolve_citations


def test_parse_markers_extracts_doc_page_chunk():
    text = "Alice signed on March 1 [doc:abc:p2:c001]. The fee is $36k [doc:xyz:p1:c-77]."
    markers = parse_markers(text)
    assert {m[1] for m in markers} == {"abc", "xyz"}
    assert all(m[2] for m in markers)


def test_resolve_citations_returns_known_chunks():
    text = "[doc:abc:p2:c001] supports this."
    idx = {
        "c001": {
            "text": "the supporting text",
            "metadata": {"doc_id": "abc", "page_no": 2, "low_conf": False},
            "doc_id": "abc",
        }
    }
    cits = resolve_citations(text, idx)
    assert len(cits) == 1
    assert cits[0].chunk_id == "c001"
    assert cits[0].page_no == 2
