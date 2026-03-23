from pydantic_settings import BaseSettings
from pydantic import Field

class Settings(BaseSettings):
    """推理层配置"""
    
    # Memory API
    MEMORY_API_URL: str = Field("http://memory-api:8000", env="MEMORY_API_URL")
    
    # Redis
    REDIS_URL: str = Field("redis://localhost:6379", env="REDIS_URL")
    
    # 风险检测
    RISK_SCAN_INTERVAL_HOURS: int = Field(1, env="RISK_SCAN_INTERVAL_HOURS")
    
    # 任务提取
    TASK_EXTRACTION_HOURS: int = Field(24, env="TASK_EXTRACTION_HOURS")
    
    # 简报
    BRIEFING_DAYS_BACK: int = Field(7, env="BRIEFING_DAYS_BACK")
    
    # API
    API_HOST: str = Field("0.0.0.0", env="API_HOST")
    API_PORT: int = Field(8001, env="API_PORT")
    
    class Config:
        env_file = ".env"
        case_sensitive = False

settings = Settings()