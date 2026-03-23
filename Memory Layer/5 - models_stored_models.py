from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from datetime import datetime

class StoredEntity(BaseModel):
    """存储在数据库中的实体"""
    entity_id: str  # 唯一ID
    text: str
    type: str
    first_seen: datetime
    last_seen: datetime
    occurrence_count: int = 1
    confidence_avg: float
    source_events: List[str] = []  # 相关的 perception_id 列表
    
class StoredRelationship(BaseModel):
    """存储在数据库中的关系"""
    relationship_id: str
    from_entity_id: str
    to_entity_id: str
    relationship_type: str
    first_seen: datetime
    last_seen: datetime
    occurrence_count: int = 1
    confidence_avg: float
    source_events: List[str] = []
    
class StoredDocument(BaseModel):
    """存储的原始文档"""
    perception_id: str
    original_event_id: str
    content_preview: str
    language: str
    sentiment: Optional[Dict] = None
    entities: List[str] = []  # entity_id 列表
    timestamp: datetime
    metadata: Dict[str, Any] = {}