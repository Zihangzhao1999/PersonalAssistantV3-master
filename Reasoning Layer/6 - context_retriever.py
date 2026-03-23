import requests
from typing import List, Dict, Optional
from datetime import datetime, timedelta
from ..config.settings import settings

class MemoryRetriever:
    """从 Memory Layer 检索上下文"""
    
    def __init__(self):
        self.memory_api_url = settings.MEMORY_API_URL
        
    def search_vector(self, query_vector: List[float], top_k: int = 10) -> List[Dict]:
        """向量相似性搜索"""
        response = requests.post(
            f"{self.memory_api_url}/search/vector",
            json={
                "query_vector": query_vector,
                "top_k": top_k
            }
        )
        if response.status_code == 200:
            return response.json().get("results", [])
        return []
    
    def search_structured(self, 
                         entity_type: Optional[str] = None,
                         date_from: Optional[datetime] = None,
                         date_to: Optional[datetime] = None,
                         keywords: Optional[List[str]] = None,
                         limit: int = 100) -> List[Dict]:
        """结构化搜索"""
        params = {
            "entity_type": entity_type,
            "date_from": date_from.isoformat() if date_from else None,
            "date_to": date_to.isoformat() if date_to else None,
            "keywords": keywords,
            "limit": limit
        }
        response = requests.post(
            f"{self.memory_api_url}/search/structured",
            json=params
        )
        if response.status_code == 200:
            return response.json().get("results", [])
        return []
    
    def search_graph(self, entity_text: str, max_depth: int = 2) -> Dict:
        """图查询"""
        response = requests.post(
            f"{self.memory_api_url}/search/graph",
            json={
                "entity_text": entity_text,
                "max_depth": max_depth
            }
        )
        if response.status_code == 200:
            return response.json()
        return {"center": None, "related": []}
    
    def get_recent_events(self, hours: int = 24, limit: int = 50) -> List[Dict]:
        """获取最近的事件"""
        date_from = datetime.utcnow() - timedelta(hours=hours)
        return self.search_structured(
            date_from=date_from,
            limit=limit
        )
    
    def get_entity_profile(self, entity_text: str) -> Dict:
        """获取实体画像"""
        # 获取实体相关信息
        graph_data = self.search_graph(entity_text, max_depth=1)
        
        # 获取提及该实体的事件
        events = self.search_structured(
            keywords=[entity_text],
            limit=20
        )
        
        return {
            "entity": graph_data.get("center"),
            "related": graph_data.get("related", []),
            "recent_mentions": len(events),
            "latest_events": events[:5]
        }