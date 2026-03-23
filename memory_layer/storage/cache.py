from __future__ import annotations

import json
import time

from common.config import load_memory_layer_settings


class Cache:
    def __init__(self):
        self._values: dict[str, tuple[float, object]] = {}
        self._redis = None
        settings = load_memory_layer_settings()
        if settings.redis_url:
            try:
                import redis

                self._redis = redis.Redis.from_url(settings.redis_url, decode_responses=True)
                self._prefix = "memory_cache:"
                self._ttl = settings.cache_ttl_seconds
            except Exception:
                self._redis = None

    def set(self, key: str, value, ttl_seconds: int = 300) -> None:
        if self._redis is not None:
            self._redis.setex(self._prefix + key, ttl_seconds, json.dumps(value, ensure_ascii=False))
            return
        self._values[key] = (time.time() + ttl_seconds, value)

    def get(self, key: str):
        if self._redis is not None:
            payload = self._redis.get(self._prefix + key)
            return json.loads(payload) if payload else None
        item = self._values.get(key)
        if not item:
            return None
        expires_at, value = item
        if expires_at < time.time():
            self._values.pop(key, None)
            return None
        return value

    def clear_pattern(self, prefix: str) -> None:
        if self._redis is not None:
            cursor = "0"
            match = self._prefix + prefix.rstrip("*") + "*"
            while True:
                cursor, keys = self._redis.scan(cursor=cursor, match=match, count=100)
                if keys:
                    self._redis.delete(*keys)
                if cursor in {0, "0"}:
                    break
            return
        keys = [key for key in self._values if key.startswith(prefix.rstrip("*"))]
        for key in keys:
            self._values.pop(key, None)
