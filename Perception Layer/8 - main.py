#!/usr/bin/env python3
"""
Perception Layer - 语义理解与信息提取层
从 Input Layer 消费事件，提取实体/情感/关系/向量，输出给 Memory Layer
"""

import asyncio
import signal
import sys
from pipeline.consumer import EventConsumer
from pipeline.processor import PerceptionProcessor
from pipeline.producer import PerceivedObjectProducer
from config.settings import settings

class PerceptionLayer:
    """感知层主程序"""
    
    def __init__(self):
        self.consumer = EventConsumer()
        self.processor = PerceptionProcessor(settings)
        self.producer = PerceivedObjectProducer()
        self.running = True
        
        # 注册信号处理
        signal.signal(signal.SIGINT, self.stop)
        signal.signal(signal.SIGTERM, self.stop)
        
    def stop(self, signum=None, frame=None):
        """停止运行"""
        print("\nShutting down Perception Layer...")
        self.running = False
        
    async def run(self):
        """主运行循环"""
        print(f"Perception Layer started. Listening to {settings.INPUT_REDIS_STREAM}")
        print(f"Output to {settings.OUTPUT_REDIS_STREAM}")
        print("Press Ctrl+C to stop")
        
        while self.running:
            # 消费一批事件
            for event_batch in self.consumer.consume_batch():
                if not self.running:
                    break
                    
                if not event_batch:
                    await asyncio.sleep(0.1)
                    continue
                    
                print(f"Processing {len(event_batch)} events...")
                
                # 并行处理
                tasks = []
                for event in event_batch:
                    task = asyncio.create_task(
                        asyncio.to_thread(self.processor.process, event)
                    )
                    tasks.append(task)
                
                # 等待所有处理完成
                results = await asyncio.gather(*tasks)
                
                # 过滤掉失败的
                perceived_objs = [r for r in results if r is not None]
                
                # 批量输出
                if perceived_objs:
                    self.producer.publish_batch(perceived_objs)
                    print(f"Published {len(perceived_objs)} perceived objects")
        
        print("Perception Layer stopped")

def main():
    """入口函数"""
    layer = PerceptionLayer()
    asyncio.run(layer.run())

if __name__ == "__main__":
    main()