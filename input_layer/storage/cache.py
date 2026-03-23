from __future__ import annotations

from dataclasses import dataclass, field

from memory_layer.storage.cache import Cache


@dataclass
class InputCache:
    backend: Cache = field(default_factory=Cache)

    def get(self, key: str):
        return self.backend.get(key)

    def set(self, key: str, value, ttl_seconds: int = 300) -> None:
        self.backend.set(key, value, ttl_seconds)

