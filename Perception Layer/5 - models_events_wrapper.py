from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from datetime import datetime

class EventContent(BaseModel):
    subject: Optional[str] = None
    body: Optional[str] = None
    body_preview: Optional[str] = None
    thread_id: Optional[str] = None
    message_id: Optional[str] = None
    task_name: Optional[str] = None
    project: Optional[str] = None
    due_date: Optional[str] = None
    status: Optional[str] = None
    file_name: Optional[str] = None
    file_type: Optional[str] = None
    # 其他字段按需扩展

class EventWrapper(BaseModel):
    """从 Input Layer 接收到的事件"""
    event_id: str
    event_type: str  # EMAIL_RECEIVED, TASK_CREATED, 等
    source: str  # gmail, asana, drive, 等
    actor: str  # 发起人邮箱/ID
    participants: List[str]  # 参与者列表
    content: EventContent
    timestamp: datetime
    metadata: Dict[str, Any] = {}
    
    def get_text_for_analysis(self) -> str:
        """获取需要分析的文本内容"""
        texts = []
        if self.content.subject:
            texts.append(self.content.subject)
        if self.content.body:
            texts.append(self.content.body)
        if self.content.task_name:
            texts.append(self.content.task_name)
        return " ".join(texts)