from collections import OrderedDict
import hashlib
import logging
import os
import threading
import time

logger = logging.getLogger(__name__)


class TTLCache:
    """Thread-safe cache using Redis when available, with an in-memory TTL fallback."""

    def __init__(self, redis_url: str | None = None, max_memory_items: int = 512):
        self._max_memory_items = max_memory_items
        self._memory: OrderedDict[str, tuple[float, str]] = OrderedDict()
        self._lock = threading.Lock()
        self._redis = None
        self._redis_url = redis_url if redis_url is not None else os.getenv("REDIS_URL")
        self._init_redis()

    def _init_redis(self) -> None:
        if not self._redis_url:
            return
        try:
            import redis

            client = redis.Redis.from_url(
                self._redis_url,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            client.ping()
            self._redis = client
            logger.info("Connected to Redis cache")
        except Exception as exc:
            logger.warning(
                "Redis unavailable (%s); falling back to in-memory TTL cache",
                exc,
            )
            self._redis = None

    @staticmethod
    def build_key(namespace: str, raw_key: str) -> str:
        normalized = " ".join(raw_key.lower().strip().split())
        digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:24]
        return f"travelbuddy:{namespace}:{digest}"

    @property
    def backend_name(self) -> str:
        return "redis" if self._redis is not None else "memory"

    def is_healthy(self) -> bool:
        if self._redis is None:
            return True
        try:
            return bool(self._redis.ping())
        except Exception:
            return False

    def get(self, key: str) -> str | None:
        if self._redis is not None:
            try:
                value = self._redis.get(key)
                if value is not None:
                    return value
            except Exception as exc:
                logger.warning("Redis GET failed (%s); falling back to memory", exc)

        now = time.monotonic()
        with self._lock:
            entry = self._memory.get(key)
            if entry is None:
                return None
            expires_at, value = entry
            if now >= expires_at:
                self._memory.pop(key, None)
                return None
            self._memory.move_to_end(key)
            return value

    def set(self, key: str, value: str, ttl_seconds: int = 600) -> None:
        if ttl_seconds <= 0:
            return

        if self._redis is not None:
            try:
                self._redis.setex(key, ttl_seconds, value)
            except Exception as exc:
                logger.warning("Redis SETEX failed (%s); caching in memory", exc)

        expires_at = time.monotonic() + ttl_seconds
        with self._lock:
            self._memory[key] = (expires_at, value)
            self._memory.move_to_end(key)
            while len(self._memory) > self._max_memory_items:
                self._memory.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._memory.clear()


_cache_instance: TTLCache | None = None
_cache_lock = threading.Lock()


def get_cache() -> TTLCache:
    global _cache_instance
    if _cache_instance is None:
        with _cache_lock:
            if _cache_instance is None:
                _cache_instance = TTLCache()
    return _cache_instance
