import time
import redis
import json
from typing import List
from ..modules.risk_detector import RiskDetector
from ..modules.task_extractor import TaskExtractor
from ..output.risk_radar import RiskRadarFormatter
from ..output.email_draft import EmailDraftGenerator
from ..config.settings import settings

class EventTrigger:
    """事件触发器 - 监听 Memory 更新"""
    
    def __init__(self):
        self.redis_client = redis.Redis.from_url(settings.REDIS_URL)
        self.risk_detector = RiskDetector()
        self.task_extractor = TaskExtractor()
        self.risk_formatter = RiskRadarFormatter()
        self.email_gen = EmailDraftGenerator()
        
    def run(self):
        """持续监听"""
        pubsub = self.redis_client.pubsub()
        pubsub.subscribe("memory:updates")
        
        print("Event trigger listening for memory updates...")
        
        for message in pubsub.listen():
            if message['type'] != 'message':
                continue
                
            try:
                data = json.loads(message['data'])
                perception_id = data.get('perception_id')
                
                print(f"Processing new memory: {perception_id}")
                
                # 触发风险检测
                risks = self.risk_detector.scan_for_risks(hours_back=1)
                if risks:
                    self._handle_risks(risks)
                
                # 触发任务提取
                tasks = self.task_extractor.scan_recent_events(hours_back=1)
                if tasks:
                    self._handle_tasks(tasks)
                    
            except Exception as e:
                print(f"Error processing event: {e}")
    
    def _handle_risks(self, risks):
        """处理检测到的风险"""
        # 格式化
        radar_data = self.risk_formatter.format_for_display(risks)
        
        # 发布到输出流
        self.redis_client.publish("output:risk_radar", json.dumps(radar_data))
        
        # 高风险的发送邮件
        high_risks = [r for r in risks if r.level == "high"]
        if high_risks:
            email_content = self.risk_formatter.format_for_email(high_risks)
            # TODO: 触发邮件发送
            print(f"High risks detected: {len(high_risks)}")
    
    def _handle_tasks(self, tasks):
        """处理检测到的任务"""
        # 发布任务信号
        for task in tasks:
            self.redis_client.publish(
                "output:tasks",
                json.dumps(task.dict())
            )
            
            # 如果需要，生成邮件草稿
            if task.assignee:
                # TODO: 获取用户邮箱
                draft = self.email_gen.from_task(
                    task, 
                    sender="system@skyler.ai",
                    recipient=task.assignee
                )
                self.redis_client.publish(
                    "output:email_drafts",
                    json.dumps(draft.dict())
                )