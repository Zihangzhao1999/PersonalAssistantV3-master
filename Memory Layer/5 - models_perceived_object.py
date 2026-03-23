from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from datetime import datetime
import uuid

class Entity(BaseModel):
    text: str
    type: str  # PERSON, ORG, DATE, MONEY, PROJECT_CODE, EMAIL, PHONE
    start: Optional[int] = None
    end: Optional[int] = None
    confidence: float = Field(ge=0.0, le=1.0)
    source: str  # spacy, regex, dictionary

class Sentiment(BaseModel):
    polarity: float = Field(ge=0.0, le=1.0)
    urgency: float = Field(ge=0.0, le=1.0)
    frustration: float = Field(ge=0.0, le=1.0)
    formality: float = Field(ge=0.0, le=1.0)
    confidence: float = Field(ge=0.0, le=1.0)

class Relationship(BaseModel):
    from_entity: str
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
    """从 Perception Layer 接收的结构"""
    perception_id: str
    original_event_id: str
    
    language: str
    entities: List[Entity] = []
    sentiment: Optional[Sentiment] = None
    relationships: List[Relationship] = []
    embedding: Optional[Embedding] = None
    
    confidence: float = Field(ge=0.0, le=1.0)
    processing_time_ms: int
    timestamp: datetime
    
    content_preview: Optional[str] = None
    
    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }