import time
from typing import Optional
from ..models.event_wrapper import EventWrapper
from ..models.perceived_object import PerceivedObject
from ..core.language_detector import LanguageDetector
from ..core.entity_extractor import EntityExtractor
from ..core.sentiment_analyzer import SentimentAnalyzer
from ..core.relationship_analyzer import RelationshipAnalyzer
from ..core.embedding_generator import EmbeddingGenerator
from ..core.confidence_scorer import ConfidenceScorer

class PerceptionProcessor:
    """感知层处理器 - 协调各模块处理单条事件"""
    
    def __init__(self, config):
        self.config = config
        
        # 初始化各模块
        self.lang_detector = LanguageDetector(
            model_path=config.LANGUAGE_MODEL_PATH
        )
        self.entity_extractor = EntityExtractor(
            custom_dict_path=config.CUSTOM_ENTITY_PATH
        )
        self.sentiment_analyzer = SentimentAnalyzer()
        self.relationship_analyzer = RelationshipAnalyzer()
        self.embedding_generator = EmbeddingGenerator(
            model_name=config.EMBEDDING_MODEL
        )
        self.confidence_scorer = ConfidenceScorer()
        
    def process(self, event: EventWrapper) -> Optional[PerceivedObject]:
        """处理单条事件"""
        start_time = time.time()
        
        try:
            # 获取待分析文本
            text = event.get_text_for_analysis()
            
            # 1. 语言检测
            lang_result = self.lang_detector.detect(text)
            language = lang_result["language"]
            lang_confidence = lang_result["confidence"]
            
            # 2. 实体提取
            entities = self.entity_extractor.extract(text, language)
            
            # 3. 情感分析
            sentiment = self.sentiment_analyzer.analyze(text, language)
            
            # 4. 关系分析
            relationships = self.relationship_analyzer.analyze(event, entities)
            
            # 5. 向量生成
            embedding = self.embedding_generator.generate(text)
            
            # 6. 整体置信度
            overall_confidence = self.confidence_scorer.calculate_overall(
                event, lang_confidence, entities, sentiment
            )
            
            # 构建输出
            processing_time = int((time.time() - start_time) * 1000)
            
            return PerceivedObject(
                original_event_id=event.event_id,
                language=language,
                entities=entities,
                sentiment=sentiment,
                relationships=relationships,
                embedding=embedding,
                confidence=overall_confidence,
                processing_time_ms=processing_time,
                content_preview=text[:200] + "..." if len(text) > 200 else text
            )
            
        except Exception as e:
            print(f"Error processing event {event.event_id}: {e}")
            return None