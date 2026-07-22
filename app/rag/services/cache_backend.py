"""Version-aware bounded TTL/LRU answer cache — protocol + local implementation."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Protocol

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CacheKey:
    """Composite key isolating answers by query, permissions, and index version."""
    query: str
    permission_signature: str
    index_version: str
    generation_config_hash: str


class CacheBackend(Protocol):
    """Async cache interface — swap implementations without changing callers."""
    async def get(self, key: CacheKey, query: str) -> str | None: ...
    async def put(self, key: CacheKey, query: str, answer: str) -> None: ...
    async def clear(self) -> None: ...


class LocalBoundedCache:
    """In-process LRU cache with TTL, bounded entries, and permission-isolated keys."""

    def __init__(self, max_entries: int = 512, ttl_seconds: float = 1800.0):
        if max_entries < 1:
            raise ValueError("max_entries must be >= 1")
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be > 0")
        self._max_entries = max_entries
        self._ttl = ttl_seconds
        self._store: OrderedDict[CacheKey, tuple[float, str]] = OrderedDict()
        self._lock = asyncio.Lock()

    async def get(self, key: CacheKey, query: str) -> str | None:
        async with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            ts, answer = entry
            if time.monotonic() - ts > self._ttl:
                del self._store[key]
                return None
            self._store.move_to_end(key)
            return answer

    async def put(self, key: CacheKey, query: str, answer: str) -> None:
        async with self._lock:
            if key in self._store:
                self._store.move_to_end(key)
            self._store[key] = (time.monotonic(), answer)
            while len(self._store) > self._max_entries:
                self._store.popitem(last=False)

    async def clear(self) -> None:
        async with self._lock:
            self._store.clear()

    @property
    def size(self) -> int:
        return len(self._store)
