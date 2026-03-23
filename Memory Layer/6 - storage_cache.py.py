import redis
import json
from typing import Optional, Any
from datetime import timedelta

class Cache:
    """缓存 - 基于 Redis"""
    
    def __init__(self, redis_url: str = "redis://localhost:6379"):
        self.client = redis.Redis.from_url(redis_url)
        
    def set(self, key: str, value: Any, ttl_seconds: int = 3600):
        """设置缓存"""
        self.client.setex(
            key,
            timedelta(seconds=ttl_seconds),
            json.dumps(value)
        )
        
    def get(self, key: str) -> Optional[Any]:
        """获取缓存"""
        value = self.client.get(key)
        if value:
            return json.loads(value)
        return None
        
    def delete(self, key: str):
        """删除缓存"""
        self.client.delete(key)
        
    def clear_pattern(self, pattern: str):
        """按模式清除缓存"""
        for key in self.client.scan_iter(pattern):
            self.client.delete(key)