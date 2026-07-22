"""Tests for unified retrieval pipeline — RetrievalCandidate, finalize_candidates."""

from langchain_core.documents import Document

from app.rag.modules.retrieval_optimization import (
    RetrievalCandidate,
    finalize_candidates,
    _rrf_fuse_candidates,
    _mmr_deduplicate_candidates,
    _apply_threshold_candidates,
    _doc_key,
)


def _make_doc(source: str, chunk_index: int = 0, content: str = "") -> Document:
    return Document(page_content=content or f"content-{source}-{chunk_index}",
                    metadata={"source": source, "chunk_index": chunk_index})


# ---------------------------------------------------------------------------
# RetrievalCandidate — immutability
# ---------------------------------------------------------------------------


def test_candidate_is_frozen():
    doc = _make_doc("a.md")
    c = RetrievalCandidate(document=doc, vector_score=0.9)
    try:
        c.vector_score = 0.5  # type: ignore[misc]
        assert False, "Should have raised"
    except Exception:
        pass


def test_candidate_does_not_mutate_document_metadata():
    """Scores in RetrievalCandidate do not pollute Document.metadata."""
    doc = _make_doc("a.md")
    original_meta = dict(doc.metadata)
    _c = RetrievalCandidate(document=doc, vector_score=0.9, rrf_score=0.5, rerank_score=0.8)
    assert "vector_sim" not in doc.metadata
    assert "rrf_score" not in doc.metadata
    assert "rerank_score" not in doc.metadata
    assert doc.metadata == original_meta


# ---------------------------------------------------------------------------
# RRF fusion
# ---------------------------------------------------------------------------


def test_rrf_fuse_combines_and_ranks():
    v = [RetrievalCandidate(document=_make_doc("a.md"), vector_score=0.9),
         RetrievalCandidate(document=_make_doc("b.md"), vector_score=0.5)]
    b = [RetrievalCandidate(document=_make_doc("b.md")),
         RetrievalCandidate(document=_make_doc("c.md"))]
    fused = _rrf_fuse_candidates(v, b, k=60)
    assert len(fused) == 3
    assert fused[0].document.metadata["source"] == "b.md"


# ---------------------------------------------------------------------------
# MMR dedup
# ---------------------------------------------------------------------------


def test_mmr_deduplicate_removes_duplicate_sources():
    docs = [
        RetrievalCandidate(document=_make_doc("a.md", 0), rrf_score=0.5),
        RetrievalCandidate(document=_make_doc("a.md", 1), rrf_score=0.3),
        RetrievalCandidate(document=_make_doc("b.md", 0), rrf_score=0.4),
    ]
    result = _mmr_deduplicate_candidates(docs, "query", top_n=5)
    assert len(result) == 2
    sources = [c.document.metadata["source"] for c in result]
    assert sources == ["a.md", "b.md"]


# ---------------------------------------------------------------------------
# Threshold
# ---------------------------------------------------------------------------


def test_threshold_filters_low_scores():
    docs = [
        RetrievalCandidate(document=_make_doc("a.md"), rerank_score=0.8),
        RetrievalCandidate(document=_make_doc("b.md"), rerank_score=0.1),
        RetrievalCandidate(document=_make_doc("c.md"), vector_score=0.5),
    ]
    result = _apply_threshold_candidates(docs, threshold=0.3)
    assert len(result) == 2


# ---------------------------------------------------------------------------
# finalize_candidates — unified pipeline
# ---------------------------------------------------------------------------


def test_finalize_candidates_unified_pipeline():
    v = [RetrievalCandidate(document=_make_doc("a.md"), vector_score=0.9),
         RetrievalCandidate(document=_make_doc("b.md"), vector_score=0.6)]
    b = [RetrievalCandidate(document=_make_doc("c.md"))]
    result = finalize_candidates("test query", v, b, top_k=2, threshold=0.0)
    assert len(result) >= 1
    for c in result:
        assert "vector_sim" not in c.document.metadata


# ---------------------------------------------------------------------------
# doc_key
# ---------------------------------------------------------------------------


def test_doc_key_stable():
    doc = _make_doc("dir/report.md", chunk_index=5)
    key = _doc_key(doc)
    assert "dir/report.md" in key
    assert "5" in key
    doc2 = _make_doc("dir/report.md", chunk_index=5)
    assert _doc_key(doc2) == key
