import asyncio

import pytest

from app.rag.services.cache_backend import CacheKey, LocalCacheBackend, cache_key


@pytest.mark.asyncio
async def test_l1_l2_cache_round_trip_and_expiry(tmp_path):
    backend = LocalCacheBackend(
        cache_dir=tmp_path,
        max_entries=4,
        ttl_seconds=0.01,
    )
    key = cache_key(
        request_kind="search",
        normalized_input="docker",
        permission_signature="dept:it",
        index_version="v1",
        model_fingerprint="model-a",
    )
    await backend.put(key, {"answer": "ok"})
    assert await backend.get(key) == {"answer": "ok"}
    await asyncio.sleep(0.02)
    assert await backend.get(key) is None
    await backend.close()


def test_cache_key_isolated_by_permission_and_index():
    common = dict(
        request_kind="search",
        normalized_input="docker",
        model_fingerprint="model-a",
    )
    assert cache_key(**common, permission_signature="dept:it", index_version="v1") != cache_key(
        **common, permission_signature="dept:finance", index_version="v1"
    )
    assert cache_key(**common, permission_signature="dept:it", index_version="v1") != cache_key(
        **common, permission_signature="dept:it", index_version="v2"
    )


def test_cache_key_does_not_expose_raw_token():
    key = cache_key(
        request_kind="search",
        normalized_input="docker",
        permission_signature="Bearer secret-token",
        index_version="v1",
        model_fingerprint="model-a",
    )
    assert "secret-token" not in key

