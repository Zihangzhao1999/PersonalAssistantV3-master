from sentence_transformers import SentenceTransformer
import numpy as np
from typing import List
from ..models.perceived_object import Embedding

class EmbeddingGenerator:
    """向量生成器 - 使用 sentence-transformers"""
    
    def __init__(self, model_name: str = "all-MiniLM-L6-v2"):
        self.model_name = model_name
        self.model = SentenceTransformer(model_name)
        self.dimensions = self.model.get_sentence_embedding_dimension()
        self.version = "1.0"
        
    def generate(self, text: str) -> Embedding:
        """生成文本向量"""
        if not text or not text.strip():
            # 返回零向量
            return Embedding(
                vector=[0.0] * self.dimensions,
                model=self.model_name,
                version=self.version,
                dimensions=self.dimensions
            )
        
        # 限制长度
        if len(text) > 10000:
            text = text[:10000]
        
        # 生成向量
        vector = self.model.encode(text, normalize_embeddings=True)
        
        return Embedding(
            vector=vector.tolist(),
            model=self.model_name,
            version=self.version,
            dimensions=self.dimensions
        )