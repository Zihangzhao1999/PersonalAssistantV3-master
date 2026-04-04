"""Top-level orchestration for consuming events and publishing perceived objects."""

from __future__ import annotations

from dataclasses import dataclass, field

from common.models import PerceivedObject

from perception_layer.config.settings import get_perception_layer_config
from perception_layer.pipeline.consumer import EventConsumer
from perception_layer.pipeline.processor import PerceptionProcessor
from perception_layer.pipeline.producer import PerceivedObjectProducer


@dataclass
class PerceptionLayerService:
    """Run the perception pipeline over all currently available organizational events."""
    consumer: EventConsumer = field(default_factory=EventConsumer)
    processor: PerceptionProcessor = field(default_factory=PerceptionProcessor)
    producer: PerceivedObjectProducer = field(default_factory=PerceivedObjectProducer)
    stream_block_ms: int = field(default_factory=lambda: get_perception_layer_config().settings.stream_block_ms)

    def _process_batch(self, consumed_batch: list[tuple[int | str, object]]) -> list[PerceivedObject]:
        outputs: list[PerceivedObject] = []
        ack_ids: list[int | str] = []
        for message_id, event in consumed_batch:
            perceived = self.processor.process(event)
            self.producer.publish(perceived)
            outputs.append(perceived)
            ack_ids.append(message_id)
        if ack_ids:
            self.consumer.ack(ack_ids)
        return outputs

    def process_available(self) -> list[PerceivedObject]:
        """Consume queued events, transform them, and publish perceived objects downstream."""
        outputs: list[PerceivedObject] = []
        while True:
            batch = self.consumer.consume_batch(block_ms=0)
            if not batch:
                return outputs
            outputs.extend(self._process_batch(batch))

    def process_forever(self) -> None:
        """Continuously block on the input stream and publish perceived objects downstream."""
        while True:
            batch = self.consumer.consume_batch(block_ms=self.stream_block_ms)
            if not batch:
                continue
            self._process_batch(batch)
