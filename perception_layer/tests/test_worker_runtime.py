from __future__ import annotations

import importlib.util
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for test_worker_runtime.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

import io
import os
import unittest
from unittest.mock import Mock, patch

from common.bus import get_bus, reset_bus
from common.constants import STREAM_ORGANIZATIONAL_EVENTS, STREAM_PERCEIVED_OBJECTS
from common.models import Embedding, OrganizationalEvent, PerceivedObject, Sentiment
from common.test_support import reset_runtime_state
from common.utils import utc_now
from perception_layer import main as perception_main
from perception_layer.config import PerceptionLayerConfig, get_perception_layer_config
from perception_layer.model_bootstrap import FormalModelBootstrapError
from perception_layer.models import EventWrapper, PerceptionOutput
from perception_layer.pipeline.consumer import EventConsumer
from perception_layer.pipeline.producer import PerceivedObjectProducer
from perception_layer.service import PerceptionLayerService


def _sample_event(event_id: str = "evt-1") -> OrganizationalEvent:
    return OrganizationalEvent(
        event_id=event_id,
        event_type="EMAIL_RECEIVED",
        source="gmail",
        source_category="email",
        actor="alice@example.com",
        participants=["bob@example.com"],
        content={
            "subject": "PROJ-123 budget review",
            "body": "Please approve USD 5000 by 2026-03-25 and contact finance@example.com today.",
        },
        metadata={},
    )


def _sample_perceived_object(event_id: str = "evt-1") -> PerceivedObject:
    return PerceivedObject(
        perception_id=f"perc-{event_id}",
        original_event_id=event_id,
        language="en",
        classification_tags=["email"],
        sentiment=Sentiment(0.4, 0.5, 0.25, 0.6, 0.8),
        embedding=Embedding(vector=[0.0] * 384, model="hashed-bow-384", version="1.0", dimensions=384),
        confidence=0.88,
        processing_time_ms=42,
        timestamp=utc_now(),
        content_preview="preview",
        source_event=_sample_event(event_id),
    )


class PerceptionWorkerRuntimeTests(unittest.TestCase):
    def setUp(self):
        reset_runtime_state()
        self._env_patcher = patch.dict(os.environ, {"PREFER_REDIS": "false"}, clear=False)
        self._env_patcher.start()
        reset_bus(recreate=True)

    def tearDown(self):
        self._env_patcher.stop()
        reset_bus(recreate=True)

    def test_consumer_reads_and_acks_stream_messages(self):
        bus = get_bus()
        bus.append(STREAM_ORGANIZATIONAL_EVENTS, _sample_event().to_dict())

        consumer = EventConsumer(bus=bus)
        batch = consumer.consume_batch(block_ms=0)

        self.assertEqual(len(batch), 1)
        message_id, event = batch[0]
        self.assertEqual(event.event_id, "evt-1")
        self.assertEqual(consumer.ack([message_id]), 1)

    def test_producer_writes_perceived_object_to_output_stream(self):#测试生产者是否正确地将感知对象写入输出流
        bus = get_bus()
        producer = PerceivedObjectProducer(bus=bus)     #创建一个PerceivedObjectProducer实例，并将其与测试环境中的消息总线关联,真正执行写流的代码在producer.py

        producer.publish(_sample_perceived_object())

        rows = bus.read(STREAM_PERCEIVED_OBJECTS, 0)
        self.assertEqual(len(rows), 1)
        stored = PerceivedObject.from_dict(rows[0][1])
        self.assertEqual(stored.original_event_id, "evt-1")
        self.assertEqual(stored.embedding.dimensions, 384)

    def test_service_process_available_publishes_and_acks(self):# 测 service 从输入流处理后再发布到输出流
        bus = get_bus()
        bus.append(STREAM_ORGANIZATIONAL_EVENTS, _sample_event().to_dict())
        consumer = EventConsumer(bus=bus)
        consumer.ack = Mock(wraps=consumer.ack)
        producer = PerceivedObjectProducer(bus=bus)
        processor = Mock()
        processor.process.return_value = _sample_perceived_object()
        service = PerceptionLayerService(
            consumer=consumer,
            processor=processor,
            producer=producer,
            stream_block_ms=1,
        )

        outputs = service.process_available()

        self.assertEqual(len(outputs), 1)
        consumer.ack.assert_called_once()
        rows = bus.read(STREAM_PERCEIVED_OBJECTS, 0)
        self.assertEqual(len(rows), 1)
        self.assertEqual(PerceivedObject.from_dict(rows[0][1]).perception_id, "perc-evt-1")

    def test_service_process_forever_blocks_and_processes_batches(self):
        event = _sample_event()
        consumer = Mock()
        consumer.consume_batch.side_effect = [
            [(1, event)],
            KeyboardInterrupt(),
        ]
        consumer.ack = Mock(return_value=1)
        producer = Mock()
        processor = Mock()
        processor.process.return_value = _sample_perceived_object()
        service = PerceptionLayerService(
            consumer=consumer,
            processor=processor,
            producer=producer,
            stream_block_ms=5,
        )

        with self.assertRaises(KeyboardInterrupt):
            service.process_forever()

        consumer.consume_batch.assert_any_call(block_ms=5)
        consumer.ack.assert_called_once_with([1])
        producer.publish.assert_called_once()

    def test_main_runs_oneshot_mode(self):
        fake_service = Mock()
        fake_service.processor = Mock()
        fake_service.processor.runtime_summary.return_value = {"status": "ok"}
        fake_service.process_available.return_value = [_sample_perceived_object()]

        with patch("perception_layer.main.load_standard_env_defaults"), patch(
            "perception_layer.main.bootstrap_formal_models"
        ), patch(
            "perception_layer.main.PerceptionLayerService",
            return_value=fake_service,
        ), patch("sys.stdout", new_callable=io.StringIO) as stdout:
            perception_main.main(["--oneshot"])

        output = stdout.getvalue()
        self.assertIn("Perception runtime summary:", output)
        self.assertIn("Perception layer processed 1 events", output)
        fake_service.process_available.assert_called_once()
        fake_service.process_forever.assert_not_called()

    def test_main_runs_worker_until_keyboard_interrupt(self):
        fake_service = Mock()
        fake_service.processor = Mock()
        fake_service.processor.runtime_summary.return_value = {"status": "ok"}
        fake_service.process_forever.side_effect = KeyboardInterrupt()

        with patch("perception_layer.main.load_standard_env_defaults"), patch(
            "perception_layer.main.bootstrap_formal_models"
        ), patch(
            "perception_layer.main.PerceptionLayerService",
            return_value=fake_service,
        ), patch("sys.stdout", new_callable=io.StringIO) as stdout:
            perception_main.main([])

        output = stdout.getvalue()
        self.assertIn("Perception layer worker started", output)
        self.assertIn("Perception layer worker stopped", output)
        fake_service.process_forever.assert_called_once()

    def test_main_skips_bootstrap_when_requested(self):
        fake_service = Mock()
        fake_service.processor = Mock()
        fake_service.processor.runtime_summary.return_value = {"status": "ok"}
        fake_service.process_available.return_value = []

        with patch("perception_layer.main.load_standard_env_defaults"), patch(
            "perception_layer.main.bootstrap_formal_models"
        ) as bootstrap, patch(
            "perception_layer.main.PerceptionLayerService",
            return_value=fake_service,
        ):
            perception_main.main(["--oneshot", "--no-bootstrap"])

        bootstrap.assert_not_called()

    def test_main_exits_when_bootstrap_fails(self):
        with patch("perception_layer.main.load_standard_env_defaults"), patch(
            "perception_layer.main.bootstrap_formal_models",
            side_effect=FormalModelBootstrapError("bootstrap failed"),
        ), patch("sys.stdout", new_callable=io.StringIO) as stdout:
            with self.assertRaises(SystemExit) as exc:
                perception_main.main(["--oneshot"])

        self.assertEqual(exc.exception.code, 1)
        self.assertIn("bootstrap failed", stdout.getvalue())

    def test_config_and_model_aliases_are_exposed(self):
        with patch.dict(os.environ, {"PERCEPTION_STREAM_BLOCK_MS": "321"}, clear=False):
            config = get_perception_layer_config()

        self.assertIsInstance(config, PerceptionLayerConfig)
        self.assertEqual(config.settings.stream_block_ms, 321)
        self.assertIs(EventWrapper, OrganizationalEvent)
        self.assertIs(PerceptionOutput, PerceivedObject)


if __name__ == "__main__":
    unittest.main()
