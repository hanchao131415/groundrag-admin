"""Bounded execution primitives for synchronous RAG workloads."""

from __future__ import annotations

import asyncio
import functools
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable


class RAGBusyError(RuntimeError):
    """Query capacity is exhausted."""


class RAGBuildInProgressError(RuntimeError):
    """Another index build is already running."""


class RAGExecution:
    """Own bounded query workers and a fail-fast single build lock."""

    def __init__(self, query_workers: int = 2, query_limit: int = 2, acquire_timeout: float = 2.0):
        if query_workers < 1 or query_limit < 1 or acquire_timeout <= 0:
            raise ValueError("RAG execution limits must be positive")
        self._pool = ThreadPoolExecutor(max_workers=query_workers, thread_name_prefix="rag-query")
        self._slots = asyncio.Semaphore(query_limit)
        self._build_lock = asyncio.Lock()
        self._acquire_timeout = acquire_timeout

    async def run_query(self, func: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Any:
        """Run blocking work off the event-loop with bounded capacity."""
        try:
            await asyncio.wait_for(self._slots.acquire(), timeout=self._acquire_timeout)
        except TimeoutError as exc:
            raise RAGBusyError("RAG_QUERY_BUSY") from exc
        try:
            loop = asyncio.get_running_loop()
            call = functools.partial(func, *args, **kwargs)
            return await loop.run_in_executor(self._pool, call)
        finally:
            self._slots.release()

    async def try_build(self):
        """Acquire the single build slot or fail immediately."""
        if self._build_lock.locked():
            raise RAGBuildInProgressError("RAG_BUILD_IN_PROGRESS")
        await self._build_lock.acquire()
        return _BuildLease(self._build_lock)

    async def close(self) -> None:
        self._pool.shutdown(wait=True, cancel_futures=True)


class _BuildLease:
    def __init__(self, lock: asyncio.Lock):
        self._lock = lock

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        self._lock.release()
