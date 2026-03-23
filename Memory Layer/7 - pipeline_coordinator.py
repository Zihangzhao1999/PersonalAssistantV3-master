import time
from typing import List
from ..models.perceived_object import PerceivedObject
from ..storage.vector_store import VectorStore
from ..storage.graph_store import GraphStore
from ..storage.document_store import DocumentStore
from ..storage.cache import Cache
from ..config.settings import settings

class StorageCoordinator:
    """存储协调器 - 负责将数据写入所有存储引擎"""
    
    def __init__(self):
        self.vector_store = VectorStore(settings.VECTOR_STORE_PATH)
        self.graph_store = GraphStore(settings.GRAPH_STORE_PATH)
        self.document_store = DocumentStore(settings.DOCUMENT_STORE_PATH)
        self.cache = Cache(settings.REDIS_URL)
        
    def process_batch(self, perceived_objs: List[PerceivedObject]):
        """处理一批数据"""
        start_time = time.time()
        
        print(f"Storing {len(perceived_objs)} objects...")
        
        # 1. 写入向量库
        self.vector_store.add_batch(perceived_objs)
        
        # 2. 写入图库
        for obj in perceived_objs:
            self.graph_store.add(obj)
        
        # 3. 写入文档库
        self.document_store.add_batch(perceived_objs)
        
        # 4. 清除相关缓存
        self.cache.clear_pattern("query:*")
        
        elapsed = (time.time() - start_time) * 1000
        print(f"Stored {len(perceived_objs)} objects in {elapsed:.0f}ms")
        
    def process_single(self, perceived_obj: PerceivedObject):
        """处理单条数据"""
        self.process_batch([perceived_obj])