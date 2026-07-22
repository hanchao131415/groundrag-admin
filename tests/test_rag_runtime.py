import asyncio
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.rag.services.rag_runtime import RAGRuntime
from app.rag.services.index_manifest import IndexManifest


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
