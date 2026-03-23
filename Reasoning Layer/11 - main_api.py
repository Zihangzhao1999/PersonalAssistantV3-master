#!/usr/bin/env python3
"""
Reasoning Layer - 查询 API 服务
处理用户提问、预测请求
"""

import uvicorn
from api.routes import app
from config.settings import settings

def main():
    print(f"Reasoning API starting on {settings.API_HOST}:{settings.API_PORT}")
    uvicorn.run(
        app,
        host=settings.API_HOST,
        port=settings.API_PORT,
        log_level="info"
    )

if __name__ == "__main__":
    main()