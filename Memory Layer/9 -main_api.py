#!/usr/bin/env python3
"""
Memory Layer API - 提供查询接口给 Reasoning Layer
"""

import uvicorn
from api.routes import app
from config.settings import settings

def main():
    """启动 API 服务"""
    print(f"Memory API starting on http://{settings.API_HOST}:{settings.API_PORT}")
    uvicorn.run(
        app,
        host=settings.API_HOST,
        port=settings.API_PORT,
        log_level="info"
    )

if __name__ == "__main__":
    main()