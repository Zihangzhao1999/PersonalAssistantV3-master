import re
from typing import List, Dict
from datetime import datetime
import dateparser
from ..models.reasoning_models import TaskSignal
from ..context.retriever import MemoryRetriever

class TaskExtractor:
    """任务提取器 - 从文本中提取待办事项"""
    
    def __init__(self):
        self.retriever = MemoryRetriever()
        
        # 任务触发词
        self.task_triggers = {
            "follow_up": ["follow up", "check back", "circle back", "跟进", "再联系"],
            "review": ["review", "please check", "look at", "审核", "检查", "看看"],
            "approval": ["approve", "approval", "sign off", "批准", "审批", "同意"],
            "deadline": ["by", "due", "deadline", "before", "之前", "截止", "前完成"],
            "meeting": ["schedule", "meeting", "call", "安排", "会议", "开会"],
            "report": ["report", "update", "send", "汇报", "报告", "发送"]
        }
        
        # 人称代词映射（简化）
        self.pronoun_map = {
            "i": "self",
            "me": "self",
            "my": "self",
            "you": "recipient",
            "your": "recipient",
            "we": "team",
            "us": "team",
            "our": "team"
        }
        
    def extract_from_event(self, event: Dict) -> List[TaskSignal]:
        """从单个事件中提取任务"""
        content = event.get('content_preview', '')
        if not content:
            return []
            
        tasks = []
        
        # 按句子分割
        sentences = re.split(r'[.!?。！？]', content)
        
        for i, sentence in enumerate(sentences):
            sentence = sentence.strip()
            if not sentence:
                continue
                
            # 检查是否包含任务触发词
            task_type = self._detect_task_type(sentence)
            if not task_type:
                continue
                
            # 提取截止日期
            due_date = self._extract_due_date(sentence)
            
            # 提取负责人
            assignee = self._extract_assignee(sentence, event)
            
            # 计算置信度
            confidence = self._calculate_confidence(sentence, task_type)
            
            if confidence > 0.5:  # 阈值
                task = TaskSignal(
                    task_id=f"task_{datetime.utcnow().timestamp()}_{i}",
                    task_type=task_type,
                    title=sentence[:50] + "..." if len(sentence) > 50 else sentence,
                    description=sentence,
                    assignee=assignee,
                    due_date=due_date,
                    priority=self._determine_priority(sentence, due_date),
                    source_event=event.get('perception_id', ''),
                    confidence=confidence
                )
                tasks.append(task)
                
        return tasks
    
    def scan_recent_events(self, hours_back: int = 24) -> List[TaskSignal]:
        """扫描最近的事件，提取任务"""
        recent_events = self.retriever.get_recent_events(hours=hours_back)
        all_tasks = []
        
        for event in recent_events:
            tasks = self.extract_from_event(event)
            all_tasks.extend(tasks)
            
        return all_tasks
    
    def _detect_task_type(self, sentence: str) -> str:
        """检测任务类型"""
        sentence_lower = sentence.lower()
        
        for task_type, triggers in self.task_triggers.items():
            for trigger in triggers:
                if trigger in sentence_lower:
                    return task_type
                    
        return None
    
    def _extract_due_date(self, sentence: str) -> Optional[datetime]:
        """提取截止日期"""
        # 简单规则：找 "by Friday", "due Monday" 等
        date_patterns = [
            r'by\s+(\w+\s+\d{1,2}(?:st|nd|rd|th)?)',
            r'due\s+(\w+\s+\d{1,2}(?:st|nd|rd|th)?)',
            r'before\s+(\w+\s+\d{1,2}(?:st|nd|rd|th)?)',
            r'(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?',
        ]
        
        for pattern in date_patterns:
            match = re.search(pattern, sentence, re.IGNORECASE)
            if match:
                date_str = match.group(0)
                parsed = dateparser.parse(date_str)
                if parsed:
                    return parsed
                    
        return None
    
    def _extract_assignee(self, sentence: str, event: Dict) -> Optional[str]:
        """提取负责人"""
        sentence_lower = sentence.lower()
        
        # 检查是否有明确的人名
        entities = event.get('entities', [])
        persons = [e['text'] for e in entities if e.get('type') == 'PERSON']
        
        if persons:
            # 看句子中是否提到这些人
            for person in persons:
                if person.lower() in sentence_lower:
                    return person
                    
        # 检查代词
        words = sentence_lower.split()
        for word in words[:5]:  # 只看前几个词
            if word in self.pronoun_map:
                mapping = self.pronoun_map[word]
                if mapping == "self":
                    return event.get('actor')  # 发送者自己
                elif mapping == "recipient":
                    # 取第一个参与者
                    participants = event.get('participants', [])
                    if participants:
                        return participants[0]
                        
        return None
    
    def _calculate_confidence(self, sentence: str, task_type: str) -> float:
        """计算置信度"""
        confidence = 0.6  # 基础分
        
        # 句子越长越可能是真实任务
        if len(sentence) > 30:
            confidence += 0.1
            
        # 有截止日期加分
        if self._extract_due_date(sentence):
            confidence += 0.2
            
        # 有明确负责人加分
        if "please" in sentence.lower() or "pls" in sentence.lower():
            confidence += 0.1
            
        return min(confidence, 1.0)
    
    def _determine_priority(self, sentence: str, due_date: Optional[datetime]) -> str:
        """确定优先级"""
        sentence_lower = sentence.lower()
        
        # 紧急词
        urgent_words = ["urgent", "asap", "immediately", "紧急", "立刻"]
        for word in urgent_words:
            if word in sentence_lower:
                return "high"
                
        # 有截止日期且很近
        if due_date:
            days_until = (due_date - datetime.utcnow()).days
            if days_until < 2:
                return "high"
            elif days_until < 5:
                return "medium"
                
        return "low"