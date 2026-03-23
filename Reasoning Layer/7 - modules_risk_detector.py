from typing import List, Dict, Optional
from datetime import datetime, timedelta
import re
from ..models.reasoning_models import RiskIndicator
from ..context.retriever import MemoryRetriever

class RiskDetector:
    """风险检测器 - 基于规则和简单统计"""
    
    def __init__(self):
        self.retriever = MemoryRetriever()
        
        # 风险规则配置
        self.rules = {
            "project_delay": {
                "keywords": ["delay", "behind", "slip", "延期", "延迟", "滞后"],
                "sentiment_threshold": 0.3,  # 负面情感阈值
                "urgency_threshold": 0.6,     # 紧急度阈值
                "time_window_hours": 72
            },
            "customer_churn": {
                "keywords": ["cancel", "unhappy", "dissatisfied", "取消", "不满", "投诉"],
                "frustration_threshold": 0.5,
                "mention_count_threshold": 3,
                "time_window_days": 7
            },
            "employee_risk": {
                "keywords": ["resign", "leave", "burnout", "辞职", "离职", "压力大"],
                "sentiment_trend_days": 30,
                "communication_decline_threshold": 0.5
            },
            "compliance": {
                "keywords": ["GDPR", "contract", "deadline", "合规", "合同", "截止"],
                "deadline_approaching_days": 7
            }
        }
        
    def scan_for_risks(self, hours_back: int = 24) -> List[RiskIndicator]:
        """扫描最近的事件，检测风险"""
        recent_events = self.retriever.get_recent_events(hours=hours_back)
        risks = []
        
        for event in recent_events:
            # 检测项目延期风险
            if self._is_project_delay_risk(event):
                risks.append(self._build_project_delay_risk(event))
                
            # 检测客户流失风险
            if self._is_customer_churn_risk(event):
                risks.append(self._build_customer_churn_risk(event))
                
            # 检测员工风险
            if self._is_employee_risk(event):
                risks.append(self._build_employee_risk(event))
                
            # 检测合规风险
            if self._is_compliance_risk(event):
                risks.append(self._build_compliance_risk(event))
        
        # 去重（相同实体+风险类型）
        risks = self._deduplicate_risks(risks)
        
        return risks
    
    def _is_project_delay_risk(self, event: Dict) -> bool:
        """检测项目延期风险"""
        content = event.get('content_preview', '').lower()
        rule = self.rules["project_delay"]
        
        # 关键词匹配
        has_keyword = any(kw in content for kw in rule["keywords"])
        if not has_keyword:
            return False
            
        # 情感检查
        sentiment = event.get('sentiment', {})
        if sentiment.get('polarity', 0.5) > rule["sentiment_threshold"]:
            return False  # 正面情感不算风险
            
        # 紧急度检查
        if sentiment.get('urgency', 0) < rule["urgency_threshold"]:
            return False
            
        return True
    
    def _is_customer_churn_risk(self, event: Dict) -> bool:
        """检测客户流失风险"""
        content = event.get('content_preview', '').lower()
        rule = self.rules["customer_churn"]
        
        has_keyword = any(kw in content for kw in rule["keywords"])
        if not has_keyword:
            return False
            
        sentiment = event.get('sentiment', {})
        if sentiment.get('frustration', 0) < rule["frustration_threshold"]:
            return False
            
        # 检查该客户近期提及次数
        # 简化实现
        return True
    
    def _is_employee_risk(self, event: Dict) -> bool:
        """检测员工风险"""
        content = event.get('content_preview', '').lower()
        rule = self.rules["employee_risk"]
        
        return any(kw in content for kw in rule["keywords"])
    
    def _is_compliance_risk(self, event: Dict) -> bool:
        """检测合规风险"""
        content = event.get('content_preview', '').lower()
        rule = self.rules["compliance"]
        
        return any(kw in content for kw in rule["keywords"])
    
    def _build_project_delay_risk(self, event: Dict) -> RiskIndicator:
        """构建项目延期风险"""
        # 提取项目名称
        entities = event.get('entities', [])
        project_names = [e['text'] for e in entities if e['type'] in ['PROJECT_CODE', 'ORG']]
        
        return RiskIndicator(
            risk_id=f"risk_{datetime.utcnow().timestamp()}",
            risk_type="project_delay",
            level="medium",
            score=0.7,
            description="项目可能延期，检测到相关关键词和负面情绪",
            related_entities=project_names[:3],
            evidence=[event.get('perception_id', '')],
            detected_at=datetime.utcnow()
        )
    
    def _build_customer_churn_risk(self, event: Dict) -> RiskIndicator:
        """构建客户流失风险"""
        return RiskIndicator(
            risk_id=f"risk_{datetime.utcnow().timestamp()}",
            risk_type="customer_churn",
            level="medium",
            score=0.65,
            description="客户可能流失，检测到不满情绪",
            related_entities=[],
            evidence=[event.get('perception_id', '')],
            detected_at=datetime.utcnow()
        )
    
    def _build_employee_risk(self, event: Dict) -> RiskIndicator:
        """构建员工风险"""
        return RiskIndicator(
            risk_id=f"risk_{datetime.utcnow().timestamp()}",
            risk_type="employee_risk",
            level="low",
            score=0.5,
            description="员工风险信号",
            related_entities=[],
            evidence=[event.get('perception_id', '')],
            detected_at=datetime.utcnow()
        )
    
    def _build_compliance_risk(self, event: Dict) -> RiskIndicator:
        """构建合规风险"""
        return RiskIndicator(
            risk_id=f"risk_{datetime.utcnow().timestamp()}",
            risk_type="compliance",
            level="medium",
            score=0.6,
            description="合规相关事项需关注",
            related_entities=[],
            evidence=[event.get('perception_id', '')],
            detected_at=datetime.utcnow()
        )
    
    def _deduplicate_risks(self, risks: List[RiskIndicator]) -> List[RiskIndicator]:
        """风险去重"""
        seen = set()
        unique = []
        
        for risk in risks:
            # 用 (risk_type, 第一个实体) 作为去重键
            key = (risk.risk_type, tuple(risk.related_entities) if risk.related_entities else '')
            if key not in seen:
                seen.add(key)
                unique.append(risk)
                
        return unique