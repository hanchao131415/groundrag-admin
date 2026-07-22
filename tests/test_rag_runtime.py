import asyncio
import threading

import pytest

from app.rag.services.rag_runtime import RAGRuntime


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
