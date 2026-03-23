import time
from typing import List, Optional
from ..storage.vector_store import VectorStore
from ..storage.graph_store import GraphStore
from ..storage.document_store import DocumentStore
from ..storage.cache import Cache
from ..models.query_models import (
    VectorSearchQuery, VectorSearchResponse, VectorSearchResult,
    GraphQuery, GraphResponse,
    StructuredQuery, StructuredResponse
)

class QueryService:
    """查询服务 - 统一查询接口"""
    
    def __init__(self):
        self.vector_store = VectorStore()
        self.graph_store = GraphStore()
        self.document_store = DocumentStore()
        self.cache = Cache()
        
    def vector_search(self, query: VectorSearchQuery) -> VectorSearchResponse:
        """向量相似性搜索"""
        start = time.time()
        
        # 查缓存
        cache_key = f"vector:{hash(str(query.dict()))}"
        cached = self.cache.get(cache_key)
        if cached:
            return VectorSearchResponse(**cached)
        
        # 执行搜索
        results = self.vector_store.similarity_search(
            query.query_vector,
            query.top_k,
            query.filter
        )
        
        # 补充实体信息
        for result in results:
            doc = self.document_store.get_by_perception_id(result.perception_id)
            if doc:
                result.entities = doc.get('entities', [])
        
        response = VectorSearchResponse(
            results=results,
            query_time_ms=int((time.time() - start) * 1000)
        )
        
        # 写入缓存
        self.cache.set(cache_key, response.dict(), ttl_seconds=300)
        
        return response
    
    def graph_query(self, query: GraphQuery) -> GraphResponse:
        """图查询"""
        start = time.time()
        
        cache_key = f"graph:{query.entity_text}:{query.max_depth}"
        cached = self.cache.get(cache_key)
        if cached:
            return GraphResponse(**cached)
        
        # 执行查询
        result = self.graph_store.query_by_entity(
            query.entity_text,
            query.relationship_types,
            query.max_depth,
            query.min_confidence
        )
        
        if not result["center"]:
            return GraphResponse(
                center_entity=None,
                related_entities=[],
                query_time_ms=int((time.time() - start) * 1000)
            )
        
        response = GraphResponse(
            center_entity=result["center"],
            related_entities=result["related"],
            query_time_ms=int((time.time() - start) * 1000)
        )
        
        self.cache.set(cache_key, response.dict(), ttl_seconds=300)
        
        return response
    
    def structured_query(self, query: StructuredQuery) -> StructuredResponse:
        """结构化查询"""
        start = time.time()
        
        response = self.document_store.structured_query(query)
        response.query_time_ms = int((time.time() - start) * 1000)
        
        return response