"""Service wrapper for the long-running memory writer workflow."""

from __future__ import annotations

from dataclasses import dataclass, field
import time

from common.models import PerceivedObject

from memory_layer.pipeline.consumer import PerceivedObjectConsumer
from memory_layer.pipeline.coordinator import StorageCoordinator


@dataclass
class MemoryWriterService:
    """Consume perceived objects, persist them, and acknowledge successful batches."""
    consumer: PerceivedObjectConsumer = field(default_factory=PerceivedObjectConsumer)
    coordinator: StorageCoordinator = field(default_factory=StorageCoordinator)

    def process_available(self, *, block_ms: int = 1000) -> list[PerceivedObject]:
        """Process one available batch and acknowledge only after storage succeeds."""
        perceived_objects = self.consumer.consume_available(block_ms=block_ms)
        if not perceived_objects:
            return []
        self.coordinator.process_batch(perceived_objects)
        self.consumer.ack_consumed()
        return perceived_objects

    def run_forever(self, *, block_ms: int = 1000, idle_sleep_seconds: float = 1.0) -> None:
        """Keep polling forever, sleeping only when the fallback in-memory bus is idle."""
        while True:
            perceived_objects = self.process_available(block_ms=block_ms)
            if not perceived_objects and self.consumer.pending_count() == 0 and not self.consumer.uses_redis:
                time.sleep(idle_sleep_seconds)
