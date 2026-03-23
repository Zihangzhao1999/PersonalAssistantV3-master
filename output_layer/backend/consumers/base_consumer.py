from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from typing import Callable

from common.bus import get_bus
from common.config import load_output_layer_settings


@dataclass
class BaseOutputConsumer:
    channel: str

    def __post_init__(self):
        self.bus = get_bus()
        self.last_id = 0
        self.settings = load_output_layer_settings()
        self._redis_client = None
        try:
            if self.settings.redis_url:
                import redis

                self._redis_client = redis.Redis.from_url(self.settings.redis_url, decode_responses=True)
        except Exception:
            self._redis_client = None

    def consume_available(self) -> list[dict]:
        messages = self.bus.channel_history(self.channel, self.last_id)
        if messages:
            self.last_id = messages[-1][0]
        return [payload for _, payload in messages]

    def listen_forever(self, handler: Callable[[dict], None], stop_event: threading.Event) -> None:
        if self._redis_client is not None:
            pubsub = self._redis_client.pubsub(ignore_subscribe_messages=True)
            pubsub.subscribe(self.channel)
            try:
                while not stop_event.is_set():
                    message = pubsub.get_message(timeout=1.0)
                    if not message or message.get("type") != "message":
                        continue
                    raw = message.get("data")
                    if raw is None:
                        continue
                    if isinstance(raw, bytes):
                        raw = raw.decode("utf-8")
                    payload = json.loads(raw) if isinstance(raw, str) else raw
                    handler(payload)
            finally:
                pubsub.close()
            return

        self.bus.subscribe(self.channel, handler)
        while not stop_event.wait(0.2):
            continue
