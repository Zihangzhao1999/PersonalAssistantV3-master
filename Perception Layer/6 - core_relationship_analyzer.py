from typing import List, Dict
from ..models.event_wrapper import EventWrapper
from ..models.perceived_object import Relationship

class RelationshipAnalyzer:
    """关系分析器 - 基于通信模式构建关系"""
    
    def __init__(self):
        # 简单的关系缓存（实际应该在 Memory Layer 持久化）
        self.relationship_patterns = {}
        
    def analyze(self, event: EventWrapper, entities: List) -> List[Relationship]:
        """分析事件中的关系"""
        relationships = []
        
        # 1. 参与者之间的关系
        if len(event.participants) >= 2:
            # 发送者和接收者
            from_entity = event.actor
            for to_entity in event.participants:
                if to_entity != from_entity:
                    relationships.append(Relationship(
                        from_entity=from_entity,
                        to_entity=to_entity,
                        relationship_type="COMMUNICATES_WITH",
                        confidence=0.8,
                        evidence=f"Email communication"
                    ))
        
        # 2. 实体之间的关系
        # 例如：如果邮件中提到一个人和一个项目，建立 MENTIONS 关系
        person_entities = [e for e in entities if e.type == "PERSON"]
        project_entities = [e for e in entities if e.type in ["PROJECT_CODE", "ORGANIZATION"]]
        
        for person in person_entities:
            for project in project_entities:
                # 如果人和项目在同一文本中出现
                relationships.append(Relationship(
                    from_entity=person.text,
                    to_entity=project.text,
                    relationship_type="MENTIONS",
                    confidence=0.6,  # 较低置信度，需要更多证据
                    evidence="Co-occurrence in text"
                ))
        
        return relationships