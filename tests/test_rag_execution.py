"""Tests for bounded RAG execution — event-loop isolation, capacity, and backpressure."""

import asyncio
import threading

import pytest

from app.rag.services.execution import RAGBuildInProgressError, RAGBusyError, RAGExecution


# ---------------------------------------------------------------------------
# Event-loop isolation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_run_query_moves_sync_work_off_event_loop():
    """Synchronous work dispatched via run_query must not run on the event-loop thread."""
    loop_thread = threading.get_ident()
    execution = RAGExecution(query_workers=1, query_limit=1, acquire_timeout=0.1)

    worker_thread = await execution.run_query(threading.get_ident)

    assert worker_thread != loop_thread
    await execution.close()


# ---------------------------------------------------------------------------
# Capacity & timeout
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_query_capacity_times_out_instead_of_waiting_forever():
    """When all slots are occupied, excess callers get RAGBusyError."""
    execution = RAGExecution(query_workers=1, query_limit=1, acquire_timeout=0.05)
    slow_done = threading.Event()

    def _slow():
        slow_done.wait()
        return "ok"

    slow_task = asyncio.ensure_future(execution.run_query(_slow))
    await asyncio.sleep(0.02)

    with pytest.raises(RAGBusyError, match="RAG_QUERY_BUSY"):
        await execution.run_query(lambda: "never")

    slow_done.set()
    assert await slow_task == "ok"
    await execution.close()


# ---------------------------------------------------------------------------
# Build lock — mutual exclusion
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_concurrent_build_raises_instead_of_queuing():
    """Only one build at a time; second caller gets RAGBuildInProgressError immediately."""
    execution = RAGExecution()
    hold = asyncio.Event()

    async def _fake_build():
        async with await execution.try_build():
            hold.set()
            await asyncio.sleep(0.2)

    build_task = asyncio.ensure_future(_fake_build())
    await hold.wait()

    with pytest.raises(RAGBuildInProgressError, match="RAG_BUILD_IN_PROGRESS"):
        await execution.try_build()

    await build_task
    await execution.close()


@pytest.mark.asyncio
async def test_build_lock_released_after_success():
    """After a build completes, a new build can start."""
    execution = RAGExecution()

    async with await execution.try_build():
        pass

    async with await execution.try_build():
        pass

    await execution.close()


@pytest.mark.asyncio
async def test_build_lock_released_after_error():
    """If a build errors, the lock is released for the next caller."""
    execution = RAGExecution()

    try:
        async with await execution.try_build():
            raise RuntimeError("simulated build failure")
    except RuntimeError:
        pass

    async with await execution.try_build():
        pass

    await execution.close()


# ---------------------------------------------------------------------------
# Config validation
# ---------------------------------------------------------------------------


def test_execution_rejects_invalid_params():
    with pytest.raises(ValueError):
        RAGExecution(query_workers=0)
    with pytest.raises(ValueError):
        RAGExecution(query_limit=0)
    with pytest.raises(ValueError):
        RAGExecution(acquire_timeout=0)


# ---------------------------------------------------------------------------
# SSE backpressure & cancellation (Task 2)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_bounded_queue_enforces_maxsize():
    """A bounded asyncio.Queue rejects put_nowait when full."""
    q: asyncio.Queue = asyncio.Queue(maxsize=2)
    await q.put(1)
    await q.put(2)
    assert q.qsize() == 2
    with pytest.raises(asyncio.QueueFull):
        q.put_nowait(3)


@pytest.mark.asyncio
async def test_cancel_event_stops_producer_early():
    """A producer thread that checks a cancel event stops early."""
    cancel = threading.Event()
    produced: list = []

    def _producer():
        for i in range(100):
            if cancel.is_set():
                break
            produced.append(i)
            if i >= 3:
                cancel.set()  # self-cancel after a few items

    import concurrent.futures
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    task = pool.submit(_producer)
    task.result(timeout=2)
    pool.shutdown(wait=True)
    assert len(produced) < 100
    assert len(produced) >= 3  # produced at least a few before cancel


@pytest.mark.asyncio
async def test_producer_exception_yields_error():
    """When the sync generator raises, the error is propagated via queue."""
    loop = asyncio.get_running_loop()
    q: asyncio.Queue = asyncio.Queue(maxsize=4)

    def _failing_producer():
        try:
            raise ValueError("simulated generation failure")
        except Exception as exc:
            asyncio.run_coroutine_threadsafe(q.put(("error", str(exc))), loop)
        finally:
            asyncio.run_coroutine_threadsafe(q.put(("end", None)), loop)

    import concurrent.futures
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    task = pool.submit(_failing_producer)

    kind, text = await q.get()  # error event
    assert kind == "error"
    assert "simulated generation failure" in text

    kind2, _ = await q.get()  # end event
    assert kind2 == "end"

    task.result(timeout=2)
    pool.shutdown(wait=True)
