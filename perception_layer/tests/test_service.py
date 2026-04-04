from __future__ import annotations

import unittest
from dataclasses import dataclass

from perception_layer.service import PerceptionLayerService


@dataclass
class _FakeConsumer:
    batches: list[list[tuple[int | str, object]]]
    acked: list[list[int | str]]

    def consume_batch(self, *, block_ms: int | None = None):
        if self.batches:
            return self.batches.pop(0)
        return []

    def ack(self, message_ids: list[int | str]) -> int:
        self.acked.append(message_ids)
        return len(message_ids)


@dataclass
class _FakeProcessor:
    seen: list[object]

    def process(self, event):
        self.seen.append(event)
        return {"event": event}


@dataclass
class _FakeProducer:
    published: list[object]

    def publish(self, perceived):
        self.published.append(perceived)


class PerceptionLayerServiceTests(unittest.TestCase):
    def test_process_available_drains_all_queued_batches(self):
        consumer = _FakeConsumer(
            batches=[
                [(1, "gmail"), (2, "rss")],
                [(3, "asana")],
                [],
            ],
            acked=[],
        )
        processor = _FakeProcessor(seen=[])
        producer = _FakeProducer(published=[])
        service = PerceptionLayerService(consumer=consumer, processor=processor, producer=producer)

        outputs = service.process_available()

        self.assertEqual(len(outputs), 3)
        self.assertEqual(processor.seen, ["gmail", "rss", "asana"])
        self.assertEqual(producer.published, outputs)
        self.assertEqual(consumer.acked, [[1, 2], [3]])


if __name__ == "__main__":
    unittest.main()
