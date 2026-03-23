from pydantic_settings import BaseSettings
from pydantic import Field

class Settings(BaseSettings):
    """应用配置"""
    
    # 输入配置
    INPUT_REDIS_URL: str = Field("redis://localhost:6379", env="INPUT_REDIS_URL")
    INPUT_REDIS_STREAM: str = Field("stream:perceived_objects", env="INPUT_REDIS_STREAM")
    INPUT_CONSUMER_GROUP: str = Field("memory_layer", env="INPUT_CONSUMER_GROUP")
    INPUT_CONSUMER_NAME: str = Field("writer_1", env="INPUT_CONSUMER_NAME")
    
    # 存储路径
    VECTOR_STORE_PATH: str = Field("data/chromadb", env="VECTOR_STORE_PATH")
    GRAPH_STORE_PATH: str = Field("data/graph.json", env="GRAPH_STORE_PATH")
    DOCUMENT_STORE_PATH: str = Field("data/memory.db", env="DOCUMENT_STORE_PATH")
    
    # Redis
    REDIS_URL: str = Field("redis://localhost:6379", env="REDIS_URL")
    
    # API 配置
    API_HOST: str = Field("0.0.0.0", env="API_HOST")
    API_PORT: int = Field(8000, env="API_PORT")
    
    # 批处理
    BATCH_SIZE: int = Field(20, env="BATCH_SIZE")
    
    class Config:
        env_file = ".env"
        case_sensitive = False

settings = Settings()