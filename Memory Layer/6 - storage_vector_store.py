import chromadb
from chromadb.config import Settings
from typing import List, Optional, Dict, Any
from datetime import datetime
import uuid
from ..models.perceived_object import PerceivedObject
from ..models.query_models import VectorSearchResult

class VectorStore:
    """向量存储 - 基于 ChromaDB"""
    
    def __init__(self, persist_directory: str = "data/chromadb"):
        self.client = chromadb.Client(Settings(
            chroma_db_impl="duckdb+parquet",
            persist_directory=persist_directory
        ))
        
        # 创建或获取集合
        self.collection = self.client.get_or_create_collection(
            name="perceived_objects",
            metadata={"hnsw:space": "cosine"}  # 余弦相似度
        )
        
    def add(self, perceived_obj: PerceivedObject):
        """添加一个感知对象到向量库"""
        if not perceived_obj.embedding:
            return
            
        # 准备元数据
        metadata = {
            "perception_id": perceived_obj.perception_id,
            "original_event_id": perceived_obj.original_event_id,
            "language": perceived_obj.language,
            "timestamp": perceived_obj.timestamp.isoformat(),
            "confidence": perceived_obj.confidence,
            "content_preview": perceived_obj.content_preview or "",
            "entity_types": ",".join(set(e.type for e in perceived_obj.entities)),
            "sentiment_polarity": perceived_obj.sentiment.polarity if perceived_obj.sentiment else 0.5,
        }
        
        # 添加到 ChromaDB
        self.collection.add(
            embeddings=[perceived_obj.embedding.vector],
            metadatas=[metadata],
            ids=[perceived_obj.perception_id]
        )
        
    def add_batch(self, perceived_objs: List[PerceivedObject]):
        """批量添加"""
        embeddings = []
        metadatas = []
        ids = []
        
        for obj in perceived_objs:
            if not obj.embedding:
                continue
                
            embeddings.append(obj.embedding.vector)
            metadatas.append({
                "perception_id": obj.perception_id,
                "original_event_id": obj.original_event_id,
                "language": obj.language,
                "timestamp": obj.timestamp.isoformat(),
                "confidence": obj.confidence,
                "content_preview": obj.content_preview or "",
                "entity_types": ",".join(set(e.type for e in obj.entities)),
            })
            ids.append(obj.perception_id)
        
        if embeddings:
            self.collection.add(
                embeddings=embeddings,
                metadatas=metadatas,
                ids=ids
            )
    
    def similarity_search(
        self, 
        query_vector: List[float], 
        top_k: int = 10,
        filter: Optional[Dict] = None
    ) -> List[VectorSearchResult]:
        """相似性搜索"""
        results = self.collection.query(
            query_embeddings=[query_vector],
            n_results=top_k,
            where=filter
        )
        
        # 格式化结果
        formatted = []
        if results['ids'] and results['ids'][0]:
            for i, perception_id in enumerate(results['ids'][0]):
                metadata = results['metadatas'][0][i]
                distance = results['distances'][0][i] if 'distances' in results else 0
                similarity = 1 - distance  # 余弦距离转相似度
                
                formatted.append(VectorSearchResult(
                    perception_id=perception_id,
                    similarity_score=float(similarity),
                    content_preview=metadata.get('content_preview', ''),
                    timestamp=datetime.fromisoformat(metadata.get('timestamp', '2000-01-01')),
                    entities=[],  # 需要从 document_store 补充
                ))
        
        return formatted
    
    def delete_old(self, before: datetime):
        """删除指定时间之前的数据"""
        # ChromaDB 不支持按时间批量删除，需要查询后逐个删除
        # 这里简化处理，实际可用用定期重建索引策略
        pass