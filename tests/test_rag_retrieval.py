"""Tests for unified retrieval pipeline — RetrievalCandidate, finalize_candidates."""

import logging

from langchain_core.documents import Document

from app.rag.modules.retrieval_optimization import (
    RetrievalOptimizationModule,
    RetrievalCandidate,
    finalize_candidates,
    _rrf_fuse_candidates,
    _mmr_deduplicate_candidates,
    _apply_threshold_candidates,
    _doc_key,
)


class _FakeVectorStore:
    def __init__(self, rows):
        self.rows = rows

    def similarity_search_with_score(self, _query, *, k):
        return self.rows[:k]


class _FakeBM25:
    def __init__(self, docs):
        self.docs = docs

    def invoke(self, _query):
        return self.docs


def _make_candidate_retrieval():
    it_doc = Document(
        page_content="private document body",
        metadata={"source": "IT部/manual.md", "chunk_index": 0, "department": "IT部"},
    )
    public_doc = Document(
        page_content="public document body",
        metadata={"source": "公共/notice.md", "chunk_index": 0, "department": "公共"},
    )
    retrieval = object.__new__(RetrievalOptimizationModule)
    retrieval.vector_search_k = 5
    retrieval.bm25_search_k = 5
    retrieval.rrf_k = 60
    retrieval.vector_score_threshold = 0.3
    retrieval.rerank_threshold = 0.3
    retrieval.reranker = None
    retrieval.vectorstore = _FakeVectorStore([(it_doc, 0.91), (public_doc, 0.82)])
    retrieval.bm25_retriever = _FakeBM25([public_doc, it_doc])
    retrieval.dept_indexes = {
        "IT部": _FakeVectorStore([(it_doc, 0.91)]),
        "公共": _FakeVectorStore([(public_doc, 0.82)]),
    }
    retrieval.chunks = [it_doc, public_doc]
    return retrieval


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


def test_hybrid_candidate_path_logs_stage_counts(caplog):
    retrieval = _make_candidate_retrieval()
    original_metadata = [dict(doc.metadata) for doc in retrieval.chunks]
    caplog.set_level(logging.INFO, logger="app.rag.modules.retrieval_optimization")

    result = retrieval._hybrid_search_candidates("服务器组成", top_k=3)

    assert "rag_retrieval_vector" in caplog.text
    assert "rag_retrieval_bm25" in caplog.text
    assert "rag_retrieval_fusion" in caplog.text
    assert "rag_retrieval_rerank" in caplog.text
    assert "rag_retrieval_final" in caplog.text
    assert "scope=*" in caplog.text
    assert "private document body" not in caplog.text
    assert [doc.metadata for doc in retrieval.chunks] == original_metadata
    assert result


def test_scoped_candidate_path_logs_scope_and_stage_counts(caplog, monkeypatch):
    retrieval = _make_candidate_retrieval()
    original_metadata = [dict(doc.metadata) for doc in retrieval.chunks]
    monkeypatch.setattr(
        "app.rag.modules.retrieval_optimization.BM25Retriever.from_documents",
        lambda docs, **_kwargs: _FakeBM25(docs),
    )
    caplog.set_level(logging.INFO, logger="app.rag.modules.retrieval_optimization")

    result = retrieval.permission_aware_search_candidates("服务器组成", ["IT部"], top_k=3)

    assert "scope=IT部,公共" in caplog.text
    assert "rag_retrieval_vector" in caplog.text
    assert "rag_retrieval_bm25" in caplog.text
    assert "rag_retrieval_fusion" in caplog.text
    assert "rag_retrieval_rerank" in caplog.text
    assert "enabled=false" in caplog.text
    assert "rag_retrieval_final" in caplog.text
    assert "private document body" not in caplog.text
    assert [doc.metadata for doc in retrieval.chunks] == original_metadata
    assert result
