from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .serialization import SerializableDataclass
from .utils import sanitize_text, utc_now


@dataclass
class OrganizationalEvent(SerializableDataclass):
    event_id: str
    event_type: str
    source: str
    source_category: str
    actor: str
    participants: list[str] = field(default_factory=list)
    content: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=utc_now)
    metadata: dict[str, Any] = field(default_factory=dict)

    def text_for_analysis(self) -> str:
        values = [self.source, self.event_type, self.actor]
        values.extend(self.participants)
        values.extend(str(value) for value in self.content.values() if value)
        return sanitize_text(" ".join(values))


@dataclass
class NormalizedRecord(SerializableDataclass):
    source: str
    source_category: str
    actor: str
    participants: list[str] = field(default_factory=list)
    content: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=utc_now)
    metadata: dict[str, Any] = field(default_factory=dict)
    event_type: str = "EVENT"
    dedupe_key: str = ""


@dataclass
class Entity(SerializableDataclass):
    text: str
    type: str
    start: int | None = None
    end: int | None = None
    confidence: float = 0.0
    source: str = "rule"


@dataclass
class Sentiment(SerializableDataclass):
    polarity: float
    urgency: float
    frustration: float
    formality: float
    confidence: float


@dataclass
class Relationship(SerializableDataclass):
    from_entity: str
    to_entity: str
    relationship_type: str
    confidence: float
    evidence: str = ""


@dataclass
class Embedding(SerializableDataclass):
    vector: list[float]
    model: str
    version: str
    dimensions: int


@dataclass
class PerceivedObject(SerializableDataclass):
    perception_id: str
    original_event_id: str
    language: str
    classification_tags: list[str] = field(default_factory=list)
    entities: list[Entity] = field(default_factory=list)
    sentiment: Sentiment | None = None
    relationships: list[Relationship] = field(default_factory=list)
    embedding: Embedding | None = None
    confidence: float = 0.0
    processing_time_ms: int = 0
    timestamp: datetime = field(default_factory=utc_now)
    content_preview: str = ""
    source_event: OrganizationalEvent | None = None


@dataclass
class VectorSearchQuery(SerializableDataclass):
    query_vector: list[float]
    top_k: int = 10
    filter: dict[str, Any] | None = None


@dataclass
class VectorSearchResult(SerializableDataclass):
    perception_id: str
    similarity_score: float
    content_preview: str
    timestamp: datetime
    entities: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class VectorSearchResponse(SerializableDataclass):
    results: list[VectorSearchResult]
    query_time_ms: int


@dataclass
class GraphQuery(SerializableDataclass):
    entity_text: str
    relationship_types: list[str] | None = None
    max_depth: int = 2
    min_confidence: float = 0.0
    include_expired: bool = False
    as_of: datetime | None = None


@dataclass
class GraphNode(SerializableDataclass):
    entity_id: str
    entity_text: str
    entity_type: str
    relationships: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class GraphResponse(SerializableDataclass):
    center_entity: GraphNode | None
    related_entities: list[GraphNode]
    query_time_ms: int


@dataclass
class StructuredQuery(SerializableDataclass):
    entity_type: str | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None
    keywords: list[str] | None = None
    include_history: bool = False
    include_expired: bool = False
    as_of: datetime | None = None
    limit: int = 100
    offset: int = 0


@dataclass
class StructuredResponse(SerializableDataclass):
    total: int
    results: list[dict[str, Any]]
    query_time_ms: int


@dataclass
class RiskIndicator(SerializableDataclass):
    risk_id: str
    risk_type: str
    level: str
    score: float
    description: str
    related_entities: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    detected_at: datetime = field(default_factory=utc_now)
    expires_at: datetime | None = None


@dataclass
class TaskSignal(SerializableDataclass):
    task_id: str
    task_type: str
    title: str
    description: str
    assignee: str | None = None
    due_date: datetime | None = None
    priority: str = "low"
    source_event: str = ""
    confidence: float = 0.0
    due_status: str = "none"
    reminder_required: bool = False
    reminder_reason: str = ""


@dataclass
class BriefingSection(SerializableDataclass):
    title: str
    content: str
    importance: float
    source_ids: list[str] = field(default_factory=list)


@dataclass
class StrategicBriefing(SerializableDataclass):
    briefing_id: str
    title: str
    date: datetime = field(default_factory=utc_now)
    summary: str = ""
    sections: list[BriefingSection] = field(default_factory=list)
    key_risks: list[RiskIndicator] = field(default_factory=list)
    key_tasks: list[TaskSignal] = field(default_factory=list)
    generated_for: str | None = None


@dataclass
class EmailDraft(SerializableDataclass):
    draft_id: str
    to: list[str]
    subject: str
    body: str
    tone: str
    cc: list[str] = field(default_factory=list)
    source_context: str = ""
    requires_review: bool = True
    status: str = "pending_review"
    approved_at: datetime | None = None
    sent_at: datetime | None = None
    delivery_mode: str = "manual_review"
    last_error: str | None = None


@dataclass
class MailReplyDraft(SerializableDataclass):
    draft_id: str
    gmail_message_id: str
    gmail_thread_id: str
    sender_name: str
    sender_email: str
    original_subject: str
    subject: str
    body: str
    source_excerpt: str
    source_details: str = ""
    status: str = "pending_review"
    edited_by_user: bool = False
    generated_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)
    sent_at: datetime | None = None
    last_error: str | None = None


@dataclass
class KnowledgeAnswer(SerializableDataclass):
    answer_id: str
    question: str
    answer: str
    confidence: float
    sources: list[dict[str, Any]] = field(default_factory=list)
    follow_up_questions: list[str] = field(default_factory=list)
