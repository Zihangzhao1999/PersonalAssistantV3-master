"""Unified query facade over the memory layer's three storage backends."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from common.models import GraphQuery, GraphResponse, StructuredQuery, StructuredResponse, VectorSearchQuery, VectorSearchResponse

from memory_layer.storage.cache import Cache
from memory_layer.storage.document_store import DocumentStore
from memory_layer.storage.graph_store import GraphStore
from memory_layer.storage.vector_store import VectorStore


@dataclass
class QueryService:
    """Serve vector, graph, and structured queries while layering in cache where useful."""
    vector_store: VectorStore = field(default_factory=VectorStore)
    graph_store: GraphStore = field(default_factory=GraphStore)
    document_store: DocumentStore = field(default_factory=DocumentStore)
    cache: Cache = field(default_factory=Cache)

    def vector_search(self, query: VectorSearchQuery) -> VectorSearchResponse:  # vector search使用了Redis缓存，并且在返回结果前会尝试从DocumentStore中获取每个命中的perception_id对应的文档实体信息，以丰富搜索结果。这种设计可以提高查询效率，同时确保返回的结果包含最新的文档实体数据。
        """Run a similarity search and enrich hits with document entities when available."""
        start = time.perf_counter()
        cache_key = f"query:vector:{hash(str(query.to_dict()))}"
        cached = self.cache.get(cache_key)
        if cached:
            return VectorSearchResponse.from_dict(cached)
        results = self.vector_store.similarity_search(query.query_vector, query.top_k, query.filter)
        for result in results:
            document = self.document_store.get_by_perception_id(result.perception_id)
            if document:
                result.entities = document.get("entities", [])
        response = VectorSearchResponse(results=results, query_time_ms=int((time.perf_counter() - start) * 1000))
        self.cache.set(cache_key, response.to_dict())
        return response

    def graph_query(self, query: GraphQuery) -> GraphResponse:
        """Traverse the current graph projection for the requested entity neighborhood."""
        start = time.perf_counter()
        response = self.graph_store.query_by_entity(query)
        response.query_time_ms = int((time.perf_counter() - start) * 1000)
        return response

    def structured_query(self, query: StructuredQuery) -> StructuredResponse:
        """Run a structured lookup against the append-only document truth source."""
        start = time.perf_counter()
        response = self.document_store.structured_query(query)
        response.query_time_ms = int((time.perf_counter() - start) * 1000)
        return response
