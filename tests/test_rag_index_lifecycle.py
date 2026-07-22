"""Tests for manifest, atomic publish, rollback, and snapshot switching."""

from pathlib import Path
from unittest.mock import MagicMock
from types import SimpleNamespace

import pytest

from app.rag.services.index_manifest import IndexManifest, IndexValidationError
from app.rag.services.snapshot import RAGSnapshot, resolve_current_version
from app.rag.services.rag_runtime import RAGRuntime, _vector_dimension
from app.rag.services.execution import RAGExecution


# ---------------------------------------------------------------------------
# Manifest round-trip & validation
# ---------------------------------------------------------------------------


def _make_manifest(build_id: str = "b1", artifacts: dict | None = None) -> IndexManifest:
    return IndexManifest(
        schema_version=1,
        build_id=build_id,
        created_at="2026-07-21T10:00:00Z",
        corpus_hash="abc123",
        config_hash="cfg456",
        embedding_model="BAAI/bge-small-zh-v1.5",
        vector_dimension=512,
        document_count=10,
        chunk_count=50,
        departments={"IT": 20, "Finance": 30},
        artifacts=artifacts if artifacts is not None else {
            "index.faiss": "sha256-fake",
            "bm25.pkl": "sha256-fake2",
            "metadata.json": "sha256-fake3",
        },
    )


def test_manifest_round_trip(tmp_path: Path):
    """Manifest written to disk can be read back with same values."""
    # Create artifact files so validation passes.
    (tmp_path / "index.faiss").write_bytes(b"fakedata1")
    (tmp_path / "bm25.pkl").write_bytes(b"fakedata2")
    (tmp_path / "metadata.json").write_bytes(b"fakedata3")

    manifest = IndexManifest.create(
        build_id="b1",
        artifacts=[tmp_path / "index.faiss", tmp_path / "bm25.pkl", tmp_path / "metadata.json"],
        corpus_hash="abc123",
        config_hash="cfg456",
        embedding_model="BAAI/bge-small-zh-v1.5",
        vector_dimension=512,
        document_count=10,
        chunk_count=50,
        departments={"IT": 20, "Finance": 30},
    )
    manifest.write(tmp_path)

    loaded = IndexManifest.load_and_validate(tmp_path)
    assert loaded.build_id == manifest.build_id
    assert loaded.corpus_hash == manifest.corpus_hash
    assert loaded.chunk_count == manifest.chunk_count
    assert loaded.departments == manifest.departments


def test_manifest_rejects_modified_artifact(tmp_path: Path):
    """If an artifact file is modified after manifest creation, validation fails."""
    artifact = tmp_path / "index.faiss"
    artifact.write_bytes(b"original content")
    manifest = IndexManifest.create(
        build_id="b1",
        artifacts=[artifact],
        corpus_hash="abc",
        config_hash="cfg",
    )
    manifest.write(tmp_path)

    artifact.write_bytes(b"tampered content")

    with pytest.raises(IndexValidationError, match="ARTIFACT_HASH_MISMATCH"):
        IndexManifest.load_and_validate(tmp_path)


def test_manifest_rejects_missing_artifact(tmp_path: Path):
    """Validation fails if a declared artifact file does not exist."""
    # Create one artifact and write manifest referencing a nonexistent one.
    (tmp_path / "present.faiss").write_bytes(b"data")
    manifest = IndexManifest.create(
        build_id="b1",
        artifacts=[tmp_path / "present.faiss"],
        corpus_hash="abc",
        config_hash="cfg",
    )
    # Manually add a nonexistent artifact to the declaration.
    bad_artifacts = dict(manifest.artifacts)
    bad_artifacts["missing.pkl"] = "sha256-deadbeef"
    # Build a new manifest with the bad entry via low-level construction.
    bad_manifest = IndexManifest(
        schema_version=manifest.schema_version,
        build_id=manifest.build_id,
        created_at=manifest.created_at,
        corpus_hash=manifest.corpus_hash,
        config_hash=manifest.config_hash,
        embedding_model=manifest.embedding_model,
        vector_dimension=manifest.vector_dimension,
        document_count=manifest.document_count,
        chunk_count=manifest.chunk_count,
        departments=manifest.departments,
        artifacts=bad_artifacts,
    )
    bad_manifest.write(tmp_path)

    with pytest.raises(IndexValidationError, match="ARTIFACT_MISSING"):
        IndexManifest.load_and_validate(tmp_path)


def test_manifest_load_missing_file(tmp_path: Path):
    """Loading from a directory with no manifest.json raises FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        IndexManifest.load_and_validate(tmp_path)


def test_manifest_load_corrupt_json(tmp_path: Path):
    """Corrupt manifest.json raises IndexValidationError."""
    (tmp_path / "manifest.json").write_text("{not valid json}", encoding="utf-8")
    with pytest.raises(IndexValidationError, match="MANIFEST_PARSE_ERROR"):
        IndexManifest.load_and_validate(tmp_path)


def test_manifest_rejects_unsupported_schema(tmp_path: Path):
    manifest = _make_manifest(artifacts={})
    object.__setattr__(manifest, "schema_version", 99)
    manifest.write(tmp_path)

    with pytest.raises(IndexValidationError, match="UNSUPPORTED_SCHEMA_VERSION"):
        IndexManifest.load_and_validate(tmp_path)


def test_manifest_rejects_empty_artifact_set(tmp_path: Path):
    _make_manifest(artifacts={}).write(tmp_path)

    with pytest.raises(IndexValidationError, match="ARTIFACTS_EMPTY"):
        IndexManifest.load_and_validate(tmp_path)


def test_manifest_is_frozen():
    """IndexManifest dataclass is frozen — cannot modify fields after creation."""
    m = _make_manifest()
    with pytest.raises(Exception):
        m.build_id = "new-id"  # type: ignore[misc]


def test_vector_dimension_comes_from_built_faiss_index():
    vectorstore = SimpleNamespace(index=SimpleNamespace(d=384))
    assert _vector_dimension(vectorstore) == 384
    assert _vector_dimension(None) == 0


def test_manifest_create_computes_hashes(tmp_path: Path):
    """IndexManifest.create() computes SHA-256 for each artifact."""
    a1 = tmp_path / "idx.faiss"
    a1.write_bytes(b"content1")
    a2 = tmp_path / "bm25.pkl"
    a2.write_bytes(b"content2")

    manifest = IndexManifest.create(
        build_id="b2",
        artifacts=[a1, a2],
        corpus_hash="ch",
        config_hash="cfg",
    )
    assert manifest.artifacts["idx.faiss"] != manifest.artifacts["bm25.pkl"]
    assert len(manifest.artifacts["idx.faiss"]) == 64  # SHA-256 hex


# ---------------------------------------------------------------------------
# RAGSnapshot — frozen, version-aware
# ---------------------------------------------------------------------------


def test_snapshot_is_frozen():
    """RAGSnapshot cannot be mutated after creation."""
    snap = RAGSnapshot(
        version="v1",
        manifest=MagicMock(),
        vectorstore=MagicMock(),
        bm25_retriever=MagicMock(),
        department_vectorstores={},
        department_bm25={},
        chunks=(),
        reranker=None,
    )
    with pytest.raises(Exception):
        snap.version = "v2"  # type: ignore[misc]


def test_snapshot_department_maps_are_readonly():
    """Department mappings use MappingProxyType — cannot be mutated."""
    snap = RAGSnapshot(
        version="v1",
        manifest=MagicMock(),
        vectorstore=MagicMock(),
        bm25_retriever=MagicMock(),
        department_vectorstores={"IT": MagicMock()},
        department_bm25={"IT": MagicMock()},
        chunks=(MagicMock(),),
        reranker=None,
    )
    with pytest.raises(TypeError):
        snap.department_vectorstores["Finance"] = MagicMock()  # type: ignore[index]


def _fake_candidate(source: str, score: float = 0.9):
    """Build a minimal RetrievalCandidate-like object for test assertions."""
    from types import SimpleNamespace

    doc = SimpleNamespace(
        page_content=f"content-{source}",
        metadata={"source": source, "department": "IT部"},
        source=source,
    )
    return SimpleNamespace(document=doc, vector_score=score, rerank_score=None)


def test_captured_snapshot_keeps_old_retrieval_after_publish():
    """An in-flight query keeps the retrieval object captured with its snapshot."""
    runtime = object.__new__(RAGRuntime)
    v1_candidate = _fake_candidate("v1.md")
    v2_candidate = _fake_candidate("v2.md")
    old_retrieval = MagicMock()
    old_retrieval._hybrid_search_candidates.return_value = [v1_candidate]
    new_retrieval = MagicMock()
    new_retrieval._hybrid_search_candidates.return_value = [v2_candidate]
    old = RAGSnapshot(version="v1", manifest=MagicMock(), vectorstore=MagicMock(),
                      bm25_retriever=MagicMock(), retrieval=old_retrieval)
    new = RAGSnapshot(version="v2", manifest=MagicMock(), vectorstore=MagicMock(),
                      bm25_retriever=MagicMock(), retrieval=new_retrieval)
    runtime._snapshot = old

    captured = runtime.capture_snapshot()
    runtime._snapshot = new

    assert runtime._retrieve_sync(captured, "query", None, 3)[0].document.source == "v1.md"
    assert runtime._retrieve_sync(runtime.capture_snapshot(), "query", None, 3)[0].document.source == "v2.md"


def test_retrieve_sync_does_not_read_mutable_runtime_retrieval():
    runtime = object.__new__(RAGRuntime)
    v1 = _fake_candidate("snap.md")
    snapshot_retrieval = MagicMock()
    snapshot_retrieval._hybrid_search_candidates.return_value = [v1]
    runtime._retrieval = MagicMock(side_effect=AssertionError("mutable retrieval read"))
    snapshot = RAGSnapshot(version="v1", manifest=MagicMock(), vectorstore=MagicMock(),
                           bm25_retriever=MagicMock(), retrieval=snapshot_retrieval)

    assert runtime._retrieve_sync(snapshot, "query", None, 3)[0].document.source == "snap.md"


@pytest.mark.asyncio
async def test_failed_build_does_not_mutate_live_index_path_or_snapshot(tmp_path: Path):
    runtime = object.__new__(RAGRuntime)
    old_snapshot = MagicMock(version="v1")
    old_store = MagicMock(name="old-store")
    index = MagicMock()
    index.index_save_path = str(tmp_path / "live")
    index.vectorstore = old_store
    index.build_vector_index.side_effect = RuntimeError("embedding failed")
    data_prep = MagicMock()
    data_prep.chunk_documents.return_value = [MagicMock(page_content="chunk", metadata={})]
    runtime._config = SimpleNamespace(index_save_path=str(tmp_path), embedding_model="model")
    runtime._data_prep = data_prep
    runtime._index = index
    runtime._snapshot = old_snapshot
    runtime._build_status = SimpleNamespace()
    runtime._execution = RAGExecution(query_workers=1, query_limit=1, acquire_timeout=0.1)

    with pytest.raises(RuntimeError, match="embedding failed"):
        await runtime.build_index(force=True)

    assert index.index_save_path == str(tmp_path / "live")
    assert index.vectorstore is old_store
    assert runtime._snapshot is old_snapshot
    assert not (tmp_path / "CURRENT").exists()
    await runtime._execution.close()


# ---------------------------------------------------------------------------
# CURRENT version protocol
# ---------------------------------------------------------------------------


def test_resolve_current_version_reads_valid(tmp_path: Path):
    """resolve_current_version reads a valid CURRENT pointer file."""
    version_dir = tmp_path / "versions" / "abc123"
    version_dir.mkdir(parents=True)
    (tmp_path / "CURRENT").write_text("abc123", encoding="utf-8")

    result = resolve_current_version(tmp_path)
    assert result == version_dir


def test_resolve_current_version_rejects_path_traversal(tmp_path: Path):
    """CURRENT file with ../ is rejected as a security measure."""
    (tmp_path / "CURRENT").write_text("../etc/passwd", encoding="utf-8")

    with pytest.raises(ValueError, match="path traversal"):
        resolve_current_version(tmp_path)


def test_resolve_current_version_rejects_missing_dir(tmp_path: Path):
    """CURRENT pointing to a non-existent version directory raises ValueError."""
    (tmp_path / "CURRENT").write_text("nonexistent", encoding="utf-8")

    with pytest.raises(ValueError, match="does not exist"):
        resolve_current_version(tmp_path)


def test_resolve_current_version_missing_file(tmp_path: Path):
    """Missing CURRENT file raises FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        resolve_current_version(tmp_path)


def test_resolve_current_version_empty_file(tmp_path: Path):
    """Empty CURRENT file raises ValueError."""
    (tmp_path / "CURRENT").write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="empty"):
        resolve_current_version(tmp_path)
