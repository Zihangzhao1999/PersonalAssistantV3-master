import re
from typing import List, Dict
from collections import Counter
import math
from ..models.reasoning_models import BriefingSection, StrategicBriefing
from ..context.retriever import MemoryRetriever

class Summarizer:
    """摘要生成器 - 基于 TextRank 算法（无监督）"""
    
    def __init__(self):
        self.retriever = MemoryRetriever()
        
    def generate_briefing(self, 
                         time_period: str = "day",  # day, week, month
                         focus_areas: List[str] = None) -> StrategicBriefing:
        """生成战略简报"""
        # 确定时间范围
        hours = {"day": 24, "week": 168, "month": 720}[time_period]
        
        # 获取相关事件
        events = self.retriever.get_recent_events(hours=hours, limit=500)
        
        if not events:
            return self._empty_briefing(time_period)
        
        # 分类事件
        sections = []
        
        # 重要事件摘要
        important_events = self._extract_important_events(events)
        if important_events:
            sections.append(BriefingSection(
                title="关键事件",
                content=self._summarize_events(important_events[:5]),
                importance=0.9,
                source_ids=[e['perception_id'] for e in important_events[:5]]
            ))
        
        # 项目进展
        project_events = [e for e in events if any(
            ent['type'] in ['PROJECT_CODE', 'ORG'] 
            for ent in e.get('entities', [])
        )]
        if project_events:
            sections.append(BriefingSection(
                title="项目动态",
                content=self._summarize_project_updates(project_events),
                importance=0.8
            ))
        
        # 客户相关
        customer_events = [e for e in events if any(
            'customer' in e.get('content_preview', '').lower() or
            ent['type'] == 'PERSON' for ent in e.get('entities', [])
        )]
        if customer_events:
            sections.append(BriefingSection(
                title="客户沟通",
                content=self._summarize_customer_interactions(customer_events),
                importance=0.7
            ))
        
        # 生成总体摘要
        all_content = " ".join([e.get('content_preview', '') for e in events[:20]])
        summary = self._textrank_summarize(all_content, num_sentences=3)
        
        return StrategicBriefing(
            briefing_id=f"brief_{datetime.utcnow().strftime('%Y%m%d')}",
            title=f"{time_period.capitalize()}ly Strategic Briefing",
            date=datetime.utcnow(),
            summary=summary,
            sections=sections
        )
    
    def _textrank_summarize(self, text: str, num_sentences: int = 3) -> str:
        """TextRank 算法提取摘要"""
        if not text:
            return ""
            
        # 分句
        sentences = re.split(r'[.!?。！？]', text)
        sentences = [s.strip() for s in sentences if len(s.strip()) > 10]
        
        if len(sentences) <= num_sentences:
            return " ".join(sentences)
        
        # 分词（简单按空格分）
        words_list = [s.lower().split() for s in sentences]
        
        # 构建词频矩阵
        all_words = [word for words in words_list for word in words]
        word_freq = Counter(all_words)
        
        # 计算句子相似度（简化版）
        sentence_scores = []
        for i, words in enumerate(words_list):
            score = 0
            for word in words:
                score += word_freq.get(word, 0)
            sentence_scores.append((i, score / len(words)))
        
        # 取分最高的句子
        top_sentences = sorted(sentence_scores, key=lambda x: x[1], reverse=True)[:num_sentences]
        top_sentences.sort()  # 按原文顺序
        
        summary = " ".join([sentences[i] for i, _ in top_sentences])
        
        return summary
    
    def _extract_important_events(self, events: List[Dict]) -> List[Dict]:
        """提取重要事件"""
        scored = []
        
        for event in events:
            score = 0
            
            # 有高风险
            # TODO: 调用风险检测
            
            # 情绪强烈
            sentiment = event.get('sentiment', {})
            if sentiment:
                polarity = sentiment.get('polarity', 0.5)
                urgency = sentiment.get('urgency', 0)
                score += abs(polarity - 0.5) * 2  # 偏离中性越多越好
                score += urgency
            
            # 涉及重要人物
            entities = event.get('entities', [])
            if any(e['type'] == 'PERSON' for e in entities):
                score += 0.3
                
            scored.append((score, event))
        
        scored.sort(reverse=True)
        return [e for _, e in scored[:10]]
    
    def _summarize_events(self, events: List[Dict]) -> str:
        """总结事件列表"""
        if not events:
            return "无重要事件"
            
        lines = []
        for e in events:
            preview = e.get('content_preview', '')[:100]
            lines.append(f"- {preview}...")
            
        return "\n".join(lines)
    
    def _summarize_project_updates(self, events: List[Dict]) -> str:
        """总结项目更新"""
        # 提取项目名
        projects = set()
        for e in events:
            for ent in e.get('entities', []):
                if ent['type'] in ['PROJECT_CODE', 'ORG']:
                    projects.add(ent['text'])
        
        if not projects:
            return "无明确项目更新"
            
        return f"涉及 {len(projects)} 个项目的最新进展，包括：{', '.join(list(projects)[:5])}"
    
    def _summarize_customer_interactions(self, events: List[Dict]) -> str:
        """总结客户互动"""
        sentiment_scores = []
        for e in events:
            sentiment = e.get('sentiment', {})
            if sentiment:
                sentiment_scores.append(sentiment.get('polarity', 0.5))
        
        avg_sentiment = sum(sentiment_scores) / len(sentiment_scores) if sentiment_scores else 0.5
        
        if avg_sentiment > 0.7:
            mood = "积极"
        elif avg_sentiment < 0.3:
            mood = "消极"
        else:
            mood = "中性"
            
        return f"过去期间共有 {len(events)} 次客户互动，整体情绪{mood}"
    
    def _empty_briefing(self, time_period: str) -> StrategicBriefing:
        """返回空简报"""
        return StrategicBriefing(
            briefing_id=f"brief_{datetime.utcnow().strftime('%Y%m%d')}",
            title=f"{time_period.capitalize()}ly Strategic Briefing",
            date=datetime.utcnow(),
            summary="无足够数据生成简报",
            sections=[]
        )