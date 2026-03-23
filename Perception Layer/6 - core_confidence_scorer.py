from typing import List
from ..models.event_wrapper import EventWrapper
from ..models.perceived_object import Entity, Sentiment

class ConfidenceScorer:
    """置信度计算器 - 综合各模块置信度"""
    
    def calculate_overall(
        self,
        event: EventWrapper,
        language_confidence: float,
        entities: List[Entity],
        sentiment: Sentiment
    ) -> float:
        """计算整体置信度"""
        scores = []
        
        # 1. 语言检测置信度
        scores.append(language_confidence)
        
        # 2. 实体提取置信度
        if entities:
            avg_entity_confidence = sum(e.confidence for e in entities) / len(entities)
            scores.append(avg_entity_confidence)
        
        # 3. 情感分析置信度
        if sentiment:
            scores.append(sentiment.confidence)
        
        # 4. 事件本身的质量
        text = event.get_text_for_analysis()
        if len(text) > 50:
            scores.append(0.9)  # 长文本更可靠
        elif len(text) > 10:
            scores.append(0.7)
        else:
            scores.append(0.4)
        
        # 加权平均
        if not scores:
            return 0.5
            
        weights = [0.2, 0.3, 0.3, 0.2]  # 可根据需要调整
        weighted_sum = sum(s * w for s, w in zip(scores, weights[:len(scores)]))
        total_weight = sum(weights[:len(scores)])
        
        return round(weighted_sum / total_weight, 3)