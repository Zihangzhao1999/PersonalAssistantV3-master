from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from datetime import datetime

class ReasoningContext(BaseModel):
    """推理上下文 - 从 Memory 检索的结果"""
    relevant_documents: List[Dict] = []
    relevant_entities: List[Dict] = []
    relevant_relationships: List[Dict] = []
    time_range: Optional[Dict] = None
    
class RiskIndicator(BaseModel):
    """风险指标"""
    risk_id: str
    risk_type: str  # project_delay, customer_churn, employee_risk, compliance
    level: str  # high, medium, low
    score: float = Field(ge=0.0, le=1.0)
    description: str
    related_entities: List[str]
    evidence: List[str]  # 相关的 perception_id
    detected_at: datetime
    expires_at: Optional[datetime] = None
    
class TaskSignal(BaseModel):
    """任务信号"""
    task_id: str
    task_type: str  # follow_up, review, approval, deadline
    title: str
    description: str
    assignee: Optional[str] = None
    due_date: Optional[datetime] = None
    priority: str  # high, medium, low
    source_event: str  # 相关的 perception_id
    confidence: float = Field(ge=0.0, le=1.0)
    
class BriefingSection(BaseModel):
    """简报章节"""
    title: str
    content: str
    importance: float = Field(ge=0.0, le=1.0)
    source_ids: List[str] = []
    
class StrategicBriefing(BaseModel):
    """战略简报"""
    briefing_id: str
    title: str
    date: datetime
    summary: str
    sections: List[BriefingSection]
    key_risks: List[RiskIndicator] = []
    key_tasks: List[TaskSignal] = []
    generated_for: Optional[str] = None  # 用户角色/ID
    
class EmailDraft(BaseModel):
    """邮件草稿"""
    draft_id: str
    to: List[str]
    cc: List[str] = []
    subject: str
    body: str
    tone: str  # formal, casual, urgent
    source_context: str  # 基于什么生成的
    requires_review: bool = True
    
class KnowledgeAnswer(BaseModel):
    """知识问答答案"""
    answer_id: str
    question: str
    answer: str
    confidence: float
    sources: List[Dict]  # 引用的文档
    follow_up_questions: List[str] = []