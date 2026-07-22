"""Version-aware bounded TTL/LRU answer cache — protocol + local implementation."""

from __future__ import annotations

import asyncio
import hashlib
import json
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


def cache_key(
    *,
    request_kind: str,
    normalized_input: str,
    permission_signature: str,
    index_version: str,
    model_fingerprint: str,
) -> str:
    """Build an opaque cache key; permission data and tokens never appear raw on disk."""
    payload = {
        "kind": request_kind,
        "input": " ".join(normalized_input.split()).casefold(),
        "permission": permission_signature,
        "index": index_version,
        "model": model_fingerprint,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class LocalCacheBackend:
    """L1 bounded memory plus optional diskcache L2, with graceful degradation."""

    def __init__(self, cache_dir, max_entries: int = 512, ttl_seconds: float = 1800.0, size_limit: int = 0):
        self._l1 = LocalBoundedCache(max_entries=max_entries, ttl_seconds=ttl_seconds)
        self._ttl = ttl_seconds
        self._disk = None
        try:
            from diskcache import Cache

            self._disk = Cache(str(cache_dir), size_limit=size_limit or 2**30)
        except Exception as exc:  # pragma: no cover - environment-specific filesystem failures
            logger.warning("Persistent RAG cache unavailable: %s", exc)

    async def get(self, key: CacheKey | str) -> object | None:
        value = await self._l1.get(key if isinstance(key, CacheKey) else CacheKey(str(key), "", "", ""), "")
        if value is not None:
            return value
        if self._disk is None:
            return None
        value = await asyncio.to_thread(self._disk.get, str(key), default=None)
        if value is not None:
            await self._l1.put(key if isinstance(key, CacheKey) else CacheKey(str(key), "", "", ""), "", value)
        return value

    async def put(self, key: CacheKey | str, value: object) -> None:
        l1_key = key if isinstance(key, CacheKey) else CacheKey(str(key), "", "", "")
        await self._l1.put(l1_key, "", value)
        if self._disk is not None:
            await asyncio.to_thread(self._disk.set, str(key), value, self._ttl)

    async def delete(self, key: CacheKey | str) -> None:
        if self._disk is not None:
            await asyncio.to_thread(self._disk.delete, str(key))

    async def clear_namespace(self, prefix: str) -> None:
        if self._disk is not None:
            await asyncio.to_thread(self._clear_disk_prefix, prefix)

    def _clear_disk_prefix(self, prefix: str) -> None:
        for key in self._disk.iterkeys():
            if str(key).startswith(prefix):
                self._disk.delete(key)

    async def close(self) -> None:
        if self._disk is not None:
            await asyncio.to_thread(self._disk.close)
