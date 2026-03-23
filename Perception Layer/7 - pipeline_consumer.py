import redis
import json
from typing import Generator, List
from ..models.event_wrapper import EventWrapper
from ..config.settings import settings

class EventConsumer:
    """消费者 - 从 Redis Stream 读取 Input Layer 的事件"""
    
    def __init__(self):
        self.redis_client = redis.Redis.from_url(settings.INPUT_REDIS_URL)
        self.stream = settings.INPUT_REDIS_STREAM
        self.consumer_group = settings.INPUT_CONSUMER_GROUP
        self.consumer_name = settings.INPUT_CONSUMER_NAME
        self.batch_size = settings.BATCH_SIZE
        
        # 创建消费组（如果不存在）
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
            # 组已存在
            pass
            
    def consume_batch(self) -> Generator[List[EventWrapper], None, None]:
        """批量消费事件"""
        while True:
            # 读取未处理的事件
            messages = self.redis_client.xreadgroup(
                self.consumer_group,
                self.consumer_name,
                {self.stream: '>'},
                count=self.batch_size,
                block=5000  # 阻塞5秒
            )
            
            if not messages:
                yield []
                continue
                
            events = []
            for stream, stream_messages in messages:
                for message_id, message_data in stream_messages:
                    try:
                        # 解析事件
                        event_dict = json.loads(message_data[b'data'].decode())
                        event = EventWrapper(**event_dict)
                        events.append((message_id, event))
                    except Exception as e:
                        print(f"Error parsing message {message_id}: {e}")
                        # 确认错误消息，避免阻塞
                        self.redis_client.xack(self.stream, self.consumer_group, message_id)
            
            if events:
                # 返回事件列表
                yield [event for _, event in events]
                
                # 确认所有消息已处理
                message_ids = [msg_id for msg_id, _ in events]
                self.redis_client.xack(self.stream, self.consumer_group, *message_ids)