from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from datetime import datetime
import uuid

class Entity(BaseModel):
    text: str
    type: str  # PERSON, ORG, DATE, MONEY, PROJECT_CODE, EMAIL, PHONE
    start: Optional[int] = None  # 在原文中的起始位置
    end: Optional[int] = None
    confidence: float = Field(ge=0.0, le=1.0)
    source: str  # spacy, regex, dictionary

class Sentiment(BaseModel):
    polarity: float = Field(ge=0.0, le=1.0)  # 0=负面, 1=正面
    urgency: float = Field(ge=0.0, le=1.0)  # 紧急程度
    frustration: float = Field(ge=0.0, le=1.0)  # frustration程度
    formality: float = Field(ge=0.0, le=1.0)  # 正式程度
    confidence: float = Field(ge=0.0, le=1.0)

class Relationship(BaseModel):
    from_entity: str  # 实体文本
    to_entity: str
    relationship_type: str  # MENTIONS, REPORTS_TO, COLLABORATES_WITH
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: Optional[str] = None

class Embedding(BaseModel):
    vector: List[float]
    model: str
    version: str
    dimensions: int

class PerceivedObject(BaseModel):
    """输出给 Memory Layer 的结构"""
    perception_id: str = Field(default_factory=lambda: f"perc_{uuid.uuid4().hex[:8]}")
    original_event_id: str
    
    # 提取的信息
    language: str  # en, zh
    entities: List[Entity] = []
    sentiment: Optional[Sentiment] = None
    relationships: List[Relationship] = []
    embedding: Optional[Embedding] = None
    
    # 元数据
    confidence: float = Field(ge=0.0, le=1.0)  # 整体置信度
    processing_time_ms: int
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    
    # 保留原始内容预览（用于调试）
    content_preview: Optional[str] = None
    
    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }