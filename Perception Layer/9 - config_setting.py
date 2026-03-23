from pydantic_settings import BaseSettings
from pydantic import Field
from typing import List

class Settings(BaseSettings):
    """应用配置 - 从环境变量读取"""
    
    # 输入配置
    INPUT_REDIS_URL: str = Field("redis://localhost:6379", env="INPUT_REDIS_URL")
    INPUT_REDIS_STREAM: str = Field("stream:organizational_events", env="INPUT_REDIS_STREAM")
    INPUT_CONSUMER_GROUP: str = Field("perception_layer", env="INPUT_CONSUMER_GROUP")
    INPUT_CONSUMER_NAME: str = Field("worker_1", env="INPUT_CONSUMER_NAME")
    
    # 输出配置
    OUTPUT_REDIS_URL: str = Field("redis://localhost:6379", env="OUTPUT_REDIS_URL")
    OUTPUT_REDIS_STREAM: str = Field("stream:perceived_objects", env="OUTPUT_REDIS_STREAM")
    OUTPUT_MAX_STREAM_LEN: int = Field(10000, env="OUTPUT_MAX_STREAM_LEN")
    
    # 模型配置
    LANGUAGE_MODEL_PATH: str = Field("data/fasttext/lid.176.bin", env="LANGUAGE_MODEL_PATH")
    CUSTOM_ENTITY_PATH: str = Field("data/custom_entities.txt", env="CUSTOM_ENTITY_PATH")
    EMBEDDING_MODEL: str = Field("all-MiniLM-L6-v2", env="EMBEDDING_MODEL")
    
    # 处理配置
    BATCH_SIZE: int = Field(10, env="BATCH_SIZE")
    MAX_WORKERS: int = Field(4, env="MAX_WORKERS")
    
    # 调试
    DEBUG: bool = Field(False, env="DEBUG")
    
    class Config:
        env_file = ".env"
        case_sensitive = False

settings = Settings()