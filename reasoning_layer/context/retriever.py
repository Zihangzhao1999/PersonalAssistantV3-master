"""Adapters for retrieving reasoning context from Memory through HTTP or direct calls."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from urllib import request

from common.models import GraphQuery, StructuredQuery, VectorSearchQuery
from common.utils import utc_now
from memory_layer.api.query_service import QueryService


@dataclass
class MemoryRetriever:
    """Provide one retrieval API whether Memory is local or exposed over HTTP."""
    query_service: QueryService | None = None
    memory_api_url: str | None = None

    def __post_init__(self):
        """Default to the in-process query service for local runs and tests."""
        if self.query_service is None and self.memory_api_url is None:
            self.query_service = QueryService()

    def _post(self, path: str, payload: dict) -> dict:
        """Send a JSON POST to the remote Memory API when direct access is unavailable."""
        if self.query_service:
            raise RuntimeError("Direct query service should not use HTTP")
        assert self.memory_api_url is not None
        endpoint = self.memory_api_url.rstrip("/") + path
        data = json.dumps(payload).encode("utf-8")
        req = request.Request(endpoint, data=data, headers={"Content-Type": "application/json"}, method="POST")
        with request.urlopen(req, timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))

    def search_vector(self, query_vector: list[float], top_k: int = 10) -> list[dict]:
        """Retrieve vector-similar records through the active Memory transport."""
        query = VectorSearchQuery(query_vector=query_vector, top_k=top_k)
        if self.query_service:
            return self.query_service.vector_search(query).to_dict()["results"]
        return self._post("/search/vector", query.to_dict()).get("results", [])

    def search_structured(self, entity_type: str | None = None, date_from=None, date_to=None, keywords: list[str] | None = None, limit: int = 100) -> list[dict]:
        """Retrieve structured Memory records filtered by entity, date, or keywords."""
        query = StructuredQuery(entity_type=entity_type, date_from=date_from, date_to=date_to, keywords=keywords, limit=limit)
        if self.query_service:
            return self.query_service.structured_query(query).results
        return self._post("/search/structured", query.to_dict()).get("results", [])

    def search_graph(self, entity_text: str, max_depth: int = 2) -> dict:
        query = GraphQuery(entity_text=entity_text, max_depth=max_depth)
        if self.query_service:
            return self.query_service.graph_query(query).to_dict()
        return self._post("/search/graph", query.to_dict())

    def get_recent_events(self, hours: int = 24, limit: int = 50) -> list[dict]:
        """Return recent records for event-driven reasoning modules."""
        cutoff = utc_now().timestamp() - (hours * 3600)
        events = self.search_structured(limit=limit)
        filtered = [event for event in events if "timestamp" in event and cutoff <= datetime.fromisoformat(event["timestamp"]).timestamp()]
        return filtered or events[:limit]

    def get_entity_profile(self, entity_text: str) -> dict:
        """Assemble a compact entity profile from graph and structured Memory lookups."""
        graph_data = self.search_graph(entity_text, max_depth=1)
        events = self.search_structured(keywords=[entity_text], limit=10)
        return {
            "entity": graph_data.get("center_entity"),
            "related": graph_data.get("related_entities", []),
            "recent_mentions": len(events),
            "latest_events": events[:5],
        }
