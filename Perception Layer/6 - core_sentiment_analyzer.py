from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
from snownlp import SnowNLP
import re
from typing import Dict
from ..models.perceived_object import Sentiment

class SentimentAnalyzer:
    """情感分析器 - VADER(英) + SnowNLP(中) + 规则"""
    
    def __init__(self):
        # 英文情感
        self.vader = SentimentIntensityAnalyzer()
        
        # 紧急词库
        self.urgency_words_en = {
            'asap', 'urgent', 'immediately', 'deadline', 'due',
            'emergency', 'critical', 'priority', 'right away',
            'time-sensitive', 'expedite', 'rush'
        }
        
        self.urgency_words_zh = {
            '紧急', '立刻', '马上', '截止', '尽快', '迫在眉睫',
            '优先', '加急', '刻不容缓', '立即', '当即'
        }
        
        # frustration词库
        self.frustration_words_en = {
            'frustrated', 'disappointed', 'angry', 'unhappy',
            'annoyed', 'upset', 'furious', 'irritated',
            'dissatisfied', 'concerned', 'worried'
        }
        
        self.frustration_words_zh = {
            '失望', '生气', '不满', '糟糕', '差劲',
            '恼火', '愤怒', '担心', '忧虑', '不安'
        }
        
    def analyze(self, text: str, language: str = "en") -> Sentiment:
        """分析文本情感"""
        if not text or not text.strip():
            return Sentiment(
                polarity=0.5,
                urgency=0.0,
                frustration=0.0,
                formality=0.5,
                confidence=0.0
            )
        
        text_lower = text.lower()
        
        # 1. 极性分析
        if language == "en":
            scores = self.vader.polarity_scores(text)
            # VADER 返回 pos/neg/neu，将 pos 转为 0-1 极性
            polarity = (scores['pos'] + 1) / 2  # 简单转换
        else:
            try:
                s = SnowNLP(text)
                polarity = s.sentiments  # 0-1
            except:
                polarity = 0.5
        
        # 2. 紧急度分析
        if language == "en":
            urgency = sum(1 for word in self.urgency_words_en 
                         if word in text_lower) / 10
        else:
            urgency = sum(1 for word in self.urgency_words_zh 
                         if word in text) / 10
        urgency = min(urgency, 1.0)
        
        # 3. frustration分析
        if language == "en":
            frustration = sum(1 for word in self.frustration_words_en 
                             if word in text_lower) / 10
        else:
            frustration = sum(1 for word in self.frustration_words_zh 
                             if word in text) / 10
        frustration = min(frustration, 1.0)
        
        # 4. 正式程度（基于标点符号和长词比例）
        sentences = re.split(r'[.!?。！？]', text)
        avg_sentence_len = sum(len(s.split()) for s in sentences) / max(len(sentences), 1)
        
        # 长词比例（英文>6字符，中文>2字符）
        if language == "en":
            words = text.split()
            long_words = sum(1 for w in words if len(w) > 6)
            formality = long_words / max(len(words), 1)
        else:
            # 中文：正式文本通常有更多成语/专业术语
            # 简单用标点符号密度
            punctuation = sum(1 for c in text if c in '，。！？；：“”《》')
            formality = min(punctuation / max(len(text), 1) * 10, 1.0)
        
        # 整体置信度
        confidence = 0.7  # 规则系统基础置信度
        if len(text) > 100:
            confidence += 0.1  # 长文本更可靠
        if language == "en" and polarity != 0.5:
            confidence += 0.1  # VADER 检测到情感
        
        return Sentiment(
            polarity=round(polarity, 3),
            urgency=round(urgency, 3),
            frustration=round(frustration, 3),
            formality=round(formality, 3),
            confidence=round(min(confidence, 1.0), 3)
        )