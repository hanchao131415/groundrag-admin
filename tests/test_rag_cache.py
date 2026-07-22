"""Tests for versioned bounded cache — TTL, LRU, permission isolation."""

import asyncio

import pytest

from app.rag.services.cache_backend import CacheKey, LocalBoundedCache


@pytest.mark.asyncio
async def test_cache_put_and_get():
    cache = LocalBoundedCache(max_entries=10, ttl_seconds=60)
    key = CacheKey("what is docker", "IT", "v1", "cfg1")
    assert await cache.get(key, "what is docker") is None
    await cache.put(key, "what is docker", "Docker is a container runtime")
    assert await cache.get(key, "what is docker") == "Docker is a container runtime"


@pytest.mark.asyncio
async def test_cache_ttl_expiry():
    cache = LocalBoundedCache(max_entries=10, ttl_seconds=0.01)
    key = CacheKey("q", "all", "v1", "c1")
    await cache.put(key, "q", "answer")
    await asyncio.sleep(0.02)
    assert await cache.get(key, "q") is None


@pytest.mark.asyncio
async def test_cache_lru_eviction():
    cache = LocalBoundedCache(max_entries=2, ttl_seconds=60)
    k1 = CacheKey("q1", "all", "v1", "c1")
    k2 = CacheKey("q2", "all", "v1", "c1")
    k3 = CacheKey("q3", "all", "v1", "c1")
    await cache.put(k1, "q1", "a1")
    await cache.put(k2, "q2", "a2")
    await cache.put(k3, "q3", "a3")
    assert cache.size == 2
    assert await cache.get(k1, "q1") is None  # evicted
    assert await cache.get(k2, "q2") == "a2"


@pytest.mark.asyncio
async def test_cache_permission_isolation():
    cache = LocalBoundedCache(max_entries=10, ttl_seconds=60)
    k_it = CacheKey("q", "IT", "v1", "c1")
    k_fin = CacheKey("q", "Finance", "v1", "c1")
    await cache.put(k_it, "q", "answer-for-IT")
    assert await cache.get(k_fin, "q") is None
    assert await cache.get(k_it, "q") == "answer-for-IT"


@pytest.mark.asyncio
async def test_cache_version_isolation():
    cache = LocalBoundedCache(max_entries=10, ttl_seconds=60)
    k_v1 = CacheKey("q", "all", "v1", "c1")
    k_v2 = CacheKey("q", "all", "v2", "c1")
    await cache.put(k_v1, "q", "answer-v1")
    assert await cache.get(k_v2, "q") is None


@pytest.mark.asyncio
async def test_cache_clear():
    cache = LocalBoundedCache(max_entries=10, ttl_seconds=60)
    key = CacheKey("q", "all", "v1", "c1")
    await cache.put(key, "q", "answer")
    await cache.clear()
    assert await cache.get(key, "q") is None
    assert cache.size == 0


def test_cache_rejects_invalid_params():
    with pytest.raises(ValueError):
        LocalBoundedCache(max_entries=0)
    with pytest.raises(ValueError):
        LocalBoundedCache(ttl_seconds=0)
