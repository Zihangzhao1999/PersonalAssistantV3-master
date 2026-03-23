import redis
import json
from typing import Generator, List
from ..models.perceived_object import PerceivedObject
from ..config.settings import settings

class PerceivedObjectConsumer:
    """消费者 - 从 Redis Stream 读取 Perception Layer 的输出"""
    
    def __init__(self):
        self.redis_client = redis.Redis.from_url(settings.INPUT_REDIS_URL)
        self.stream = settings.INPUT_REDIS_STREAM
        self.consumer_group = settings.INPUT_CONSUMER_GROUP
        self.consumer_name = settings.INPUT_CONSUMER_NAME
        self.batch_size = settings.BATCH_SIZE
        
        self._ensure_consumer_group()
        
    def _ensure_consumer_group(self):
        """确保消费组存在"""
        try:
            self.redis_client.xgroup_create(
                self.stream,
                self.consumer_group,
                id='0',
                mkstream=True
            )
        except redis.exceptions.ResponseError:
            pass
            
    def consume_batch(self) -> Generator[List[PerceivedObject], None, None]:
        """批量消费"""
        while True:
            messages = self.redis_client.xreadgroup(
                self.consumer_group,
                self.consumer_name,
                {self.stream: '>'},
                count=self.batch_size,
                block=5000
            )
            
            if not messages:
                yield []
                continue
                
            perceived_objs = []
            message_ids = []
            
            for stream, stream_messages in messages:
                for message_id, message_data in stream_messages:
                    try:
                        data = json.loads(message_data[b'data'].decode())
                        perceived_obj = PerceivedObject(**data)
                        perceived_objs.append(perceived_obj)
                        message_ids.append(message_id)
                    except Exception as e:
                        print(f"Error parsing message {message_id}: {e}")
                        self.redis_client.xack(self.stream, self.consumer_group, message_id)
            
            if perceived_objs:
                yield perceived_objs
                self.redis_client.xack(self.stream, self.consumer_group, *message_ids)