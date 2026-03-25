"""PerceivedObject consumer with Redis consumer-group semantics and bus fallback."""

from __future__ import annotations

import json
from typing import Any

from common.bus import get_bus
from common.config import load_memory_layer_settings
from common.constants import STREAM_PERCEIVED_OBJECTS
from common.models import PerceivedObject


class PerceivedObjectConsumer:
    """Read perceived objects from Redis Streams or the lightweight in-process bus."""
    def __init__(
        self,
        stream_name: str | None = None,
        *,
        group_name: str | None = None,
        consumer_name: str | None = None,
        batch_size: int | None = None,
        redis_client=None,
    ):
        settings = load_memory_layer_settings()
        self.stream_name = stream_name or settings.input_stream or STREAM_PERCEIVED_OBJECTS
        self.group_name = group_name or settings.consumer_group
        self.consumer_name = consumer_name or settings.consumer_name
        self.batch_size = batch_size or settings.batch_size
        self.bus = get_bus()
        self.last_id = 0
        self._pending_messages: list[PerceivedObject] = []
        self._pending_bus_last_id: int | None = None
        self._pending_redis_ids: list[str] = []
        self._redis = redis_client
        if self._redis is None and settings.input_redis_url:
            try:
                import redis

                self._redis = redis.Redis.from_url(settings.input_redis_url, decode_responses=True)
            except Exception:
                self._redis = None
        if self._redis is not None:
            self._ensure_consumer_group()

    def _ensure_consumer_group(self) -> None:
        """Create the Redis consumer group once and ignore the already-exists case."""
        try:
            self._redis.xgroup_create(self.stream_name, self.group_name, id="0-0", mkstream=True)
        except Exception as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    @staticmethod
    def _has_messages(rows: list[Any] | None) -> bool:
        """Treat empty xreadgroup wrappers as no data so new messages can still be read."""
        if not rows:
            return False
        for _, messages in rows:
            if messages:
                return True
        return False

    def _consume_from_redis(self, block_ms: int = 1000) -> list[PerceivedObject]:
        """Prefer pending messages first, then consume new entries from the Redis stream."""
        if self._pending_messages:
            return list(self._pending_messages)
        try:
            # First reclaim messages already assigned to this consumer before reading new ones.
            rows = self._redis.xreadgroup(
                groupname=self.group_name,
                consumername=self.consumer_name,
                streams={self.stream_name: "0"},
                count=self.batch_size,
                block=0,
            )
            if not self._has_messages(rows):
                rows = self._redis.xreadgroup(
                    groupname=self.group_name,
                    consumername=self.consumer_name,
                    streams={self.stream_name: ">"},
                    count=self.batch_size,
                    block=block_ms,
                )
        except Exception as exc:
            if "NOGROUP" not in str(exc):
                raise
            self._ensure_consumer_group()
            rows = self._redis.xreadgroup(
                groupname=self.group_name,
                consumername=self.consumer_name,
                streams={self.stream_name: ">"},
                count=self.batch_size,
                block=block_ms,
            )
        if not self._has_messages(rows):
            return []
        payloads: list[PerceivedObject] = []
        pending_ids: list[str] = []
        for _, messages in rows:
            for message_id, payload in messages:
                raw = payload.get("data", payload)
                if isinstance(raw, str):
                    raw = json.loads(raw)
                payloads.append(PerceivedObject.from_dict(raw))
                pending_ids.append(message_id)
        self._pending_messages = payloads
        self._pending_redis_ids = pending_ids
        return list(self._pending_messages)

    def _consume_from_bus(self) -> list[PerceivedObject]:
        """Mirror the Redis contract for local MVP runs that use the in-memory bus."""
        if self._pending_messages:
            return list(self._pending_messages)
        messages = self.bus.read(self.stream_name, self.last_id, limit=self.batch_size)
        if not messages:
            return []
        self._pending_bus_last_id = messages[-1][0]
        self._pending_messages = [PerceivedObject.from_dict(payload) for _, payload in messages]
        return list(self._pending_messages)

    def consume_available(self, *, block_ms: int = 1000) -> list[PerceivedObject]:
        """Read one batch from the configured transport without acknowledging it yet."""
        if self._redis is not None:
            return self._consume_from_redis(block_ms=block_ms)
        return self._consume_from_bus()

    @property
    def uses_redis(self) -> bool:
        return self._redis is not None

    def ack_consumed(self) -> None:
        """Acknowledge the last successfully persisted batch on the active transport."""
        if self._redis is not None and self._pending_redis_ids:
            self._redis.xack(self.stream_name, self.group_name, *self._pending_redis_ids)
            self._pending_redis_ids.clear()
        if self._pending_bus_last_id is not None:
            self.last_id = self._pending_bus_last_id
            self._pending_bus_last_id = None
        self._pending_messages = []

    def pending_count(self) -> int:
        return len(self._pending_messages)
