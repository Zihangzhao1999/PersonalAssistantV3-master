from __future__ import annotations

import argparse
import importlib.util
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

if __package__ in {None, ""}:
    bootstrap_path = next(
        (candidate / "repo_bootstrap.py" for candidate in Path(__file__).resolve().parents if (candidate / "repo_bootstrap.py").exists()),
        None,
    )
    if bootstrap_path is None:
        raise RuntimeError("Could not locate repo_bootstrap.py for memory_layer.scripts.docker_smoke")
    bootstrap_spec = importlib.util.spec_from_file_location("_repo_bootstrap", bootstrap_path)
    bootstrap_module = importlib.util.module_from_spec(bootstrap_spec)
    assert bootstrap_spec is not None and bootstrap_spec.loader is not None
    bootstrap_spec.loader.exec_module(bootstrap_module)
    bootstrap_module.bootstrap_repo_imports(__file__, __package__)

from common.config import load_memory_layer_settings
from common.models import Embedding, Entity, OrganizationalEvent, PerceivedObject, Relationship, Sentiment
from common.runtime_env import load_standard_env_defaults
from common.utils import utc_now
from memory_layer.storage.vector_store import VectorStore


def _get_json(url: str, timeout_seconds: int = 5) -> dict:
    with urllib.request.urlopen(url, timeout=timeout_seconds) as response:
        return json.loads(response.read().decode("utf-8"))


def _post_json(url: str, payload: dict, timeout_seconds: int = 5) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        return json.loads(response.read().decode("utf-8"))


def _wait_for(description: str, timeout_seconds: int, poller):
    deadline = time.time() + timeout_seconds
    last_error: Exception | None = None
    while time.time() < deadline:
        try:
            result = poller()
            if result:
                return result
        except Exception as exc:  # pragma: no cover - exercised in runtime smoke
            last_error = exc
        time.sleep(1)
    if last_error is not None:
        raise RuntimeError(f"{description} did not succeed before timeout: {last_error}") from last_error
    raise RuntimeError(f"{description} did not succeed before timeout")


def _build_sample() -> PerceivedObject:
    timestamp = utc_now()
    content_preview = f"Memory docker smoke {int(timestamp.timestamp())}"
    source_event = OrganizationalEvent(
        event_id=f"evt-{int(timestamp.timestamp())}",
        event_type="UPDATED",
        source="smoke",
        source_category="project",
        actor="smoke@example.com",
        participants=["bob@example.com"],
        content={"subject": content_preview, "body": content_preview},
        timestamp=timestamp,
        metadata={},
    )
    return PerceivedObject(
        perception_id=f"perc-{int(timestamp.timestamp())}",
        original_event_id=source_event.event_id,
        language="en",
        classification_tags=["project"],
        entities=[
            Entity(text="Acme", type="ORG", confidence=0.98),
            Entity(text="Bob", type="PERSON", confidence=0.91),
        ],
        sentiment=Sentiment(polarity=0.1, urgency=0.4, frustration=0.2, formality=0.7, confidence=0.9),
        relationships=[
            Relationship(
                from_entity="Acme",
                to_entity="Bob",
                relationship_type="assigned_to",
                confidence=0.88,
                evidence=content_preview,
            )
        ],
        embedding=Embedding(vector=[0.1, 0.3, 0.5], model="smoke", version="1", dimensions=3),
        confidence=0.95,
        processing_time_ms=5,
        timestamp=timestamp,
        content_preview=content_preview,
        source_event=source_event,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Smoke-test the Dockerized memory layer stack.")
    parser.add_argument("--api-url", default=None, help="Memory API base URL. Defaults to MEMORY_API_URL or http://127.0.0.1:8000")
    parser.add_argument("--redis-url", default=None, help="Redis URL. Defaults to INPUT_REDIS_URL/REDIS_URL")
    parser.add_argument("--timeout-seconds", type=int, default=30, help="How long to wait for writer/API processing.")
    args = parser.parse_args()

    load_standard_env_defaults()
    settings = load_memory_layer_settings()
    api_url = (args.api_url or "http://127.0.0.1:8000").rstrip("/")
    redis_url = args.redis_url or settings.input_redis_url or settings.redis_url
    if not redis_url:
        raise RuntimeError("Redis URL is required for docker_smoke.py")

    import redis

    sample = _build_sample()
    client = redis.Redis.from_url(redis_url, decode_responses=True)
    message_id = client.xadd(settings.input_stream, {"data": json.dumps(sample.to_dict(), ensure_ascii=False)})

    health = _wait_for(
        "memory API health check",
        args.timeout_seconds,
        lambda: _get_json(f"{api_url}/health")["status"] == "ok",
    )
    structured = _wait_for(
        "structured query result",
        args.timeout_seconds,
        lambda: _structured_match(api_url, sample.content_preview),
    )
    vector = _wait_for(
        "vector search result",
        args.timeout_seconds,
        lambda: _vector_match(api_url, sample),
    )
    graph = _wait_for(
        "graph query result",
        args.timeout_seconds,
        lambda: _graph_match(api_url),
    )

    vector_store = VectorStore()
    document_store_path = Path(settings.document_store_path)
    graph_store_path = Path(settings.graph_store_path)
    chroma_root = Path(settings.vector_store_path)

    print(
        json.dumps(
            {
                "status": "ok",
                "message_id": message_id,
                "api_status": health,
                "structured_total": structured["total"],
                "vector_hits": len(vector["results"]),
                "graph_related": len(graph["related_entities"]),
                "document_store_exists": document_store_path.exists(),
                "graph_store_exists": graph_store_path.exists(),
                "vector_store_backend": vector_store.backend,
                "vector_store_error": vector_store.initialization_error,
                "vector_store_path_exists": chroma_root.exists(),
            },
            ensure_ascii=False,
        )
    )
    if vector_store.backend != "chromadb":
        raise SystemExit("Smoke check reached the API successfully, but VectorStore did not activate ChromaDB.")


def _structured_match(api_url: str, keyword: str) -> dict | None:
    response = _post_json(f"{api_url}/search/structured", {"keywords": [keyword], "limit": 5})
    return response if response.get("total", 0) > 0 else None


def _vector_match(api_url: str, sample: PerceivedObject) -> dict | None:
    response = _post_json(
        f"{api_url}/search/vector",
        {"query_vector": sample.embedding.vector, "top_k": 5},
    )
    if any(result.get("perception_id") == sample.perception_id for result in response.get("results", [])):
        return response
    return None


def _graph_match(api_url: str) -> dict | None:
    response = _post_json(f"{api_url}/search/graph", {"entity_text": "Acme", "max_depth": 2})
    return response if response.get("center_entity") else None


if __name__ == "__main__":
    main()
