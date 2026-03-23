#!/usr/bin/env python3
"""
Reasoning Layer - 事件驱动服务
监听 Memory 更新，触发风险检测、任务提取
"""

import signal
import sys
from triggers.event_trigger import EventTrigger

class ReasoningEventService:
    def __init__(self):
        self.trigger = EventTrigger()
        self.running = True
        
        signal.signal(signal.SIGINT, self.stop)
        signal.signal(signal.SIGTERM, self.stop)
        
    def stop(self, signum=None, frame=None):
        print("\nShutting down event service...")
        self.running = False
        
    def run(self):
        print("Reasoning Layer Event Service started")
        self.trigger.run()

def main():
    service = ReasoningEventService()
    service.run()

if __name__ == "__main__":
    main()