from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from datetime import datetime

class VectorSearchQuery(BaseModel):
    """向量相似性搜索请求"""
    query_vector: List[float]
    top_k: int = 10
    filter: Optional[Dict[str, Any]] = None  # 如 {"entity_type": "PERSON"}
    
class VectorSearchResult(BaseModel):
    """向量搜索单个结果"""
    perception_id: str
    similarity_score: float
    content_preview: str
    timestamp: datetime
    entities: List[Dict] = []
    sentiment: Optional[Dict] = None
    
class VectorSearchResponse(BaseModel):
    """向量搜索响应"""
    results: List[VectorSearchResult]
    query_time_ms: int
    
class GraphQuery(BaseModel):
    """图查询请求"""
    entity_text: str
    relationship_types: Optional[List[str]] = None
    max_depth: int = 2
    min_confidence: float = 0.5
    
class GraphResult(BaseModel):
    """图查询单个节点"""
    entity_id: str
    entity_text: str
    entity_type: str
    relationships: List[Dict]  # 连接到当前节点的关系
    
class GraphResponse(BaseModel):
    """图查询响应"""
    center_entity: GraphResult
    related_entities: List[GraphResult]
    query_time_ms: int
    
class StructuredQuery(BaseModel):
    """结构化查询请求"""
    entity_type: Optional[str] = None
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None
    keywords: Optional[List[str]] = None
    limit: int = 100
    offset: int = 0
    
class StructuredResponse(BaseModel):
    """结构化查询响应"""
    total: int
    results: List[Dict]
    query_time_ms: int