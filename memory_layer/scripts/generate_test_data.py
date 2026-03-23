from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for generate_test_data.py")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.bus import get_bus
from common.config import load_memory_layer_settings
from common.models import Embedding, Entity, OrganizationalEvent, PerceivedObject, Relationship, Sentiment
from common.utils import ensure_directory, utc_now


def build_sample(index: int) -> PerceivedObject:
    timestamp = utc_now()
    event = OrganizationalEvent(
        event_id=f"memory-test-evt-{index}",
        event_type="TEST_EVENT",
        source="generator",
        source_category="project" if index % 2 == 0 else "email",
        actor="system@agent-analysis.local",
        participants=[f"user{index}@example.com"],
        content={
            "subject": f"Memory Layer sample {index}",
            "body": f"Project ORION-{index} requires review by team {index}",
        },
        timestamp=timestamp,
        metadata={"generated": True},
    )
    return PerceivedObject(
        perception_id=f"memory-test-perc-{index}",
        original_event_id=event.event_id,
        language="en",
        classification_tags=[event.source_category],
        entities=[
            Entity(text=f"ORION-{index}", type="PROJECT", confidence=0.97),
            Entity(text=f"Team {index}", type="ORG", confidence=0.88),
        ],
        sentiment=Sentiment(polarity=0.1, urgency=0.3, frustration=0.0, formality=0.7, confidence=0.85),
        relationships=[
            Relationship(
                from_entity=f"ORION-{index}",
                to_entity=f"Team {index}",
                relationship_type="owned_by",
                confidence=0.91,
                evidence="generated test data",
            )
        ],
        embedding=Embedding(vector=[float(index), float(index + 1), float(index + 2)], model="fixture", version="1", dimensions=3),
        confidence=0.92,
        processing_time_ms=1,
        timestamp=timestamp,
        content_preview=event.text_for_analysis()[:240],
        source_event=event,
    )


def publish_samples(samples: list[PerceivedObject], stream_name: str) -> int:
    settings = load_memory_layer_settings()
    redis_url = settings.input_redis_url or settings.redis_url
    if redis_url:
        try:
            import redis

            client = redis.Redis.from_url(redis_url, decode_responses=True)
            for sample in samples:
                client.xadd(stream_name, {"data": json.dumps(sample.to_dict(), ensure_ascii=False)})
            return len(samples)
        except Exception:
            pass
    bus = get_bus()
    for sample in samples:
        bus.append(stream_name, sample.to_dict())
    return len(samples)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Memory Layer test PerceivedObject payloads")
    parser.add_argument("--count", type=int, default=5, help="number of PerceivedObject samples to generate")
    parser.add_argument("--output", type=str, help="optional file path to store generated JSON payloads")
    parser.add_argument("--publish", action="store_true", help="publish generated payloads to the configured input stream")
    parser.add_argument("--stream", type=str, help="override input stream name")
    args = parser.parse_args()

    samples = [build_sample(index) for index in range(1, args.count + 1)]
    payload = [sample.to_dict() for sample in samples]

    if args.output:
        output_path = Path(args.output)
        ensure_directory(output_path.parent)
        output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Wrote {len(samples)} samples to {output_path}")
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))

    if args.publish:
        settings = load_memory_layer_settings()
        stream_name = args.stream or settings.input_stream
        published = publish_samples(samples, stream_name)
        print(f"Published {published} samples to {stream_name}")


if __name__ == "__main__":
    main()
