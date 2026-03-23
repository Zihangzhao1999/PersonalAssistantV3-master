from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_consumer.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import json
import unittest

from common.bus import get_bus
from common.models import PerceivedObject
from common.test_support import reset_runtime_state
from memory_layer.pipeline.consumer import PerceivedObjectConsumer
from memory_layer.tests.helpers import build_perceived_object


class FakeRedisStream:
    def __init__(self):
        self.group_created = []
        self.messages = []
        self.acked = []
        self.return_empty_pending_once = False

    def xgroup_create(self, stream, group, id="0-0", mkstream=True):
        self.group_created.append((stream, group, id, mkstream))

    def xreadgroup(self, groupname, consumername, streams, count, block):
        stream_name = next(iter(streams))
        requested_id = streams[stream_name]
        if requested_id == "0" and self.return_empty_pending_once:
            self.return_empty_pending_once = False
            return [(stream_name, [])]
        if not self.messages:
            return []
        payload = self.messages.pop(0)
        return [(stream_name, [payload])]

    def xack(self, stream, group, *message_ids):
        self.acked.append((stream, group, list(message_ids)))


class ConsumerTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()

    def test_bus_fallback_requires_ack_before_advancing(self):
        sample = build_perceived_object(perception_id="cons-bus", original_event_id="evt-cons-bus")
        get_bus().append("stream:perceived_objects", sample.to_dict())

        consumer = PerceivedObjectConsumer(redis_client=None)
        first = consumer.consume_available(block_ms=0)
        second = consumer.consume_available(block_ms=0)
        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 1)
        self.assertEqual(first[0].perception_id, "cons-bus")

        consumer.ack_consumed()
        third = consumer.consume_available(block_ms=0)
        self.assertEqual(third, [])

    def test_redis_consumer_group_reads_and_acks(self): #测试也有覆盖到ack了   
        sample = build_perceived_object(perception_id="cons-redis", original_event_id="evt-cons-redis")
        redis_client = FakeRedisStream()
        redis_client.messages.append(("1-0", {"data": json.dumps(sample.to_dict(), ensure_ascii=False)}))

        consumer = PerceivedObjectConsumer(redis_client=redis_client)
        first = consumer.consume_available(block_ms=0)
        second = consumer.consume_available(block_ms=0)

        self.assertEqual(len(first), 1)
        self.assertEqual(first[0].perception_id, "cons-redis")
        self.assertEqual(len(second), 1)

        consumer.ack_consumed()
        self.assertEqual(redis_client.acked[0][2], ["1-0"])
        self.assertEqual(consumer.consume_available(block_ms=0), [])

    def test_redis_consumer_group_reads_new_messages_after_empty_pending_result(self):
        sample = build_perceived_object(perception_id="cons-redis-empty-pending", original_event_id="evt-cons-redis-empty-pending")
        redis_client = FakeRedisStream()
        redis_client.return_empty_pending_once = True
        redis_client.messages.append(("2-0", {"data": json.dumps(sample.to_dict(), ensure_ascii=False)}))

        consumer = PerceivedObjectConsumer(redis_client=redis_client)
        items = consumer.consume_available(block_ms=0)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].perception_id, "cons-redis-empty-pending")


if __name__ == "__main__":
    unittest.main()
