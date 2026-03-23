import re
from typing import List, Dict, Optional
import math
from collections import Counter
from ..models.reasoning_models import KnowledgeAnswer
from ..context.retriever import MemoryRetriever

class QAEngine:
    """问答引擎 - 基于 BM25 + 向量检索"""
    
    def __init__(self):
        self.retriever = MemoryRetriever()
        
    def answer(self, question: str, user_id: Optional[str] = None) -> KnowledgeAnswer:
        """回答问题"""
        # 1. 理解问题类型
        q_type = self._classify_question(question)
        
        # 2. 检索相关文档
        documents = self._retrieve_documents(question, q_type)
        
        if not documents:
            return KnowledgeAnswer(
                answer_id=f"ans_{datetime.utcnow().timestamp()}",
                question=question,
                answer="抱歉，我没有找到相关信息。",
                confidence=0.0,
                sources=[]
            )
        
        # 3. 提取答案
        if q_type == "fact":
            answer, confidence, sources = self._extract_fact_answer(question, documents)
        elif q_type == "list":
            answer, confidence, sources = self._extract_list_answer(question, documents)
        elif q_type == "summary":
            answer, confidence, sources = self._extract_summary_answer(question, documents)
        else:
            answer, confidence, sources = self._extract_general_answer(question, documents)
        
        # 4. 生成后续问题
        follow_ups = self._generate_follow_ups(question, answer)
        
        return KnowledgeAnswer(
            answer_id=f"ans_{datetime.utcnow().timestamp()}",
            question=question,
            answer=answer,
            confidence=confidence,
            sources=sources,
            follow_up_questions=follow_ups
        )
    
    def _classify_question(self, question: str) -> str:
        """分类问题类型"""
        q_lower = question.lower()
        
        # 事实型问题
        if any(word in q_lower for word in ["what is", "who is", "when did", "where is"]):
            return "fact"
            
        # 列表型问题
        if any(word in q_lower for word in ["list", "what are", "who are"]):
            return "list"
            
        # 摘要型问题
        if any(word in q_lower for word in ["summary", "overview", "summarize", "总结", "概述"]):
            return "summary"
            
        return "general"
    
    def _retrieve_documents(self, question: str, q_type: str, limit: int = 10) -> List[Dict]:
        """检索相关文档"""
        # 1. 提取关键词
        keywords = self._extract_keywords(question)
        
        # 2. 结构化搜索
        documents = self.retriever.search_structured(
            keywords=keywords,
            limit=limit
        )
        
        return documents
    
    def _extract_keywords(self, text: str) -> List[str]:
        """提取关键词（简单实现）"""
        # 去掉停用词
        stopwords = {"what", "is", "are", "the", "a", "an", "in", "on", "at", "for", "to", "of"}
        words = re.findall(r'\b\w+\b', text.lower())
        keywords = [w for w in words if w not in stopwords and len(w) > 2]
        
        return keywords[:5]
    
    def _extract_fact_answer(self, question: str, documents: List[Dict]) -> tuple:
        """提取事实型答案"""
        # 找包含答案的句子
        candidates = []
        
        for doc in documents:
            content = doc.get('content_preview', '')
            sentences = re.split(r'[.!?。！？]', content)
            
            for sent in sentences:
                # 计算句子与问题的相关性
                relevance = self._calculate_relevance(question, sent)
                if relevance > 0.3:
                    candidates.append((relevance, sent, doc))
        
        if not candidates:
            return "未找到确切答案", 0.2, []
        
        # 选最相关的
        candidates.sort(reverse=True)
        best_rel, best_sent, best_doc = candidates[0]
        
        return best_sent, best_rel, [best_doc]
    
    def _extract_list_answer(self, question: str, documents: List[Dict]) -> tuple:
        """提取列表型答案"""
        items = set()
        sources = []
        
        for doc in documents:
            content = doc.get('content_preview', '')
            
            # 尝试找列表项
            # 简单实现：找带编号或项目符号的行
            lines = content.split('\n')
            for line in lines:
                line = line.strip()
                if line.startswith(('- ', '* ', '1. ', '2. ')):
                    items.add(line)
                    sources.append(doc)
        
        if items:
            answer = "\n".join(list(items)[:10])
            return answer, 0.7, sources[:5]
        
        return "未找到列表信息", 0.3, []
    
    def _extract_summary_answer(self, question: str, documents: List[Dict]) -> tuple:
        """提取摘要型答案"""
        if not documents:
            return "无相关信息", 0.0, []
        
        # 取前3个文档的内容作为摘要基础
        content = " ".join([d.get('content_preview', '') for d in documents[:3]])
        
        # 简单的摘取前3句
        sentences = re.split(r'[.!?。！？]', content)
        sentences = [s.strip() for s in sentences if len(s.strip()) > 20][:3]
        
        summary = " ".join(sentences)
        return summary, 0.6, documents[:3]
    
    def _extract_general_answer(self, question: str, documents: List[Dict]) -> tuple:
        """提取通用答案"""
        if not documents:
            return "未找到相关信息", 0.0, []
        
        # 找最相关的文档
        best_doc = None
        best_score = 0
        
        for doc in documents:
            content = doc.get('content_preview', '')
            score = self._calculate_relevance(question, content)
            if score > best_score:
                best_score = score
                best_doc = doc
        
        if best_doc and best_score > 0.3:
            # 返回最相关的部分
            content = best_doc.get('content_preview', '')
            sentences = re.split(r'[.!?。！？]', content)
            best_sent = max(sentences, 
                          key=lambda s: self._calculate_relevance(question, s))
            return best_sent, best_score, [best_doc]
        
        return "未找到确切答案", 0.2, []
    
    def _calculate_relevance(self, question: str, text: str) -> float:
        """计算问题与文本的相关性"""
        q_words = set(self._extract_keywords(question))
        t_words = set(self._extract_keywords(text))
        
        if not q_words or not t_words:
            return 0
            
        # Jaccard 相似度
        intersection = q_words.intersection(t_words)
        union = q_words.union(t_words)
        
        return len(intersection) / len(union)
    
    def _generate_follow_ups(self, question: str, answer: str) -> List[str]:
        """生成后续问题建议"""
        # 简单规则
        q_lower = question.lower()
        
        if "project" in q_lower or "项目" in q_lower:
            return [
                "这个项目的截止日期是什么？",
                "谁负责这个项目？",
                "项目目前有什么风险？"
            ]
        elif "customer" in q_lower or "客户" in q_lower:
            return [
                "这个客户最近有什么沟通？",
                "客户满意度如何？",
                "有没有客户投诉？"
            ]
        else:
            return [
                "想了解更详细的信息吗？",
                "需要我总结最近的相关动态吗？",
                "要查看原始文档吗？"
            ]