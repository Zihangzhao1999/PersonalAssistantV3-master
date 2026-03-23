import redis
import json
from ..models.perceived_object import PerceivedObject
from ..config.settings import settings

class PerceivedObjectProducer:
    """生产者 - 输出 PerceivedObject 到 Memory Layer"""
    
    def __init__(self):
        self.redis_client = redis.Redis.from_url(settings.OUTPUT_REDIS_URL)
        self.stream = settings.OUTPUT_REDIS_STREAM
        self.max_stream_len = settings.OUTPUT_MAX_STREAM_LEN
        
    def publish(self, perceived_obj: PerceivedObject):
        """发布单个对象"""
        try:
            # 转换为 JSON
            data = perceived_obj.model_dump_json()
            
            # 发布到 Redis Stream
            self.redis_client.xadd(
                self.stream,
                {"data": data},
                maxlen=self.max_stream_len
            )
            
            # 调试输出
            if settings.DEBUG:
                print(f"Published: {perceived_obj.perception_id} - "
                      f"entities: {len(perceived_obj.entities)}")
                      
        except Exception as e:
            print(f"Error publishing perception {perceived_obj.perception_id}: {e}")
            
    def publish_batch(self, perceived_objs: List[PerceivedObject]):
        """批量发布"""
        pipeline = self.redis_client.pipeline()
        
        for obj in perceived_objs:
            data = obj.model_dump_json()
            pipeline.xadd(self.stream, {"data": data}, maxlen=self.max_stream_len)
            
        try:
            pipeline.execute()
        except Exception as e:
            print(f"Error publishing batch: {e}")