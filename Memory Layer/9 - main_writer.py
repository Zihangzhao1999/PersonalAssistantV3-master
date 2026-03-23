#!/usr/bin/env python3
"""
Memory Layer Writer - 接收 Perception Layer 的输出并存储
"""

import asyncio
import signal
import sys
from pipeline.consumer import PerceivedObjectConsumer
from pipeline.coordinator import StorageCoordinator
from config.settings import settings

class MemoryWriter:
    """写入服务主程序"""
    
    def __init__(self):
        self.consumer = PerceivedObjectConsumer()
        self.coordinator = StorageCoordinator()
        self.running = True
        
        signal.signal(signal.SIGINT, self.stop)
        signal.signal(signal.SIGTERM, self.stop)
        
    def stop(self, signum=None, frame=None):
        print("\nShutting down Memory Writer...")
        self.running = False
        
    async def run(self):
        """主运行循环"""
        print(f"Memory Writer started. Listening to {settings.INPUT_REDIS_STREAM}")
        print("Press Ctrl+C to stop")
        
        while self.running:
            for batch in self.consumer.consume_batch():
                if not self.running:
                    break
                    
                if batch:
                    self.coordinator.process_batch(batch)
                else:
                    await asyncio.sleep(0.1)
        
        print("Memory Writer stopped")

def main():
    writer = MemoryWriter()
    asyncio.run(writer.run())

if __name__ == "__main__":
    main()