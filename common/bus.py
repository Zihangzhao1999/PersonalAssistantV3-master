"""Shared stream and pub/sub abstraction used by all architecture layers."""

from __future__ import annotations

import json
import threading
from collections import defaultdict
from typing import Any, Callable

from common.config import load_runtime_settings


class InMemoryMessageBus:
    """Small message bus used for tests and local MVP execution."""

    def __init__(self):
        self._stream_messages: dict[str, list[tuple[int, dict[str, Any]]]] = defaultdict(list)
        self._channel_messages: dict[str, list[tuple[int, dict[str, Any]]]] = defaultdict(list)
        self._subscribers: dict[str, list[Callable[[dict[str, Any]], None]]] = defaultdict(list)
        self._consumer_groups: dict[tuple[str, str], int] = {}
        self._pending: dict[tuple[str, str], set[int]] = defaultdict(set)
        self._lock = threading.Lock()

    def append(self, stream: str, payload: dict[str, Any]) -> int:
        with self._lock:
            next_id = len(self._stream_messages[stream]) + 1
            self._stream_messages[stream].append((next_id, payload))
            return next_id

    def read(self, stream: str, last_id: int = 0, limit: int | None = None) -> list[tuple[int, dict[str, Any]]]:
        with self._lock:
            messages = [item for item in self._stream_messages[stream] if item[0] > last_id]
        return messages[:limit] if limit else messages

    def publish(self, channel: str, payload: dict[str, Any]) -> int:
        with self._lock:
            next_id = len(self._channel_messages[channel]) + 1
            self._channel_messages[channel].append((next_id, payload))
            subscribers = list(self._subscribers[channel])
        for callback in subscribers:
            callback(payload)
        return next_id

    def channel_history(self, channel: str, last_id: int = 0) -> list[tuple[int, dict[str, Any]]]:
        with self._lock:
            return [item for item in self._channel_messages[channel] if item[0] > last_id]

    def subscribe(self, channel: str, callback: Callable[[dict[str, Any]], None]) -> None:
        with self._lock:
            self._subscribers[channel].append(callback)

    def ensure_group(self, stream: str, group: str) -> None:
        with self._lock:
            self._consumer_groups.setdefault((stream, group), 0)

    def read_group(
        self,
        stream: str,
        group: str,
        consumer: str,
        *,
        count: int | None = None,
        block_ms: int | None = None,
    ) -> list[tuple[int, dict[str, Any]]]:
        del consumer, block_ms
        key = (stream, group)
        with self._lock:
            last_delivered = self._consumer_groups.setdefault(key, 0)
            messages = [item for item in self._stream_messages[stream] if item[0] > last_delivered]
            if count:
                messages = messages[:count]
            if messages:
                self._consumer_groups[key] = messages[-1][0]
                self._pending[key].update(message_id for message_id, _ in messages)
            return list(messages)

    def ack(self, stream: str, group: str, message_ids: list[int | str]) -> int:
        key = (stream, group)
        with self._lock:
            pending = self._pending[key]
            acked = 0
            for message_id in message_ids:
                int_id = int(str(message_id).split("-", 1)[0])
                if int_id in pending:
                    pending.remove(int_id)
                    acked += 1
            return acked

    def reset(self) -> None:
        with self._lock:
            self._stream_messages.clear()
            self._channel_messages.clear()
            self._subscribers.clear()
            self._consumer_groups.clear()
            self._pending.clear()


class RedisMessageBus:
    """Redis-backed bus with in-memory compatible semantics."""

    def __init__(self, redis_url: str):
        try:
            import redis
        except ImportError as exc:
            raise RuntimeError("redis dependency is not installed") from exc

        self._client = redis.Redis.from_url(redis_url, decode_responses=True)
        self._pubsub = None
        self._subscribers: dict[str, list[Callable[[dict[str, Any]], None]]] = defaultdict(list)

    def append(self, stream: str, payload: dict[str, Any]) -> int:
        message_id = self._client.xadd(stream, {"data": json.dumps(payload, ensure_ascii=False)})
        if isinstance(message_id, bytes):
            message_id = message_id.decode("utf-8")
        return self._stream_id_to_int(str(message_id))

    def read(self, stream: str, last_id: int = 0, limit: int | None = None) -> list[tuple[int, dict[str, Any]]]:
        min_id = "0-0" if last_id <= 0 else f"{last_id}-0"
        rows = self._client.xrange(stream, min=min_id)
        messages: list[tuple[int, dict[str, Any]]] = []
        for message_id, data in rows:
            int_id = self._stream_id_to_int(str(message_id))
            if int_id <= last_id:
                continue
            payload = data.get("data", "{}")
            messages.append((int_id, json.loads(payload)))
            if limit and len(messages) >= limit:
                break
        return messages

    def publish(self, channel: str, payload: dict[str, Any]) -> int:
        message_id = self.append(self._channel_stream_name(channel), payload)
        self._client.publish(channel, json.dumps(payload, ensure_ascii=False))
        for callback in list(self._subscribers[channel]):
            callback(payload)
        return message_id

    def channel_history(self, channel: str, last_id: int = 0) -> list[tuple[int, dict[str, Any]]]:
        return self.read(self._channel_stream_name(channel), last_id)

    def subscribe(self, channel: str, callback: Callable[[dict[str, Any]], None]) -> None:
        self._subscribers[channel].append(callback)

    def ensure_group(self, stream: str, group: str) -> None:
        try:
            self._client.xgroup_create(stream, group, id="0-0", mkstream=True)
        except Exception as exc:
            message = str(exc).upper()
            if "BUSYGROUP" not in message:
                raise

    def read_group(
        self,
        stream: str,
        group: str,
        consumer: str,
        *,
        count: int | None = None,
        block_ms: int | None = None,
    ) -> list[tuple[str, dict[str, Any]]]:
        self.ensure_group(stream, group)
        kwargs: dict[str, Any] = {
            "groupname": group,
            "consumername": consumer,
            "streams": {stream: ">"},
            "count": count,
        }
        if block_ms is not None and block_ms > 0:
            kwargs["block"] = block_ms
        rows = self._client.xreadgroup(
            **kwargs,
        )
        messages: list[tuple[str, dict[str, Any]]] = []
        for _, entries in rows or []:
            for message_id, data in entries:
                payload = data.get("data", "{}")
                messages.append((str(message_id), json.loads(payload)))
        return messages

    def ack(self, stream: str, group: str, message_ids: list[int | str]) -> int:
        if not message_ids:
            return 0
        ids = [str(message_id) if "-" in str(message_id) else f"{message_id}-0" for message_id in message_ids]
        return int(self._client.xack(stream, group, *ids))

    def reset(self) -> None:
        # Used only in tests/local runs. Best-effort cleanup for known prefixes.
        for key in self._client.scan_iter(match="stream:*"):
            self._client.delete(key)
        for key in self._client.scan_iter(match="pubsub:*"):
            self._client.delete(key)

    def _channel_stream_name(self, channel: str) -> str:
        return f"pubsub:{channel}"

    def _stream_id_to_int(self, value: str) -> int:
        head = value.split("-", 1)[0]
        try:
            return int(head)
        except ValueError:
            return 0


def _create_bus():
    """Prefer Redis for formal runs and transparently fall back for local development."""
    settings = load_runtime_settings()
    if settings.prefer_redis and settings.redis_url:
        try:
            return RedisMessageBus(settings.redis_url)
        except Exception:
            return InMemoryMessageBus()
    return InMemoryMessageBus()


_BUS = _create_bus()


def reset_bus(*, recreate: bool = True):
    """Reset the shared bus and optionally rebuild it from current env settings.

    Tests can change Redis-related environment variables within the same Python
    process. Recreating the singleton keeps later layers aligned with the
    transport implied by the current runtime configuration.
    """

    global _BUS
    try:
        _BUS.reset()
    except Exception:
        pass
    if recreate:
        _BUS = _create_bus()
    return _BUS


def get_bus():
    """Return the process-wide bus singleton used by the current runtime."""
    return _BUS
