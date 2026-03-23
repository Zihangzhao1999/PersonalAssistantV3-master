from __future__ import annotations

from common.bus import get_bus
from common.models import OrganizationalEvent
from perception_layer.config.settings import get_perception_layer_config


class EventConsumer:
    def __init__(
        self,
        stream_name: str | None = None,
        group_name: str | None = None,
        consumer_name: str | None = None,
        batch_size: int | None = None,
        bus=None,
    ):
        settings = get_perception_layer_config().settings
        self.stream_name = stream_name or settings.input_stream
        self.group_name = group_name or settings.consumer_group
        self.consumer_name = consumer_name or settings.consumer_name
        self.batch_size = batch_size or settings.batch_size
        self.bus = bus or get_bus()
        self.bus.ensure_group(self.stream_name, self.group_name)

    def consume_batch(self, *, block_ms: int | None = None) -> list[tuple[int | str, OrganizationalEvent]]:
        messages = self.bus.read_group(
            self.stream_name,
            self.group_name,
            self.consumer_name,
            count=self.batch_size,
            block_ms=block_ms,
        )
        return [(message_id, OrganizationalEvent.from_dict(payload)) for message_id, payload in messages]

    def consume_available(self) -> list[OrganizationalEvent]:
        return [event for _, event in self.consume_batch(block_ms=0)]

    def ack(self, message_ids: list[int | str]) -> int:
        return self.bus.ack(self.stream_name, self.group_name, message_ids)
