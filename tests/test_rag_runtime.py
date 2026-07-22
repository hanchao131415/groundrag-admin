import asyncio
import logging
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.documents import Document

from app.rag.modules.retrieval_optimization import RetrievalCandidate
from app.rag.services.rag_runtime import RAGRuntime
from app.rag.services.index_manifest import IndexManifest
from app.rag.services.cache_backend import LocalCacheBackend


@pytest.mark.asyncio
async def test_initialize_is_single_flight_and_publishes_phases(monkeypatch):
    runtime = RAGRuntime()
    phases = []

    def fake_initialize_sync():
        phases.append(runtime.status.phase)

    monkeypatch.setattr(runtime, "_initialize_sync", fake_initialize_sync)
    first, second = await asyncio.gather(runtime.initialize(), runtime.initialize())

    assert first is None and second is None
    assert phases == ["initializing"]
    assert runtime.status.warmup_started_at
    assert runtime.status.warmup_finished_at


@pytest.mark.asyncio
async def test_initialize_does_not_block_health_coroutine(monkeypatch):
    runtime = RAGRuntime()
    started = threading.Event()
    release = threading.Event()

    def fake_initialize_sync():
        started.set()
        release.wait(timeout=1)

    monkeypatch.setattr(runtime, "_initialize_sync", fake_initialize_sync)
    task = asyncio.create_task(runtime.initialize())
    assert await asyncio.to_thread(started.wait, 0.2)
    await asyncio.wait_for(asyncio.sleep(0), timeout=0.2)
    release.set()
    await task


def _manifest() -> IndexManifest:
    return IndexManifest(
        schema_version=1,
        build_id="build-1",
        created_at="2026-07-22T08:00:00+00:00",
        corpus_hash="corpus",
        config_hash="config",
        embedding_model="model",
        vector_dimension=512,
        document_count=1,
        chunk_count=1,
        departments={},
        artifacts={"index.faiss": "hash"},
    )


@pytest.mark.asyncio
async def test_status_with_freshness_reports_pending_document_changes(monkeypatch):
    runtime = RAGRuntime()
    runtime._snapshot = SimpleNamespace(manifest=_manifest())
    runtime._document_change_summary = AsyncMock(return_value=(2, "2026-07-22T09:00:00+00:00"))
    monkeypatch.setattr("app.rag.services.rag_runtime._compute_config_hash", lambda config: "config")

    payload = await runtime.status_with_freshness()

    assert payload["index_freshness"] == "stale"
    assert payload["needs_rebuild"] is True
    assert payload["pending_document_changes"] == 2
    assert payload["latest_document_change_at"] == "2026-07-22T09:00:00+00:00"
    assert payload["last_indexed_at"] == _manifest().created_at
    assert payload["freshness_reasons"] == ["DOCUMENTS_CHANGED"]


@pytest.mark.asyncio
async def test_status_with_freshness_degrades_when_document_check_fails(monkeypatch):
    runtime = RAGRuntime()
    runtime._snapshot = SimpleNamespace(manifest=_manifest())
    runtime._document_change_summary = AsyncMock(side_effect=RuntimeError("db unavailable"))
    monkeypatch.setattr("app.rag.services.rag_runtime._compute_config_hash", lambda config: "config")

    payload = await runtime.status_with_freshness()

    assert payload["index_freshness"] == "stale"
    assert payload["freshness_reasons"] == ["FRESHNESS_CHECK_FAILED"]


def test_load_published_manifest_restores_current_version(tmp_path):
    runtime = RAGRuntime()
    runtime._config.index_save_path = str(tmp_path)
    version_dir = tmp_path / "versions" / "build-1"
    version_dir.mkdir(parents=True)
    artifact = version_dir / "index.faiss"
    artifact.write_bytes(b"index")
    manifest = IndexManifest.create(
        build_id="build-1",
        artifacts=[artifact],
        corpus_hash="corpus",
        config_hash="config",
    )
    manifest.write(version_dir)
    (tmp_path / "CURRENT").write_text("build-1", encoding="utf-8")

    loaded = runtime._load_published_manifest()

    assert loaded is not None
    assert loaded.build_id == "build-1"


def test_init_retrieval_restores_chunks_from_loaded_vectorstore(monkeypatch):
    runtime = RAGRuntime()
    first = SimpleNamespace(page_content="first", metadata={"department": "IT部"})
    second = SimpleNamespace(page_content="second", metadata={"department": "公共"})
    vectorstore = SimpleNamespace(
        index_to_docstore_id={0: "doc-2", 1: "doc-1"},
        docstore=SimpleNamespace(_dict={"doc-1": first, "doc-2": second}),
    )
    runtime._data_prep = SimpleNamespace(chunks=[])
    runtime._index = SimpleNamespace(
        vectorstore=vectorstore,
        build_department_indexes=lambda _store: {},
    )
    monkeypatch.setattr("app.rag.modules.reranker.Reranker", lambda **_kwargs: None)
    monkeypatch.setattr(
        runtime,
        "_create_retrieval",
        lambda _store, chunks, _dept_indexes, _path: SimpleNamespace(
            chunks=chunks,
            dept_indexes={},
            bm25_retriever=None,
            department_bm25={},
        ),
    )

    runtime._init_retrieval()

    assert runtime._data_prep.chunks == [second, first]
    assert runtime.status.chunk_count == 2


def test_init_index_loads_current_published_version(tmp_path, monkeypatch):
    version_dir = tmp_path / "versions" / "build-1"
    version_dir.mkdir(parents=True)
    (tmp_path / "CURRENT").write_text("build-1", encoding="utf-8")
    created = []

    class FakeIndex:
        def __init__(self, **kwargs):
            created.append(kwargs)

        def load_index(self):
            return None

    monkeypatch.setattr("app.rag.modules.index_construction.IndexConstructionModule", FakeIndex)
    runtime = RAGRuntime(config=SimpleNamespace(
        index_save_path=str(tmp_path),
        embedding_model="model",
        model_cache_dir=str(tmp_path / "models"),
        query_workers=1,
        query_concurrency=1,
        query_acquire_timeout=1,
    ))

    runtime._init_index()

    assert created[0]["index_save_path"] == str(version_dir)


@pytest.mark.asyncio
async def test_runtime_cache_lookup_and_store_use_backend_contract(tmp_path):
    runtime = RAGRuntime()
    runtime._cache = LocalCacheBackend(cache_dir=tmp_path, ttl_seconds=60)
    runtime._build_status.build_id = "build-1"

    await runtime.cache_store("服务器组成", "由 CPU、内存和存储组成", ["IT部"])

    assert await runtime.cache_lookup("服务器组成", ["IT部"]) == "由 CPU、内存和存储组成"
    assert await runtime.cache_lookup("服务器组成", ["财务部"]) is None
    await runtime._cache.close()
@pytest.mark.asyncio
async def test_retrieve_logs_bounded_request_and_completion(caplog):
    long_query = "问题" * 80
    document = Document(
        page_content="secret document body",
        metadata={"source": "IT部/manual.md", "department": "IT部"},
    )
    candidate = RetrievalCandidate(document=document, vector_score=0.91)

    class FakeRetrieval:
        def permission_aware_search_candidates(self, *_args, **_kwargs):
            return [candidate]

    runtime = RAGRuntime()
    retrieval = FakeRetrieval()
    runtime._index = SimpleNamespace(vectorstore=object())
    runtime._retrieval = retrieval
    runtime._snapshot = SimpleNamespace(retrieval=retrieval)
    caplog.set_level(logging.INFO, logger="app.rag.services.rag_runtime")
    try:
        result = await runtime.retrieve(long_query, department_ids=["IT部"], top_k=3)
    finally:
        await runtime._execution.close()

    assert result[0]["source"] == "IT部/manual.md"
    assert "rag_retrieval_started" in caplog.text
    assert "departments=IT部" in caplog.text
    assert "rag_retrieval_completed" in caplog.text
    assert "sources=IT部/manual.md@IT部" in caplog.text
    assert long_query not in caplog.text
    assert "secret document body" not in caplog.text


def test_trace_sources_are_bounded_and_safe():
    from app.rag.services.rag_runtime import _trace_sources

    docs = [
        {
            "content": "  secret\n  excerpt " * 40,
            "source": f"dept/file-{index}.md",
            "department": "IT部",
            "score": 0.9 - index / 100,
            "ignored": "metadata",
        }
        for index in range(7)
    ]

    sources = _trace_sources(docs)

    assert len(sources) == 5
    assert set(sources[0]) == {"source", "department", "score", "excerpt"}
    assert len(sources[0]["excerpt"]) <= 300
    assert "\n" not in sources[0]["excerpt"]
