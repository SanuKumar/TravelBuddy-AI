import time

from tools.cache import TTLCache


def test_memory_cache_set_and_get():
    cache = TTLCache(redis_url="")
    assert cache.backend_name == "memory"
    assert cache.is_healthy() is True

    key = TTLCache.build_key("test", "  Tokyo   Hotels ")
    assert key == TTLCache.build_key("test", "tokyo hotels")

    cache.set(key, "Grand Hyatt", ttl_seconds=30)
    assert cache.get(key) == "Grand Hyatt"


def test_memory_cache_expiration():
    cache = TTLCache(redis_url="")
    key = TTLCache.build_key("test", "expiring")

    cache.set(key, "ephemeral", ttl_seconds=1)
    assert cache.get(key) == "ephemeral"

    # Manually expire entry to keep test fast and deterministic
    cache._memory[key] = (time.monotonic() - 1.0, "ephemeral")
    assert cache.get(key) is None


def test_memory_cache_lru_eviction():
    cache = TTLCache(redis_url="", max_memory_items=2)
    cache.set("k1", "v1", ttl_seconds=60)
    cache.set("k2", "v2", ttl_seconds=60)
    assert cache.get("k1") == "v1"  # marks k1 as most recently used

    cache.set("k3", "v3", ttl_seconds=60)
    assert cache.get("k2") is None
    assert cache.get("k1") == "v1"
    assert cache.get("k3") == "v3"
